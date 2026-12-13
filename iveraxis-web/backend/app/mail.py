import logging
import os

import httpx

from . import config

log = logging.getLogger("mail")


def _api_key() -> str:
    return os.getenv("RESEND_API_KEY", config.RESEND_API_KEY).strip()


def _mail_from() -> str:
    return os.getenv("MAIL_FROM", config.MAIL_FROM).strip()


def status() -> dict:
    key = _api_key()
    return {
        "configured": bool(key),
        "key_prefix": f"{key[:6]}..." if len(key) >= 6 else "",
        "mail_from": _mail_from(),
        "security_email": os.getenv("SECURITY_EMAIL", config.SECURITY_EMAIL),
        "contact_to": os.getenv("CONTACT_TO", config.CONTACT_TO),
    }


def verify_connection() -> dict:
    """Verify the configured Resend API key and return available sending domains."""
    key = _api_key()
    if not key:
        return {"configured": False, "reachable": False, "error": "RESEND_API_KEY is not set."}
    try:
        r = httpx.get(
            "https://api.resend.com/domains",
            headers={"Authorization": f"Bearer {key}"},
            timeout=10,
        )
        if r.status_code >= 400:
            return {"configured": True, "reachable": False, "status": r.status_code, "error": r.text[:300]}
        data = r.json()
        domains = [
            {"name": d.get("name", ""), "status": d.get("status", ""), "region": d.get("region", "")}
            for d in (data.get("data") or [])
        ]
        return {"configured": True, "reachable": True, "domains": domains}
    except httpx.HTTPError as e:
        return {"configured": True, "reachable": False, "error": str(e)}


def send_detailed(
    to: str,
    subject: str,
    html: str,
    *,
    link: str = "",
    reply_to: str = "",
    text: str = "",
    strict: bool = False,
) -> dict:
    """Send through Resend with optional reply-to/plain text. Without an API key, log for local dev."""
    api_key = _api_key()
    mail_from = _mail_from()
    if not api_key:
        print(f"[mail not sent: no RESEND_API_KEY] to={to} subject={subject} link={link}")
        if strict:
            raise ValueError("RESEND_API_KEY is not configured.")
        return {"sent": False, "mode": "console"}

    payload: dict = {"from": mail_from, "to": [to], "subject": subject, "html": html}
    if reply_to:
        payload["reply_to"] = reply_to
    if text:
        payload["text"] = text

    try:
        r = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=10,
        )
        r.raise_for_status()
        data = r.json()
        return {"sent": True, "id": data.get("id", "")}
    except httpx.HTTPError as e:
        detail = ""
        if isinstance(e, httpx.HTTPStatusError):
            detail = e.response.text[:300]
        log.warning("Resend delivery failed for %s: %s %s", to, e, detail)
        if strict:
            raise ValueError(f"Resend rejected email: {detail or str(e)}")
        return {"sent": False, "error": detail or str(e)}


def send(to: str, subject: str, html: str, link: str = "", strict: bool = False) -> dict:
    """Send through Resend. Without an API key, print the link so local development still works."""
    return send_detailed(to, subject, html, link=link, strict=strict)
