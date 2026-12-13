import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile

import pyotp
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app import billing as billing_mod
from app import config as cfg
from app import ratelimit
from app import supabase_client
from app.db import SessionLocal
from app.main import app
from app.models import CreditAccount, Notification, Organization, OrganizationMember, User
from tests.helpers import PW, SENT, login, signup, verified
from tests.test_scans import PAGES, Fake, execute, site_and_auth, start, world  # noqa: F401


def test_alembic_upgrade_creates_all_tables():
    tmp = tempfile.mkdtemp()
    db_path = os.path.join(tmp, "mig.db")
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    res = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    from sqlalchemy import create_engine
    eng = create_engine(f"sqlite:///{db_path}")
    tables = set(inspect(eng).get_table_names())
    assert {"users", "organizations", "organization_invitations", "assets", "scans", "findings", "finding_notes", "finding_history", "notifications", "credit_accounts", "credit_transactions", "payment_events", "rate_limit_hits", "contact_messages"}.issubset(tables)


def test_supabase_status_identifies_database_target(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./iveraxis.db")
    assert supabase_client.status_summary()["database_backend"] == "sqlite"

    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres.ref:password@db.ref.supabase.co:5432/postgres",
    )
    assert supabase_client.status_summary()["database_backend"] == "supabase-postgresql"


def test_findings_management_notes_history_and_pdf(c, monkeypatch, world):  # noqa: F811
    verified(c)
    login(c)
    aid = site_and_auth(c, monkeypatch)
    sid = start(c, aid).json()["id"]
    execute(sid, Fake(PAGES))

    items = c.get("/api/findings").json()
    assert len(items) > 0
    fid = items[0]["id"]

    # Triage status + note + history
    r = c.patch(f"/api/findings/{fid}", json={"status": "accepted", "note": "Covered by WAF"})
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "accepted"
    assert len(d["notes"]) == 1 and d["notes"][0]["body"] == "Covered by WAF"
    assert len(d["history"]) == 1 and d["history"][0]["to_status"] == "accepted"

    r2 = c.post(f"/api/findings/{fid}/notes", json={"body": "Follow up next sprint"})
    assert r2.status_code == 201 and len(r2.json()["notes"]) == 2

    # Filter works
    assert len(c.get("/api/findings?status=accepted").json()) == 1
    assert len(c.get("/api/findings?status=false_positive").json()) == 0

    # Other org cannot access finding
    other = TestClient(app)
    verified(other, "b@y.com", org="Other")
    login(other, email="b@y.com")
    assert other.get(f"/api/findings/{fid}").status_code == 404
    assert other.patch(f"/api/findings/{fid}", json={"status": "fixed"}).status_code == 404

    # PDF report downloads cleanly
    pdf = c.get(f"/api/scans/{sid}/report")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")


def test_totp_2fa_and_account_settings(c):
    verified(c)
    login(c)

    # Setup & enable 2FA
    s = c.post("/api/auth/2fa/setup").json()
    assert "secret" in s and "<svg" in s["qr_svg"]
    code = pyotp.TOTP(s["secret"]).now()
    en = c.post("/api/auth/2fa/enable", json={"code": code})
    assert en.status_code == 200
    recovery = en.json()["recovery_codes"]
    assert len(recovery) == 8

    # Logout & login requires 2FA
    c.post("/api/auth/logout")
    l1 = login(c)
    assert l1.status_code == 200 and l1.json()["requires_2fa"] is True
    assert c.get("/api/auth/me").status_code == 401

    # Verify with recovery code (single use)
    token = l1.json()["challenge_token"]
    v1 = c.post("/api/auth/2fa/verify", json={"challenge_token": token, "code": recovery[0]})
    assert v1.status_code == 200 and v1.json()["totp_enabled"] is True
    assert c.get("/api/auth/me").status_code == 200

    # Replay same recovery code fails
    c.post("/api/auth/logout")
    l2 = login(c)
    assert c.post("/api/auth/2fa/verify", json={"challenge_token": l2.json()["challenge_token"], "code": recovery[0]}).status_code == 401
    assert c.post("/api/auth/2fa/verify", json={"challenge_token": l2.json()["challenge_token"], "code": pyotp.TOTP(s["secret"]).now()}).status_code == 200

    # Profile, password change, sessions, login history
    assert c.patch("/api/auth/me", json={"name": "Asha K"}).json()["name"] == "Asha K"
    assert len(c.get("/api/auth/sessions").json()) >= 1
    assert len(c.get("/api/auth/login-history").json()) >= 2
    assert c.post("/api/auth/change-password", json={"current_password": PW, "new_password": "new strong password 123"}).status_code == 200
    assert c.post("/api/auth/2fa/disable", json={"password": "new strong password 123", "code": pyotp.TOTP(s["secret"]).now()}).status_code == 200
    assert c.get("/api/auth/me").json()["totp_enabled"] is False


def test_team_invitations_and_audit_logs(c):
    verified(c)
    login(c)

    # Free plan allows 1 member -> invite blocked with 402
    assert c.post("/api/team/invite", json={"email": "bob@x.com", "role": "analyst"}).status_code == 402

    # Upgrade org plan to growth (3 seats)
    with SessionLocal() as db:
        db.query(Organization).update({"plan_code": "growth"})
        db.commit()

    inv = c.post("/api/team/invite", json={"email": "bob@x.com", "role": "analyst"})
    assert inv.status_code == 201
    invite_token = SENT[-1].split("token=")[1]

    bob = TestClient(app)
    assert bob.post("/api/team/accept", json={"token": invite_token, "name": "Bob", "password": "bob strong password"}).status_code == 200
    assert login(bob, pw="bob strong password", email="bob@x.com").status_code == 200
    assert bob.get("/api/auth/me").json()["role"] == "analyst"

    # Analyst cannot read org audit logs or invite members
    assert bob.get("/api/audit-logs").status_code == 403
    assert c.get("/api/audit-logs").status_code == 200


def test_credits_notifications_and_webhooks(c, monkeypatch, world):  # noqa: F811
    verified(c)
    login(c)
    aid = site_and_auth(c, monkeypatch)

    # 10 trial credits -> 1 quick scan reserves 1 credit and settles on completion (balance 9)
    sid = start(c, aid, "quick", key="k-cred-1").json()["id"]
    b1 = c.get("/api/billing").json()
    assert b1["credits"] == {"balance": 10, "reserved": 1, "available": 9}
    execute(sid, Fake(PAGES))
    b2 = c.get("/api/billing").json()
    assert b2["credits"] == {"balance": 9, "reserved": 0, "available": 9}

    # Notification created on completion
    notifs = c.get("/api/notifications").json()
    assert notifs["unread_count"] == 1
    assert c.post("/api/notifications/read-all").status_code == 200
    assert c.get("/api/notifications").json()["unread_count"] == 0

    # Cancelled queued scan refunds credit
    sid2 = start(c, aid, "standard", key="k-cred-2").json()["id"]
    assert c.get("/api/billing").json()["credits"]["available"] == 4
    c.post(f"/api/scans/{sid2}/cancel")
    assert c.get("/api/billing").json()["credits"]["available"] == 9

    # Zero credits blocks scan with 402
    with SessionLocal() as db:
        db.query(CreditAccount).update({"balance": 0})
        db.commit()
    assert start(c, aid, "quick", key="k-cred-3").status_code == 402

    # Webhook signature verification & idempotency
    org_id = c.get("/api/auth/me").json()["org_id"]
    monkeypatch.setattr(billing_mod, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    payload = json.dumps({
        "id": "evt_123",
        "type": "checkout.session.completed",
        "data": {"object": {"id": "cs_1", "amount_total": 900, "currency": "usd", "metadata": {"organization_id": org_id, "plan_code": "starter"}}},
    }).encode()
    assert c.post("/api/billing/webhooks/stripe", content=payload, headers={"Stripe-Signature": "t=1,v1=bad"}).status_code == 400

    sig = hmac.new(b"whsec_test", b"1." + payload, hashlib.sha256).hexdigest()
    assert c.post("/api/billing/webhooks/stripe", content=payload, headers={"Stripe-Signature": f"t=1,v1={sig}"}).status_code == 200
    # Replay same event id -> no double credit
    assert c.post("/api/billing/webhooks/stripe", content=payload, headers={"Stripe-Signature": f"t=1,v1={sig}"}).status_code == 200
    b3 = c.get("/api/billing").json()
    assert b3["plan"]["code"] == "starter" and b3["credits"]["balance"] == 15


def test_admin_dashboard_and_suspension(c):
    verified(c)
    login(c)
    assert c.get("/api/admin/overview").status_code == 403

    other = TestClient(app)
    verified(other, "cust@y.com", org="CustCo")
    login(other, email="cust@y.com")
    cust_org = other.get("/api/auth/me").json()["org_id"]

    with SessionLocal() as db:
        u = db.query(User).filter(User.email == "a@x.com").one()
        u.is_superadmin = True
        db.commit()

    assert c.get("/api/admin/overview").json()["organizations"] == 2
    assert c.post(f"/api/admin/organizations/{cust_org}/suspend").status_code == 200
    assert other.get("/api/auth/me").status_code == 401
    assert login(other, email="cust@y.com").status_code == 403
    assert c.post(f"/api/admin/organizations/{cust_org}/unsuspend").status_code == 200
    assert login(other, email="cust@y.com").status_code == 200


def test_contact_health_and_persistent_throttle(c):
    assert c.get("/api/health").json()["ok"] is True
    assert c.post("/api/contact", json={"name": "Maya", "email": "maya@co.in", "message": "Enterprise quote please"}).status_code == 202
    with SessionLocal() as db:
        for _ in range(29):
            ratelimit.check_rate_limit(db, "ip:testclient", limit=30, window_seconds=60)
    assert c.post("/api/contact", json={"name": "Maya", "email": "maya@co.in", "message": "Too fast"}).status_code == 429


def test_admin_full_crud_integrations_and_resend_verification(c, monkeypatch):
    from app import mail as mail_mod
    from app import supabase_client as supa_mod

    # Unverified signup can request resend-verification
    signup(c, "unverified@x.com")
    rv = c.post("/api/auth/resend-verification", json={"email": "unverified@x.com"})
    assert rv.status_code == 202
    assert len(SENT) == 2

    # Promote a@x.com to superadmin
    verified(c, "a@x.com", org="AdminOrg")
    login(c, email="a@x.com")
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == "a@x.com").one()
        u.is_superadmin = True
        db.commit()

    # Integrations status & test-email
    sent_detailed = []
    monkeypatch.setattr(
        mail_mod,
        "send_detailed",
        lambda to, subject, html, **kw: sent_detailed.append((to, subject)) or {"sent": True, "id": "re_test_1"},
    )
    monkeypatch.setattr(mail_mod, "verify_connection", lambda: {"configured": True, "reachable": True, "domains": []})
    monkeypatch.setattr(supa_mod, "is_configured", lambda: True)
    monkeypatch.setattr(supa_mod, "health_check", lambda: {"configured": True, "reachable": True, "status": 200, "storage_reachable": True})
    monkeypatch.setattr(supa_mod, "ensure_bucket", lambda bucket=None: {"bucket": "iveraxis-reports", "created": False})

    intg = c.get("/api/admin/integrations?live=1")
    assert intg.status_code == 200
    assert intg.json()["resend"]["live"]["reachable"] is True
    assert c.post("/api/admin/integrations/test-email", json={"to": "ops@x.com", "subject": "Ping", "message": "Hello"}).json()["id"] == "re_test_1"
    assert sent_detailed[-1] == ("ops@x.com", "Ping")
    assert c.post("/api/admin/integrations/test-supabase?ensure_bucket=true", json={}).json()["bucket"]["bucket"] == "iveraxis-reports"

    # Organizations CRUD
    org_res = c.post("/api/admin/organizations", json={"name": "BetaSec", "plan_code": "growth", "initial_credits": 50})
    assert org_res.status_code == 201
    oid = org_res.json()["id"]
    assert c.patch(f"/api/admin/organizations/{oid}", json={"name": "BetaSec Inc", "credit_delta": 10, "reason": "Bonus"}).status_code == 200
    orgs = c.get("/api/admin/organizations?q=BetaSec").json()
    assert len(orgs) == 1 and orgs[0]["credits_balance"] == 60

    # Users CRUD
    u_res = c.post("/api/admin/users", json={"name": "Sam", "email": "sam@beta.com", "password": PW, "organization_id": oid, "role": "analyst", "verified": True})
    assert u_res.status_code == 201
    uid = u_res.json()["id"]
    assert c.patch(f"/api/admin/users/{uid}", json={"name": "Sam R", "is_superadmin": True}).status_code == 200
    assert c.post(f"/api/admin/users/{uid}/revoke-sessions").status_code == 200

    # Assets CRUD
    a_res = c.post("/api/admin/assets", json={"organization_id": oid, "hostname": "example.org", "environment": "staging", "verified": True, "auto_authorize": True})
    assert a_res.status_code == 201
    aid = a_res.json()["id"]
    assert c.patch(f"/api/admin/assets/{aid}", json={"environment": "production"}).status_code == 200
    assert len(c.get(f"/api/admin/assets?organization_id={oid}").json()) == 1

    # Contact Inbox CRUD + Resend reply
    assert c.post("/api/contact", json={"name": "Lead", "email": "lead@co.com", "message": "Need demo"}).status_code == 202
    contacts = c.get("/api/admin/contacts").json()
    assert len(contacts) == 1
    cid = contacts[0]["id"]
    assert c.post(f"/api/admin/contacts/{cid}/reply", json={"subject": "Re: Demo", "message": "Happy to help!"}).status_code == 200
    assert sent_detailed[-1] == ("lead@co.com", "Re: Demo")
    assert c.delete(f"/api/admin/contacts/{cid}").status_code == 200

    # Delete asset, user, org
    assert c.delete(f"/api/admin/assets/{aid}").status_code == 200
    assert c.delete(f"/api/admin/users/{uid}").status_code == 200
    assert c.delete(f"/api/admin/organizations/{oid}").status_code == 200
