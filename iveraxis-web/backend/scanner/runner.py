import logging

from sqlalchemy import func, select

from app import supabase_client
from app.audit import audit
from app.authz import authorize_scan
from app.models import Asset, Finding, Scan, ScanEvent, now
from app.net import public_ips
from app.notifications import notify_scan_finished
from app.plans import refund_credits, settle_credits
from app.reports import build_scan_pdf
from scanner import checks, zap
from scanner.checks import OutOfScope, Target

log = logging.getLogger("scanner")

QUICK = ["Validating authorization", "DNS and host discovery", "HTTPS and certificate checks", "Security headers and cookies", "DNS records"]
STAGES = {"quick": QUICK, "standard": QUICK + ["Server and CORS checks", "Exposed files", "Passive web assessment (ZAP)"]}


class FatalScan(Exception):
    pass


class Run:
    def __init__(self, db, scan, make_target=Target, zap_run=zap.passive_scan):
        self.db, self.scan, self.make_target, self.zap_run, self.home = db, scan, make_target, zap_run, None
        self.asset = db.get(Asset, scan.asset_id)
        self.host = self.asset.hostname

    def emit(self, type, **data):
        self.db.add(ScanEvent(scan_id=self.scan.id, type=type, data=data))
        self.db.commit()

    def safe(self, fn, *a):
        """One failing check must not hide the others, and must never leak internals."""
        try:
            return fn(*a)
        except OutOfScope as e:
            self.emit("scan.warning", message=f"Skipped a request outside the authorized scope: {e}")
        except ValueError as e:
            self.emit("scan.warning", message=str(e))
        except Exception:
            log.exception("check failed")
            self.emit("scan.warning", message="A check failed unexpectedly and was skipped.")
        return []

    def save(self, f):
        s = self.scan
        row = self.db.scalar(select(Finding).where(Finding.asset_id == s.asset_id, Finding.fingerprint == f["fingerprint"]))
        if row:
            reopened = row.status == "fixed"  # a fixed issue that is seen again is a regression
            row.last_seen, row.last_scan_id = now(), s.id
            if reopened:
                row.status = "open"
            self.db.commit()
            return self.emit("scan.finding.discovered" if reopened else "scan.finding.updated", id=row.id, title=row.title, severity=row.severity, confidence=row.confidence, url=row.url, regression=reopened)
        row = Finding(organization_id=s.organization_id, asset_id=s.asset_id, first_scan_id=s.id, last_scan_id=s.id, **f)
        self.db.add(row)
        self.db.commit()
        self.emit("scan.finding.discovered", id=row.id, title=row.title, severity=row.severity, confidence=row.confidence, url=row.url, regression=False)

    def finish(self, status, error=""):
        s = self.scan
        s.status, s.error, s.finished_at = status, error[:300], now()
        if status == "completed":
            s.progress = 100
            settle_credits(self.db, s)
        else:
            refund_credits(self.db, s, error or f"Scan {status}")
        audit(self.db, s.organization_id, s.created_by, f"scan.{status}", self.host)
        self.db.commit()
        self.emit(f"scan.{status}", **({"message": error} if error else {}))
        counts = dict(self.db.execute(select(Finding.severity, func.count()).where(Finding.last_scan_id == s.id).group_by(Finding.severity)).all())
        if status == "completed" and supabase_client.is_configured():
            try:
                pdf_bytes = build_scan_pdf(self.db, s)
                supabase_client.upload_report(f"{s.organization_id}/{s.id}.pdf", pdf_bytes)
            except Exception:
                log.warning("Could not archive report to Supabase Storage for scan %s", s.id)
        notify_scan_finished(self.db, s, self.host, counts)

    # ---- stages ----
    def s_auth(self, a):
        return []

    def s_dns(self, a):
        try:
            public_ips(self.host)
        except ValueError as e:
            raise FatalScan(str(e))
        return []

    def s_https(self, a):
        t = self.make_target(self.host, a)
        return self.safe(checks.check_tls, self.host) + self.safe(checks.check_http_redirect, t)

    def s_headers(self, a):
        t = self.make_target(self.host, a)
        self.home = self.safe(checks.fetch_home, t) or None
        if not self.home:
            return []
        return self.safe(checks.check_headers, self.home, self.host) + self.safe(checks.check_cookies, self.home, self.host) + self.safe(checks.check_disclosure, self.home, self.host)

    def s_dmarc(self, a):
        return self.safe(checks.check_dmarc, self.host)

    def s_cors(self, a):
        t = self.make_target(self.host, a)
        return self.safe(checks.check_cors, t) + self.safe(checks.check_security_txt, t)

    def s_exposed(self, a):
        return self.safe(checks.check_exposed, self.make_target(self.host, a), self.home)

    def s_zap(self, a):
        if not zap.available():
            self.emit("scan.warning", message="OWASP ZAP is not set up on this server, so the passive web assessment was skipped.")
            return []
        # Re-check DNS right before ZAP connects, so a late DNS change to a private IP is blocked.
        try:
            public_ips(self.host)
        except ValueError as e:
            self.emit("scan.warning", message=str(e))
            return []
        return self.safe(self.zap_run, self.host, a.excluded_paths)

    FN = {
        "Validating authorization": "s_auth",
        "DNS and host discovery": "s_dns",
        "HTTPS and certificate checks": "s_https",
        "Security headers and cookies": "s_headers",
        "DNS records": "s_dmarc",
        "Server and CORS checks": "s_cors",
        "Exposed files": "s_exposed",
        "Passive web assessment (ZAP)": "s_zap",
    }

    def execute(self):
        s, stages = self.scan, STAGES[self.scan.category]
        self.emit("scan.started", target=self.host, category=s.category)
        for i, name in enumerate(stages):
            self.db.expire_all()  # see revocations and cancels made by other processes
            self.db.refresh(s)
            if s.cancel_requested:
                return self.finish("cancelled")
            auth, why = authorize_scan(self.db, self.asset, s.category)  # the worker checks again before every stage
            if not auth:
                return self.finish("failed", f"Stopped: {why}")
            s.stage, s.progress = name, int(i / len(stages) * 100)
            self.db.commit()
            self.emit("scan.stage.started", stage=name, index=i, total=len(stages))
            self.emit("scan.progress.updated", progress=s.progress)
            try:
                found = getattr(self, self.FN[name])(auth)
            except FatalScan as e:
                return self.finish("failed", str(e))
            for f in found:
                self.save(f)
            self.emit("scan.stage.completed", stage=name)
        self.finish("completed")


def run_scan(db, scan_id, **kw):
    Run(db, db.get(Scan, scan_id), **kw).execute()
