from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .admin import router as admin_router
from .assets import router as assets_router
from .auth import router as auth_router
from .billing import router as billing_router
from .config import ALLOWED_FRONTEND_URLS, SENTRY_DSN
from .contact import router as contact_router
from .db import SessionLocal
from .findings import router as findings_router
from .notifications import router as notifications_router
from .scans import router as scans_router
from .supabase_client import health_check as supabase_health
from .team import router as team_router

if SENTRY_DSN:
    import sentry_sdk
    sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=0.1, send_default_pii=False)

app = FastAPI(title="Iveraxis API", docs_url="/api/docs", openapi_url="/api/openapi.json")
_ALLOWED_NETLOCS = {urlparse(u).netloc for u in ALLOWED_FRONTEND_URLS if urlparse(u).netloc}


@app.middleware("http")
async def security_and_origin(request: Request, call_next):
    # CSRF defence next to SameSite cookies: a browser POST from another site carries a foreign Origin
    # Webhooks from Razorpay/Stripe are server-to-server (no browser Origin) and verified by HMAC signature.
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and urlparse(origin).netloc not in _ALLOWED_NETLOCS:
        return JSONResponse({"detail": "Cross-site request blocked."}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


app.include_router(auth_router)
app.include_router(assets_router)
app.include_router(scans_router)
app.include_router(findings_router)
app.include_router(notifications_router)
app.include_router(team_router)
app.include_router(billing_router)
app.include_router(admin_router)
app.include_router(contact_router)


@app.get("/api/health")
def health():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse({"ok": False, "db": "error"}, status_code=503)
    return {"ok": True, "db": "ok", "supabase": supabase_health()}
