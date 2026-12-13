import json
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import assets as assets_mod
from app.db import SessionLocal
from app.main import app
from app.models import AssetAuthorization, Finding, OrganizationMember, Scan, ScanEvent, now
from app.net import Resp
from scanner import checks, runner, zap
from scanner.checks import Target
from scanner.worker import claim
from tests.helpers import login, verified
import httpx


def R(status=200, body=b"", **h):
    return Resp(status, httpx.Headers(h), body)


class Fake:
    """Canned website. hook(n) runs before request n, so tests can change the world mid-scan."""
    def __init__(self, pages, hook=None):
        self.pages, self.hook, self.n = pages, hook, 0

    def __call__(self, host, path, https=True, headers=None):
        self.n += 1
        if self.hook:
            self.hook(self.n)
        if not https:
            return R(301, location=f"https://{host}/")
        return self.pages.get(path.split("?")[0], R(404))


HOME = R(200, b"<html></html>", **{"set-cookie": "sessionid=abc; Path=/", "server": "Apache/2.4.49", "content-type": "text/html"})
PAGES = {"/": HOME, "/.env": R(200, b"DB_PASSWORD=hunter2\n", **{"content-type": "text/plain"})}


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr(runner, "public_ips", lambda h: ["93.184.216.34"])
    monkeypatch.setattr(checks.net, "tls_info", lambda h: {"ok": True, "version": "TLSv1.3", "not_after": time.time() + 90 * 86400})
    monkeypatch.setattr(checks.net, "dns_txt", lambda n: [])


def site_and_auth(c, monkeypatch, cats=("quick", "standard"), **auth):
    r = c.post("/api/assets", json={"hostname": "shop.acme.com"}).json()
    monkeypatch.setattr(assets_mod, "dns_txt", lambda n: [r["verify"]["token"]])
    assert c.post(f"/api/assets/{r['id']}/verify", json={"method": "dns"}).status_code == 200
    assert c.post(f"/api/assets/{r['id']}/authorizations", json={"categories": list(cats), **auth}).status_code == 201
    return r["id"]


@pytest.fixture
def owner(c):
    verified(c); login(c)
    return c


def start(c, aid, cat="quick", key="k-0000001"):
    return c.post("/api/scans", json={"asset_id": aid, "category": cat}, headers={"Idempotency-Key": key})


def execute(scan_id, fake, **kw):
    with SessionLocal() as db:
        db.query(Scan).filter(Scan.id == scan_id).update({"status": "running"}); db.commit()
        runner.run_scan(db, scan_id, make_target=lambda h, a: Target(h, a, get=fake, sleep=lambda s: None), **kw)


def types(scan_id):
    with SessionLocal() as db:
        return [e.type for e in db.scalars(select(ScanEvent).where(ScanEvent.scan_id == scan_id).order_by(ScanEvent.id))]


# ---- API gate ----
def test_needs_login_and_idempotency_key(c):
    assert start(c, "x").status_code == 401


def test_denied_without_authorization(owner, monkeypatch):
    r = owner.post("/api/assets", json={"hostname": "shop.acme.com"}).json()
    assert start(owner, r["id"]).status_code == 403


def test_category_not_authorized(owner, monkeypatch):
    aid = site_and_auth(owner, monkeypatch, cats=("quick",))
    assert start(owner, aid, "standard").status_code == 403
    assert start(owner, aid, "advanced").status_code == 422


def test_idempotent_and_concurrency(owner, monkeypatch):
    aid = site_and_auth(owner, monkeypatch)
    a, b = start(owner, aid), start(owner, aid)
    assert a.status_code == 201 and b.status_code == 200 and a.json()["id"] == b.json()["id"]
    assert start(owner, aid, key="k-0000002").status_code == 429


def test_viewer_cannot_scan(owner, monkeypatch):
    aid = site_and_auth(owner, monkeypatch)
    with SessionLocal() as db:
        db.query(OrganizationMember).update({"role": "viewer"}); db.commit()
    assert start(owner, aid).status_code == 403


def test_other_org_gets_404(owner, monkeypatch):
    sid = start(owner, site_and_auth(owner, monkeypatch)).json()["id"]
    other = TestClient(app); verified(other, "b@y.com", org="Other"); login(other, email="b@y.com")
    for url in (f"/api/scans/{sid}", f"/api/scans/{sid}/findings", f"/api/scans/{sid}/events"):
        assert other.get(url).status_code == 404
    assert other.post(f"/api/scans/{sid}/cancel").status_code == 404


def test_cancel_queued(owner, monkeypatch):
    sid = start(owner, site_and_auth(owner, monkeypatch)).json()["id"]
    assert owner.post(f"/api/scans/{sid}/cancel").json()["status"] == "cancelled"
    with SessionLocal() as db:
        assert claim(db) is None  # a cancelled scan is never picked up


def test_worker_claims_once(owner, monkeypatch):
    sid = start(owner, site_and_auth(owner, monkeypatch)).json()["id"]
    with SessionLocal() as db:
        assert claim(db) == sid and claim(db) is None


# ---- running a scan ----
def test_quick_scan_end_to_end(owner, monkeypatch, world):
    aid = site_and_auth(owner, monkeypatch)
    sid = start(owner, aid).json()["id"]
    execute(sid, Fake(PAGES))
    t = types(sid)
    assert t[:3] == ["scan.created", "scan.authorized", "scan.started"] and t[-1] == "scan.completed"
    assert t.count("scan.stage.completed") == 5
    s = owner.get(f"/api/scans/{sid}").json()
    assert s["status"] == "completed" and s["progress"] == 100
    titles = {f["title"] for f in owner.get(f"/api/scans/{sid}/findings").json()}
    assert "Content-Security-Policy header is missing" in titles and "Cookie 'sessionid' has no Secure flag" in titles
    assert "Server software version is exposed" in titles and "No DMARC record found" in titles
    assert not any("Environment file" in x for x in titles)  # exposed-file checks belong to the standard scan


def test_standard_scan_finds_exposed_file_and_skips_zap_honestly(owner, monkeypatch, world):
    monkeypatch.setattr(zap, "ZAP_URL", "")
    sid = start(owner, site_and_auth(owner, monkeypatch), "standard").json()["id"]
    execute(sid, Fake(PAGES))
    f = {x["title"]: x for x in owner.get(f"/api/scans/{sid}/findings").json()}
    assert f["Environment file is publicly readable"]["severity"] == "high"
    with SessionLocal() as db:
        warns = [e.data["message"] for e in db.scalars(select(ScanEvent).where(ScanEvent.scan_id == sid, ScanEvent.type == "scan.warning"))]
    assert any("ZAP is not set up" in w for w in warns)


def test_findings_dedupe_across_scans(owner, monkeypatch, world):
    aid = site_and_auth(owner, monkeypatch)
    s1 = start(owner, aid).json()["id"]; execute(s1, Fake(PAGES))
    with SessionLocal() as db:
        n = db.query(Finding).count()
    s2 = start(owner, aid, key="k-0000002").json()["id"]; execute(s2, Fake(PAGES))
    with SessionLocal() as db:
        assert db.query(Finding).count() == n
    assert "scan.finding.updated" in types(s2) and "scan.finding.discovered" not in types(s2)


def test_fixed_finding_that_returns_is_a_regression(owner, monkeypatch, world):
    aid = site_and_auth(owner, monkeypatch)
    s1 = start(owner, aid).json()["id"]; execute(s1, Fake(PAGES))
    with SessionLocal() as db:
        db.query(Finding).update({"status": "fixed"}); db.commit()
    s2 = start(owner, aid, key="k-0000002").json()["id"]; execute(s2, Fake(PAGES))
    with SessionLocal() as db:
        assert {f.status for f in db.query(Finding)} == {"open"}
    assert "scan.finding.discovered" in types(s2)


def test_revoking_authorization_stops_the_scan(owner, monkeypatch, world):
    aid = site_and_auth(owner, monkeypatch)
    sid = start(owner, aid).json()["id"]
    def revoke(n):
        if n == 1:
            with SessionLocal() as db:
                db.query(AssetAuthorization).update({"revoked_at": now()}); db.commit()
    execute(sid, Fake(PAGES, hook=revoke))
    s = owner.get(f"/api/scans/{sid}").json()
    assert s["status"] == "failed" and "No active authorization" in s["error"]


def test_cancel_while_running(owner, monkeypatch, world):
    aid = site_and_auth(owner, monkeypatch)
    sid = start(owner, aid).json()["id"]
    def cancel(n):
        if n == 1:
            with SessionLocal() as db:
                db.query(Scan).update({"cancel_requested": True}); db.commit()
    execute(sid, Fake(PAGES, hook=cancel))
    assert owner.get(f"/api/scans/{sid}").json()["status"] == "cancelled"


def test_out_of_scope_paths_are_never_requested(owner, monkeypatch, world):
    aid = site_and_auth(owner, monkeypatch, paths=["/shop"])
    sid = start(owner, aid).json()["id"]
    fake = Fake(PAGES)
    execute(sid, fake)
    assert owner.get(f"/api/scans/{sid}").json()["status"] == "completed"
    assert fake.n == 0  # scope is checked before any request leaves the worker
    with SessionLocal() as db:
        msgs = " ".join(e.data["message"] for e in db.scalars(select(ScanEvent).where(ScanEvent.type == "scan.warning")))
    assert "outside the authorized scope" in msgs
    assert not any("Content-Security-Policy" in f["title"] for f in owner.get(f"/api/scans/{sid}/findings").json())


def test_private_target_fails_the_scan(owner, monkeypatch):
    def private(h): raise ValueError("That website name points to a non-public address, so it cannot be scanned.")
    monkeypatch.setattr(runner, "public_ips", private)
    sid = start(owner, site_and_auth(owner, monkeypatch)).json()["id"]
    execute(sid, Fake(PAGES))
    s = owner.get(f"/api/scans/{sid}").json()
    assert s["status"] == "failed" and "non-public" in s["error"]


def test_event_stream_replays_and_resumes(owner, monkeypatch, world):
    sid = start(owner, site_and_auth(owner, monkeypatch)).json()["id"]
    execute(sid, Fake(PAGES))
    text = owner.get(f"/api/scans/{sid}/events").text
    assert "event: scan.created" in text and "event: scan.completed" in text
    first_id = int(text.split("id: ")[1].split("\n")[0])
    resumed = owner.get(f"/api/scans/{sid}/events", headers={"Last-Event-ID": str(first_id)}).text
    assert "event: scan.created" not in resumed and "event: scan.completed" in resumed
    assert all(json.loads(l[6:]) for l in text.splitlines() if l.startswith("data: "))


# ---- individual checks ----
def test_header_checks():
    ok = R(200, b"", **{"strict-transport-security": "max-age=1", "content-security-policy": "frame-ancestors 'self'", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "permissions-policy": "()"})
    assert checks.check_headers(ok, "a.com") == []
    assert len(checks.check_headers(R(200), "a.com")) == 6


def test_cookie_checks():
    r = R(200); r.headers = httpx.Headers([("set-cookie", "sid=1; Secure; HttpOnly; SameSite=Lax"), ("set-cookie", "theme=dark")])
    out = checks.check_cookies(r, "a.com")
    assert {f["title"] for f in out} == {"Cookie 'theme' has no Secure flag", "Cookie 'theme' has no HttpOnly flag", "Cookie 'theme' has no SameSite flag"}
    assert all(f["severity"] == "low" for f in out)
    r.headers = httpx.Headers([("set-cookie", "session_token=1")])
    assert {f["severity"] for f in checks.check_cookies(r, "a.com") if "Secure" in f["title"]} == {"medium"}


def test_cors_reflection():
    t = Target("a.com", AssetAuthorization(paths=["/"], excluded_paths=[], intensity="low"), get=lambda h, p, s, hd: R(200, **{"access-control-allow-origin": hd["Origin"], "access-control-allow-credentials": "true"}), sleep=lambda s: None)
    f = checks.check_cors(t)
    assert f and f[0]["severity"] == "high"
    t._get = lambda h, p, s, hd: R(200, **{"access-control-allow-origin": "*"})
    assert checks.check_cors(t) == []


def test_tls_findings():
    f = lambda info: checks.check_tls("a.com", lambda h: info)
    assert f({"ok": True, "version": "TLSv1.3", "not_after": time.time() + 90 * 86400}) == []
    assert f({"ok": True, "version": "TLSv1.3", "not_after": time.time() + 5 * 86400})[0]["severity"] == "medium"
    assert f({"ok": False, "error": "certificate has expired"})[0]["title"] == "TLS certificate is not trusted"
    assert f({"ok": None, "error": ""})[0]["title"] == "HTTPS is not available"


def test_dmarc_inherits_from_parent():
    seen = []
    def txt(n): seen.append(n); return ["v=DMARC1; p=reject"] if n == "_dmarc.acme.com" else []
    assert checks.check_dmarc("shop.acme.com", txt) == [] and seen == ["_dmarc.shop.acme.com", "_dmarc.acme.com"]
    assert checks.check_dmarc("acme.com", lambda n: [])[0]["title"] == "No DMARC record found"


def test_redirect_never_leaves_the_host():
    seen = []
    def get(h, p, s, hd): seen.append(p); return R(302, location="https://evil.example/x")
    t = Target("a.com", AssetAuthorization(paths=["/"], excluded_paths=[], intensity="low"), get=get, sleep=lambda s: None)
    assert checks.fetch_home(t).status == 302 and seen == ["/"]


def test_directory_listing_and_git():
    pages = {"/": R(200, b"<title>Index of /</title>"), "/.git/HEAD": R(200, b"ref: refs/heads/main\n", **{"content-type": "text/plain"})}
    t = Target("a.com", AssetAuthorization(paths=["/"], excluded_paths=[], intensity="low"), get=Fake(pages), sleep=lambda s: None)
    titles = {f["title"] for f in checks.check_exposed(t, pages["/"])}
    assert titles == {"Directory listing is enabled", "Git repository is publicly readable"}


# ---- ZAP adapter against a scripted fake ZAP ----
def test_zap_flow_and_cleanup():
    calls = []
    def call(path, **p):
        calls.append(path)
        return {"spider/action/scan": {"scan": "1"}, "spider/view/status": {"status": "100"}, "pscan/view/recordsToScan": {"recordsToScan": "0"},
                "core/view/alerts": {"alerts": [
                    {"alert": "CSP header not set", "risk": "Medium", "confidence": "High", "url": "https://a.com/x?q=1", "pluginId": "10038", "description": "<p>No CSP</p>", "solution": "Set it"},
                    {"alert": "CSP header not set", "risk": "Medium", "confidence": "High", "url": "https://a.com/x?q=2", "pluginId": "10038"},
                    {"alert": "Noise", "risk": "Low", "confidence": "False Positive", "url": "https://a.com/", "pluginId": "1"}]}}.get(path, {})
    out = zap.passive_scan("a.com", ["/admin"], call=call, timeout=5, sleep=lambda s: None)
    assert len(out) == 1 and out[0]["severity"] == "medium" and out[0]["description"] == "No CSP" and out[0]["source"] == "zap"
    assert "spider/action/scan" in calls and calls[-1] == "context/action/removeContext"
    assert not any("ascan" in c or "activeScan" in c for c in calls)  # the active scanner is never started


def test_zap_cleans_up_even_when_it_fails():
    calls = []
    def call(path, **p):
        calls.append(path)
        if path == "spider/action/scan": raise ValueError("boom")
        return {}
    with pytest.raises(ValueError):
        zap.passive_scan("a.com", [], call=call, sleep=lambda s: None)
    assert calls[-1] == "context/action/removeContext"
