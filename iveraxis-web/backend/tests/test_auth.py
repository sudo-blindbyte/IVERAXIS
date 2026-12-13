from fastapi.testclient import TestClient

from app import mail
from app.db import SessionLocal
from app.main import app
from app.models import User
from tests.helpers import PW, SENT, login, signup, verified


def test_short_password_rejected(c):
    assert signup(c, pw="short").status_code == 422


def test_register_is_same_for_existing_email(c):
    first, second = signup(c), signup(c)
    assert first.status_code == second.status_code == 202 and first.json() == second.json()
    assert len(SENT) == 1  # no second email, no leak


def test_login_needs_verified_email(c):
    signup(c)
    assert login(c).status_code == 403


def test_full_flow_and_logout(c):
    verified(c)
    r = login(c)
    assert r.status_code == 200 and r.json()["role"] == "owner" and r.json()["org"] == "Acme"
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=lax" in r.headers["set-cookie"].lower()
    assert c.get("/api/auth/me").status_code == 200
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401


def test_successful_login_sends_security_alert(c, monkeypatch):
    verified(c)
    sent = []
    monkeypatch.setattr(
        mail,
        "send_detailed",
        lambda to, subject, html, **kwargs: sent.append((to, subject, html)) or {"sent": False},
    )

    assert login(c).status_code == 200
    assert len(sent) == 1
    assert sent[0][0] == "a@x.com"
    assert sent[0][1] == "New sign-in to your Iveraxis account"


def test_two_factor_login_alert_waits_for_second_factor(c, monkeypatch):
    import pyotp

    verified(c)
    secret = pyotp.random_base32()
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "a@x.com").one()
        user.totp_secret = secret
        user.totp_enabled = True
        db.commit()
    sent = []
    monkeypatch.setattr(
        mail,
        "send_detailed",
        lambda to, subject, html, **kwargs: sent.append(to) or {"sent": True},
    )

    challenge = login(c)
    assert challenge.status_code == 200
    assert challenge.json()["requires_2fa"] is True
    assert sent == []

    verified_login = c.post(
        "/api/auth/2fa/verify",
        json={
            "challenge_token": challenge.json()["challenge_token"],
            "code": pyotp.TOTP(secret).now(),
        },
    )
    assert verified_login.status_code == 200
    assert sent == ["a@x.com"]


def test_verify_token_single_use(c):
    signup(c)
    t = SENT[-1].split("token=")[1]
    assert c.post("/api/auth/verify-email", json={"token": t}).status_code == 200
    assert c.post("/api/auth/verify-email", json={"token": t}).status_code == 400


def test_wrong_and_unknown_look_the_same(c):
    verified(c)
    a, b = login(c, "wrong password!!"), login(c, email="nobody@x.com")
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_lockout_after_five_failures(c):
    verified(c)
    for _ in range(5):
        assert login(c, "wrong password!!").status_code == 401
    assert login(c).status_code == 429  # even the right password is refused while locked


def test_reset_kills_old_sessions(c):
    verified(c)
    login(c)
    c.post("/api/auth/forgot-password", json={"email": "a@x.com"})
    t = SENT[-1].split("token=")[1]
    assert c.post("/api/auth/reset-password", json={"token": t, "password": "a brand new password"}).status_code == 200
    assert c.get("/api/auth/me").status_code == 401
    assert login(c).status_code == 401 and login(c, "a brand new password").status_code == 200


def test_forgot_does_not_reveal_accounts(c):
    r = c.post("/api/auth/forgot-password", json={"email": "ghost@x.com"})
    assert r.status_code == 202 and SENT == []


def test_cross_site_post_blocked(c):
    r = c.post("/api/auth/login", json={"email": "a@x.com", "password": PW}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_logout_all(c):
    verified(c)
    login(c)
    d = TestClient(app); login(d)
    assert c.post("/api/auth/logout-all").status_code == 200
    assert d.get("/api/auth/me").status_code == 401
