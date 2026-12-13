"""Custom security checks. Each takes plain inputs and returns findings in the one shared shape."""
import re
import time
from urllib.parse import urlsplit

from app import net
from app.authz import path_allowed

DELAY = {"low": 0.5, "medium": 0.25, "high": 0.1}  # seconds between requests to one target


class OutOfScope(Exception):
    pass


class Target:
    """The only way checks reach a website. Enforces scope and request rate on every request."""

    def __init__(self, host, auth, get=None, sleep=time.sleep):
        self.host, self.auth, self._get, self._sleep = host, auth, get or net.pinned_get, sleep

    def get(self, path, https=True, headers=None):
        if not path_allowed(self.auth, urlsplit(path).path or "/"):
            raise OutOfScope(path)
        self._sleep(DELAY[self.auth.intensity])
        return self._get(self.host, path, https, headers)


def F(key, title, sev, conf, cat, url, desc, fix, source="iveraxis"):
    return {"fingerprint": f"{source}:{key}:{url}"[:300], "title": title, "severity": sev, "confidence": conf, "category": cat,
            "url": url, "description": desc, "remediation": fix, "source": source}


def fetch_home(t: Target):
    path = "/"
    for _ in range(4):
        r = t.get(path)
        loc = r.headers.get("location")
        if r.status in (301, 302, 303, 307, 308) and loc:
            u = urlsplit(loc)
            if u.hostname and u.hostname != t.host:
                return r  # never follow to another host
            path = (u.path or "/") + (f"?{u.query}" if u.query else "")
            continue
        return r
    return r


def check_tls(host, info=None):
    r, url = (info or net.tls_info)(host), f"https://{host}"
    if r["ok"] is None:
        return [F("https-unavailable", "HTTPS is not available", "high", "high", "Transport security", url,
                  "The website did not complete a TLS handshake on port 443, so traffic cannot be encrypted.", "Install a valid TLS certificate and serve the site over HTTPS.")]
    if r["ok"] is False:
        return [F("cert-untrusted", "TLS certificate is not trusted", "high", "high", "Transport security", url,
                  f"Browsers will warn visitors. Reason reported: {r['error']}.", "Install a certificate from a trusted authority that matches the hostname and includes the full chain.")]
    days = (r["not_after"] - time.time()) / 86400
    if days < 30:
        return [F("cert-expiring", f"TLS certificate expires in {max(0, int(days))} days", "medium" if days < 14 else "low", "high", "Transport security", url,
                  "An expired certificate makes browsers block the site.", "Renew the certificate now and set up automatic renewal.")]
    return []


def check_http_redirect(t: Target):
    try:
        r = t.get("/", https=False)
    except ValueError:
        return []  # port 80 closed, nothing is served unencrypted
    if r.status in (301, 302, 307, 308) and r.headers.get("location", "").lower().startswith("https://"):
        return []
    return [F("no-https-redirect", "Plain HTTP is not redirected to HTTPS", "medium", "high", "Transport security", f"http://{t.host}/",
              "Visitors who type the address without https:// stay on an unencrypted connection.", "Redirect all HTTP requests to HTTPS with a 301 and enable HSTS.")]


def check_headers(r, host):
    H, url, csp = r.headers, f"https://{host}/", r.headers.get("content-security-policy", "")
    rules = [
        ("strict-transport-security" not in H, "hsts", "Strict-Transport-Security header is missing", "medium", "Browsers are not told to always use HTTPS for this site.", "Send Strict-Transport-Security: max-age=31536000; includeSubDomains."),
        (not csp, "csp", "Content-Security-Policy header is missing", "medium", "The browser has no list of allowed content sources, which makes injected scripts easier to run.", "Define a Content-Security-Policy based on the resources your site needs, then recheck the response headers."),
        ("nosniff" not in H.get("x-content-type-options", "").lower(), "nosniff", "X-Content-Type-Options header is missing", "low", "Browsers may guess file types, which can turn an upload into a script.", "Send X-Content-Type-Options: nosniff."),
        ("x-frame-options" not in H and "frame-ancestors" not in csp, "framing", "Clickjacking protection is missing", "low", "Other websites can show this site inside a frame and trick visitors into clicking.", "Send Content-Security-Policy: frame-ancestors 'self' or X-Frame-Options: SAMEORIGIN."),
        ("referrer-policy" not in H, "referrer", "Referrer-Policy header is missing", "low", "Full page addresses may be sent to other websites.", "Send Referrer-Policy: strict-origin-when-cross-origin."),
        ("permissions-policy" not in H, "permissions", "Permissions-Policy header is missing", "informational", "Browser features such as camera and location are not explicitly limited.", "Send a Permissions-Policy that disables features the site does not use."),
    ]
    return [F(k, t, s, "high", "Security headers", url, d, fix) for bad, k, t, s, d, fix in rules if bad]


def check_cookies(r, host):
    out = []
    for raw in r.headers.get_list("set-cookie"):
        name, *attrs = [p.strip() for p in raw.split(";")]
        name, flags = name.split("=")[0], {a.split("=")[0].lower() for a in attrs}
        key = bool(re.search(r"sess|auth|token|jwt|login", name, re.I))
        for missing, k, label, sev in [("secure" not in flags, "secure", "Secure", "medium" if key else "low"),
                                       ("httponly" not in flags, "httponly", "HttpOnly", "medium" if key else "low"),
                                       ("samesite" not in flags, "samesite", "SameSite", "low")]:
            if missing:
                out.append(F(f"cookie-{k}-{name}", f"Cookie '{name}' has no {label} flag", sev, "high", "Cookies", f"https://{host}/",
                             f"Without {label}, the cookie is easier to steal or misuse.", f"Add the {label} attribute when the cookie is set."))
    return out


def check_disclosure(r, host):
    out, url = [], f"https://{host}/"
    if re.search(r"[A-Za-z-]+/\d", r.headers.get("server", "")):
        out.append(F("server-version", "Server software version is exposed", "low", "high", "Information disclosure", url,
                     f"The Server header reveals '{r.headers['server']}', which helps attackers pick known exploits.", "Remove the version from the Server header."))
    if "x-powered-by" in r.headers:
        out.append(F("powered-by", "Technology stack is exposed", "low", "high", "Information disclosure", url,
                     f"The X-Powered-By header reveals '{r.headers['x-powered-by']}'.", "Remove the X-Powered-By header."))
    return out


def check_cors(t: Target):
    origin = "https://evil.example"
    r = t.get("/", headers={"Origin": origin})
    if r.headers.get("access-control-allow-origin") != origin:
        return []
    creds = r.headers.get("access-control-allow-credentials", "").lower() == "true"
    return [F("cors-reflect", "CORS allows any website to read responses" + (" with cookies" if creds else ""), "high" if creds else "medium", "high", "CORS", f"https://{t.host}/",
              "The server echoed back an untrusted Origin as allowed." + (" Credentials are also allowed, so another site could act as a signed-in visitor." if creds else ""),
              "Allow only a fixed list of trusted origins and never combine a reflected origin with credentials.")]


def check_security_txt(t: Target):
    if t.get("/.well-known/security.txt").status == 200:
        return []
    return [F("security-txt", "No security.txt file", "informational", "high", "Security contact", f"https://{t.host}/.well-known/security.txt",
              "Researchers who find a problem have no published way to report it.", "Publish /.well-known/security.txt with a contact address.")]


def check_dmarc(host, txt=None):
    txt, labels = txt or net.dns_txt, host.split(".")
    for i in range(len(labels) - 1):  # DMARC applies from parent domains, so walk up but keep two labels
        if any(v.lower().startswith("v=dmarc1") for v in txt("_dmarc." + ".".join(labels[i:]))):
            return []
    return [F("no-dmarc", "No DMARC record found", "low", "medium", "Email security", host,
              "Without DMARC, others can send email that looks like it comes from this domain.", "Publish a DMARC TXT record at _dmarc with at least p=none, then move to quarantine or reject.")]


body = lambda r: r.body.decode("utf-8", "ignore")
not_html = lambda r: bool(r.body) and "text/html" not in r.headers.get("content-type", "")
EXPOSED = [
    ("/.git/HEAD", lambda r: body(r).startswith("ref:"), "Git repository is publicly readable", "high", "high", "Anyone can download the source code and its history, including old secrets."),
    ("/.env", lambda r: bool(re.search(r"^[A-Z][A-Z0-9_]*=", body(r), re.M)) and "<html" not in body(r).lower(), "Environment file is publicly readable", "high", "high", "Environment files usually hold passwords and API keys."),
    ("/phpinfo.php", lambda r: "phpinfo()" in body(r), "phpinfo page is public", "medium", "high", "It reveals server configuration and paths."),
    ("/server-status", lambda r: "Apache Server Status" in body(r), "Apache status page is public", "medium", "high", "It reveals requests and server internals."),
    ("/backup.zip", not_html, "Possible backup file is public", "medium", "medium", "Backups can contain source code and data."),
    ("/backup.sql", not_html, "Possible database dump is public", "high", "medium", "Database dumps can contain customer data."),
    ("/db.sql", not_html, "Possible database dump is public", "high", "medium", "Database dumps can contain customer data."),
]


def check_exposed(t: Target, home):
    out = []
    if home is not None and b"<title>Index of /" in home.body[:4000]:
        out.append(F("dir-listing", "Directory listing is enabled", "medium", "high", "Exposed files", f"https://{t.host}/", "Visitors can browse the files in this folder.", "Disable automatic directory listing in the web server."))
    for path, test, title, sev, conf, why in EXPOSED:
        try:
            r = t.get(path)
        except OutOfScope:
            continue
        except ValueError:
            continue
        if r.status == 200 and test(r):
            out.append(F(f"exposed{path}", title, sev, conf, "Exposed files", f"https://{t.host}{path}", why, "Remove the file from the web root. If it held secrets, change them."))
    return out
