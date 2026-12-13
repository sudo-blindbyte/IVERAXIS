"""OWASP ZAP adapter. Talks to a ZAP daemon over its REST API and only ever starts the spider and reads passive-scan alerts.
It never starts the active scanner. Written from the ZAP API docs and not yet run against a real ZAP: test it before relying on it.
shortcut: ZAP resolves DNS itself, so the host is validated first but not pinned. Restrict the ZAP container's network egress in production."""
import os
import re
import secrets
import time
from urllib.parse import urlsplit

import httpx

ZAP_URL = os.getenv("ZAP_URL", "").rstrip("/")  # empty means ZAP is not set up
ZAP_KEY = os.getenv("ZAP_API_KEY", "")
RISK = {"high": "high", "medium": "medium", "low": "low", "informational": "informational"}


def available() -> bool:
    return bool(ZAP_URL)


def _call(path: str, **params):
    try:
        r = httpx.get(f"{ZAP_URL}/JSON/{path}/", params={**params, "apikey": ZAP_KEY}, timeout=30)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError):
        raise ValueError("Could not talk to OWASP ZAP. Check that it is running and the API key matches.")


def passive_scan(host: str, excluded: list[str], call=None, timeout: int | None = None, sleep=time.sleep) -> list[dict]:
    call, timeout = call or _call, timeout or int(os.getenv("ZAP_TIMEOUT", "180"))
    base, ctx = f"https://{host}", f"iv-{secrets.token_hex(4)}"
    call("core/action/setMode", mode="protect")  # only URLs inside the scope below
    call("context/action/newContext", contextName=ctx)
    try:
        call("context/action/includeInContext", contextName=ctx, regex=f"^https://{re.escape(host)}(/.*)?$")
        for p in excluded:
            call("context/action/excludeFromContext", contextName=ctx, regex=f"^https://{re.escape(host)}{re.escape(p)}(/.*)?$")
        call("context/action/setContextInScope", contextName=ctx, booleanInScope="true")
        call("core/action/accessUrl", url=base + "/", followRedirects="false")
        sid = call("spider/action/scan", url=base + "/", maxChildren="25", recurse="true", contextName=ctx, subtreeOnly="true")["scan"]
        end = time.monotonic() + timeout
        while int(call("spider/view/status", scanId=sid)["status"]) < 100:
            if time.monotonic() > end:
                call("spider/action/stop", scanId=sid)
                break
            sleep(2)
        while int(call("pscan/view/recordsToScan")["recordsToScan"]) > 0 and time.monotonic() < end:
            sleep(1)
        alerts = call("core/view/alerts", baseurl=base, start="0", count="500")["alerts"]
    finally:
        call("context/action/removeContext", contextName=ctx)
    return normalize(alerts)


def normalize(alerts: list[dict]) -> list[dict]:
    out, seen = [], set()
    for a in alerts:
        conf = a.get("confidence", "").lower()
        if conf in ("false positive", ""):
            continue
        url = a.get("url", "")
        key = f"{a.get('pluginId')}:{a.get('alert')}"
        fp = f"zap:{key}:{urlsplit(url).netloc}{urlsplit(url).path}"[:300]
        if fp in seen or len(out) >= 100:
            continue
        seen.add(fp)
        out.append({"fingerprint": fp, "title": a.get("alert", "ZAP alert")[:200], "severity": RISK.get(a.get("risk", "").lower(), "informational"),
                    "confidence": conf if conf in ("high", "medium", "low") else "medium", "category": "Web application", "url": url[:400], "source": "zap",
                    "description": re.sub(r"<[^>]+>", "", a.get("description", ""))[:2000], "remediation": re.sub(r"<[^>]+>", "", a.get("solution", ""))[:2000] or "See the ZAP alert reference."})
    return out
