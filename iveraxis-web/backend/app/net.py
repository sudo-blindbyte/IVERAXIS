"""Everything that touches a customer-supplied hostname. Keep outbound requests in this file only."""
import ipaddress
import re
import socket
import ssl
from dataclasses import dataclass

import dns.exception
import dns.resolver
import httpx

HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+([a-z]{2,63}|xn--[a-z0-9-]{1,59})$")
BLOCKED_SUFFIXES = (".local", ".internal", ".localhost", ".lan", ".home", ".corp", ".test", ".invalid", ".example", ".onion")
UA = "IveraxisScanner/1.0"


def clean_hostname(raw: str) -> str:
    h = raw.strip().lower().rstrip(".")
    if not HOST_RE.match(h) or h.endswith(BLOCKED_SUFFIXES):
        raise ValueError("Enter a public website name such as shop.example.com, without https:// or a path.")
    return h


def public_ips(host: str) -> list[str]:
    """Resolve now and refuse anything that is not a public internet address (SSRF guard)."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ValueError("That website name does not resolve yet. Check the DNS settings.")
    ips = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:  # private, loopback, link-local (cloud metadata), reserved...
            raise ValueError("That website name points to a non-public address, so it cannot be scanned.")
        ips.append(str(ip))
    return ips


@dataclass
class Resp:
    status: int
    headers: httpx.Headers
    body: bytes


def pinned_get(host: str, path: str, https: bool = True, headers: dict | None = None, limit: int = 65536) -> Resp:
    """GET pinned to the address we just checked, so the name cannot change under us (DNS rebinding).
    Re-resolves on every call. No redirects, short timeout, capped body.
    shortcut: uses the first address only, add fallback if flaky."""
    ip = public_ips(host)[0]
    netloc = f"[{ip}]" if ":" in ip else ip
    h = {"Host": host, "User-Agent": UA, **(headers or {})}
    try:
        with httpx.Client(timeout=8, follow_redirects=False) as c:
            with c.stream("GET", f"{'https' if https else 'http'}://{netloc}{path}", headers=h, extensions={"sni_hostname": host} if https else {}) as r:
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > limit:
                        break
                return Resp(r.status_code, r.headers, body[:limit])
    except httpx.HTTPError:
        raise ValueError(f"Could not reach {'https' if https else 'http'}://{host}{path.split('?')[0]}. Check that the site is up and its certificate is valid.")


def fetch_text(host: str, path: str, limit: int = 2048) -> str:
    r = pinned_get(host, path, limit=limit)
    if r.status != 200:
        raise ValueError(f"The file returned HTTP {r.status}. It must be reachable at that exact address with no redirect.")
    return r.body.decode("utf-8", "ignore").strip()


def tls_info(host: str) -> dict:
    """ok True: trusted certificate (with expiry and version). ok False: certificate problem. ok None: no TLS on 443."""
    ip = public_ips(host)[0]
    try:
        with socket.create_connection((ip, 443), timeout=8) as s, ssl.create_default_context().wrap_socket(s, server_hostname=host) as t:
            return {"ok": True, "version": t.version(), "not_after": ssl.cert_time_to_seconds(t.getpeercert()["notAfter"])}
    except ssl.SSLCertVerificationError as e:
        return {"ok": False, "error": e.verify_message}
    except (OSError, ssl.SSLError):
        return {"ok": None, "error": "No TLS handshake on port 443."}


def dns_txt(name: str) -> list[str]:
    try:
        answers = dns.resolver.resolve(name, "TXT", lifetime=5)
    except dns.exception.DNSException:
        return []
    return ["".join(s.decode("utf-8", "ignore") for s in r.strings).strip() for r in answers]
