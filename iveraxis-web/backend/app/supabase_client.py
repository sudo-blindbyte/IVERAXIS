"""Supabase integration using REST/Storage APIs and publishable/secret keys."""
import logging
import os
from urllib.parse import urlparse

import httpx

from . import config

log = logging.getLogger("supabase")


def _url() -> str:
    return os.getenv("SUPABASE_URL", config.SUPABASE_URL).strip().rstrip("/")


def _pub_key() -> str:
    return os.getenv("SUPABASE_PUBLISHABLE_KEY", config.SUPABASE_PUBLISHABLE_KEY).strip()


def _sec_key() -> str:
    return os.getenv("SUPABASE_SECRET_KEY", config.SUPABASE_SECRET_KEY).strip()


def _bucket() -> str:
    return (os.getenv("SUPABASE_REPORTS_BUCKET", config.SUPABASE_REPORTS_BUCKET) or "iveraxis-reports").strip()


def _db_backend() -> str:
    db_url = os.getenv("DATABASE_URL", config.DATABASE_URL)
    if db_url.startswith("postgresql"):
        hostname = urlparse(db_url).hostname or ""
        if hostname.endswith((".supabase.co", ".supabase.com")):
            return "supabase-postgresql"
        return "postgresql"
    if db_url.startswith("sqlite"):
        return "sqlite"
    return "other"


def is_configured() -> bool:
    return bool(_url() and (_sec_key() or _pub_key()))


def _headers(secret: bool = True) -> dict[str, str]:
    key = _sec_key() if (secret and _sec_key()) else _pub_key()
    return {"apikey": key, "Authorization": f"Bearer {key}"}


def status_summary() -> dict:
    url = _url()
    pub = _pub_key()
    sec = _sec_key()
    return {
        "configured": is_configured(),
        "url": url,
        "has_url": bool(url),
        "has_publishable_key": bool(pub),
        "has_secret_key": bool(sec),
        "publishable_prefix": f"{pub[:18]}..." if len(pub) >= 18 else "",
        "secret_prefix": f"{sec[:13]}..." if len(sec) >= 13 else "",
        "bucket": _bucket(),
        "database_backend": _db_backend(),
    }


def health_check() -> dict:
    base = status_summary()
    if not base["configured"]:
        return {
            "configured": False,
            "has_url": base["has_url"],
            "has_keys": base["has_publishable_key"] or base["has_secret_key"],
            "database_backend": base["database_backend"],
            "bucket": base["bucket"],
        }
    url = base["url"]
    rest_ok = False
    rest_status = 0
    storage_ok = False
    error = ""
    try:
        r = httpx.get(f"{url}/rest/v1/", headers=_headers(secret=True), timeout=5)
        rest_status = r.status_code
        rest_ok = r.status_code < 400
    except httpx.HTTPError as e:
        error = str(e)

    if _sec_key():
        try:
            sr = httpx.get(f"{url}/storage/v1/bucket", headers=_headers(secret=True), timeout=5)
            storage_ok = sr.status_code < 400
        except httpx.HTTPError as e:
            if not error:
                error = str(e)

    return {
        "configured": True,
        "reachable": rest_ok,
        "status": rest_status,
        "storage_reachable": storage_ok,
        "database_backend": base["database_backend"],
        "bucket": base["bucket"],
        **({"error": error} if error else {}),
    }


def ensure_bucket(bucket: str | None = None) -> dict:
    url = _url()
    sec = _sec_key()
    b = bucket or _bucket()
    if not (url and sec and b):
        raise ValueError("SUPABASE_URL and SUPABASE_SECRET_KEY are required for Storage.")
    r = httpx.get(f"{url}/storage/v1/bucket/{b}", headers=_headers(secret=True), timeout=10)
    if r.status_code == 200:
        return {"bucket": b, "created": False}
    cr = httpx.post(
        f"{url}/storage/v1/bucket",
        headers={**_headers(secret=True), "Content-Type": "application/json"},
        json={"id": b, "name": b, "public": False},
        timeout=10,
    )
    if cr.status_code >= 400 and cr.status_code != 409:
        raise ValueError(f"Could not create Supabase bucket '{b}': {cr.text[:250]}")
    return {"bucket": b, "created": cr.status_code != 409}


def upload_report(object_path: str, pdf_bytes: bytes) -> str | None:
    url = _url()
    sec = _sec_key()
    b = _bucket()
    if not (url and sec and b):
        return None
    ensure_bucket(b)
    clean_path = object_path.lstrip("/")
    r = httpx.post(
        f"{url}/storage/v1/object/{b}/{clean_path}",
        headers={**_headers(secret=True), "Content-Type": "application/pdf", "x-upsert": "true"},
        content=pdf_bytes,
        timeout=15,
    )
    r.raise_for_status()
    return clean_path


def list_reports(prefix: str = "", limit: int = 100) -> list[dict]:
    url = _url()
    sec = _sec_key()
    b = _bucket()
    if not (url and sec and b):
        return []

    def _list(p: str) -> list[dict]:
        r = httpx.post(
            f"{url}/storage/v1/object/list/{b}",
            headers={**_headers(secret=True), "Content-Type": "application/json"},
            json={"prefix": p.lstrip("/"), "limit": limit, "offset": 0, "sortBy": {"column": "created_at", "order": "desc"}},
            timeout=10,
        )
        if r.status_code in (400, 404):
            return []
        r.raise_for_status()
        items = r.json()
        return items if isinstance(items, list) else []

    clean_prefix = prefix.strip("/")
    rows = _list(clean_prefix)
    out: list[dict] = []
    for item in rows:
        name = item.get("name") or ""
        if not name or name.startswith("."):
            continue
        if item.get("id") is None and not clean_prefix:
            for sub in _list(name):
                sub_name = sub.get("name") or ""
                if sub.get("id") is not None and sub_name:
                    full = f"{name}/{sub_name}"
                    out.append({**sub, "name": full, "path": full})
        elif item.get("id") is not None:
            full = f"{clean_prefix}/{name}" if clean_prefix else name
            out.append({**item, "name": full, "path": full})
    return out[:limit]


def create_signed_url(object_path: str, expires_in: int = 3600) -> str | None:
    url = _url()
    sec = _sec_key()
    b = _bucket()
    if not (url and sec and b):
        return None
    clean_path = object_path.lstrip("/")
    r = httpx.post(
        f"{url}/storage/v1/object/sign/{b}/{clean_path}",
        headers={**_headers(secret=True), "Content-Type": "application/json"},
        json={"expiresIn": expires_in},
        timeout=10,
    )
    r.raise_for_status()
    signed = (r.json() or {}).get("signedURL") or ""
    if not signed:
        return None
    if signed.startswith("http"):
        return signed
    if signed.startswith("/storage/v1"):
        return f"{url}{signed}"
    return f"{url}/storage/v1{signed if signed.startswith('/') else '/' + signed}"


def delete_report(object_path: str) -> bool:
    url = _url()
    sec = _sec_key()
    b = _bucket()
    if not (url and sec and b):
        return False
    clean_path = object_path.lstrip("/")
    r = httpx.delete(
        f"{url}/storage/v1/object/{b}/{clean_path}",
        headers=_headers(secret=True),
        timeout=10,
    )
    if r.status_code == 404:
        return False
    r.raise_for_status()
    return True
