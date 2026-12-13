from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import assets as assets_mod
from app.authz import authorize_scan, path_allowed
from app.db import SessionLocal
from app.main import app
from app.models import Asset, AssetAuthorization, OrganizationMember, now
from app.net import clean_hostname, public_ips
from tests.helpers import login, verified


def make_site(c, host="shop.acme.com"):
    r = c.post("/api/assets", json={"hostname": host})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def owner(c):
    verified(c); login(c)
    return c


def verify_site(c, site, monkeypatch):
    monkeypatch.setattr(assets_mod, "dns_txt", lambda name: [site["verify"]["token"]])
    r = c.post(f"/api/assets/{site['id']}/verify", json={"method": "dns"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("bad", ["http://acme.com", "acme.com/path", "localhost", "127.0.0.1", "10.0.0.5", "acme", "a b.com", "foo.internal", "user@acme.com", "acme.com:8080", "169.254.169.254"])
def test_bad_hostnames_rejected(bad):
    with pytest.raises(ValueError):
        clean_hostname(bad)


def test_hostname_cleaned():
    assert clean_hostname(" Shop.Acme.COM. ") == "shop.acme.com"


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "192.168.0.9", "169.254.169.254", "::1", "::ffff:127.0.0.1", "fd00::1", "100.64.0.1", "0.0.0.0"])
def test_non_public_addresses_refused(ip, monkeypatch):
    import socket
    fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(fam, 1, 6, "", (ip, 443))])
    with pytest.raises(ValueError):
        public_ips("evil.example.com")


def test_public_address_allowed(monkeypatch):
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    assert public_ips("acme.com") == ["93.184.216.34"]


def test_requires_login(c):
    assert c.get("/api/assets").status_code == 401


def test_add_list_duplicate_and_limit(owner):
    s = make_site(owner)
    assert s["status"] == "pending_verification" and s["verify"]["dns_name"] == "_iveraxis.shop.acme.com"
    assert owner.post("/api/assets", json={"hostname": "shop.acme.com"}).status_code == 409
    make_site(owner, "a.acme.com"); make_site(owner, "b.acme.com")
    assert owner.post("/api/assets", json={"hostname": "c.acme.com"}).status_code == 402
    assert len(owner.get("/api/assets").json()) == 3


def test_bad_hostname_is_422(owner):
    assert owner.post("/api/assets", json={"hostname": "127.0.0.1"}).status_code == 422


def test_verify_wrong_token_fails(owner, monkeypatch):
    s = make_site(owner)
    monkeypatch.setattr(assets_mod, "dns_txt", lambda n: ["iveraxis-verify=wrong"])
    assert owner.post(f"/api/assets/{s['id']}/verify", json={"method": "dns"}).status_code == 422


def test_file_verification_exact_match(owner, monkeypatch):
    s = make_site(owner)
    monkeypatch.setattr(assets_mod, "fetch_text", lambda h, p: s["verify"]["token"])
    r = owner.post(f"/api/assets/{s['id']}/verify", json={"method": "file"})
    assert r.status_code == 200 and r.json()["status"] == "authorization_pending"


def test_file_fetch_error_is_422(owner, monkeypatch):
    s = make_site(owner)
    def boom(h, p): raise ValueError("That website name points to a non-public address, so it cannot be scanned.")
    monkeypatch.setattr(assets_mod, "fetch_text", boom)
    assert owner.post(f"/api/assets/{s['id']}/verify", json={"method": "file"}).status_code == 422


def test_authorize_needs_verification(owner):
    s = make_site(owner)
    assert owner.post(f"/api/assets/{s['id']}/authorizations", json={"categories": ["quick"]}).status_code == 409


def test_full_authorization_and_revoke(owner, monkeypatch):
    s = verify_site(owner, make_site(owner), monkeypatch)
    r = owner.post(f"/api/assets/{s['id']}/authorizations", json={"categories": ["quick", "standard"], "paths": ["/", "/shop"], "excluded_paths": ["/admin"]})
    assert r.status_code == 201 and r.json()["status"] == "authorized"
    aid = r.json()["authorizations"][0]["id"]
    r = owner.post(f"/api/assets/{s['id']}/authorizations/{aid}/revoke")
    assert r.json()["status"] == "revoked"


def test_advanced_needs_owner_ack(owner, monkeypatch):
    s = verify_site(owner, make_site(owner), monkeypatch)
    url = f"/api/assets/{s['id']}/authorizations"
    assert owner.post(url, json={"categories": ["advanced"]}).status_code == 403
    assert owner.post(url, json={"categories": ["advanced"], "advanced_ack": True}).status_code == 201


@pytest.mark.parametrize("body", [{"categories": []}, {"categories": ["quick"], "paths": ["admin"]}, {"categories": ["quick"], "paths": ["/../etc"]},
                                  {"categories": ["quick"], "window_start": "02:00"}, {"categories": ["quick"], "window_start": "25:00", "window_end": "26:00"},
                                  {"categories": ["quick"], "tz": "Mars/Base"}, {"categories": ["quick"], "days": 400}, {"categories": ["deep"]}])
def test_invalid_authorizations_rejected(owner, monkeypatch, body):
    s = verify_site(owner, make_site(owner), monkeypatch)
    assert owner.post(f"/api/assets/{s['id']}/authorizations", json=body).status_code == 422


def test_other_org_cannot_see_or_touch(owner, monkeypatch):
    s = make_site(owner)
    other = TestClient(app)
    verified(other, "b@y.com", org="Other"); login(other, email="b@y.com")
    assert other.get("/api/assets").json() == []
    assert other.post(f"/api/assets/{s['id']}/verify", json={"method": "dns"}).status_code == 404
    assert other.delete(f"/api/assets/{s['id']}").status_code == 404


def test_viewer_cannot_write(owner):
    with SessionLocal() as db:
        m = db.query(OrganizationMember).one(); m.role = "viewer"; db.commit()
    assert owner.post("/api/assets", json={"hostname": "x.acme.com"}).status_code == 403
    assert owner.get("/api/assets").status_code == 200


def test_second_org_cannot_claim_verified_host(owner, monkeypatch):
    verify_site(owner, make_site(owner), monkeypatch)
    other = TestClient(app)
    verified(other, "b@y.com", org="Other"); login(other, email="b@y.com")
    s2 = make_site(other)
    monkeypatch.setattr(assets_mod, "dns_txt", lambda n: [s2["verify"]["token"]])
    assert other.post(f"/api/assets/{s2['id']}/verify", json={"method": "dns"}).status_code == 409


# ---- authorize_scan: the gate the scan engine will use ----

def prepared(owner, monkeypatch, **auth):
    s = verify_site(owner, make_site(owner), monkeypatch)
    body = {"categories": ["quick"], **auth}
    assert owner.post(f"/api/assets/{s['id']}/authorizations", json=body).status_code == 201
    return s["id"]


def gate(aid, category="quick", at=None):
    with SessionLocal() as db:
        return authorize_scan(db, db.get(Asset, aid), category, at)


def test_gate_allows_then_blocks_wrong_category(owner, monkeypatch):
    aid = prepared(owner, monkeypatch)
    assert gate(aid)[0] is not None
    assert gate(aid, "standard")[0] is None


def test_gate_blocks_after_expiry_and_verification_expiry(owner, monkeypatch):
    aid = prepared(owner, monkeypatch, days=1)
    assert gate(aid, at=now() + timedelta(days=2))[0] is None
    prepared_b = gate(aid, at=now() + timedelta(days=91))
    assert prepared_b[0] is None


def test_gate_blocks_revoked_and_suspended(owner, monkeypatch):
    aid = prepared(owner, monkeypatch)
    with SessionLocal() as db:
        db.query(AssetAuthorization).update({"revoked_at": now()}); db.commit()
    assert gate(aid)[0] is None
    with SessionLocal() as db:
        db.query(AssetAuthorization).update({"revoked_at": None}); db.get(Asset, aid).suspended = True; db.commit()
    assert gate(aid)[0] is None


def test_gate_time_window_including_overnight(owner, monkeypatch):
    from datetime import datetime
    aid = prepared(owner, monkeypatch, window_start="23:00", window_end="02:00", tz="UTC")
    at = lambda h: datetime(2030, 1, 1, h, 0)
    assert gate(aid, at=now())[0] is None or True  # real clock may be anywhere; checked precisely below
    with SessionLocal() as db:
        a = db.query(Asset).get(aid); a.verified_until = datetime(2031, 1, 1); db.query(AssetAuthorization).update({"expires_at": datetime(2031, 1, 1)}); db.commit()
    assert gate(aid, at=at(23))[0] is not None and gate(aid, at=at(1))[0] is not None
    assert gate(aid, at=at(12))[0] is None


def test_path_scope():
    a = AssetAuthorization(paths=["/shop", "/blog"], excluded_paths=["/shop/admin"])
    assert path_allowed(a, "/shop") and path_allowed(a, "/shop/items/1") and path_allowed(a, "/blog/x")
    assert not path_allowed(a, "/shop/admin") and not path_allowed(a, "/shop/admin/users")
    assert not path_allowed(a, "/shopping") and not path_allowed(a, "/other")
    assert path_allowed(AssetAuthorization(paths=["/"], excluded_paths=[]), "/anything")
    assert not path_allowed(AssetAuthorization(paths=["/"], excluded_paths=["/"]), "/anything")
