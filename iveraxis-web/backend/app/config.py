import os
from pathlib import Path

from dotenv import load_dotenv

# Load project settings first, then backend-specific fallbacks; explicit process environment wins.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(_PROJECT_ROOT / "backend" / ".env", override=False)


def _normalize_db_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    if ("supabase.co" in url or "supabase.com" in url) and "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


DATABASE_URL = _normalize_db_url(os.getenv("DATABASE_URL", "sqlite:///./iveraxis.db"))
_raw_frontend_urls = [u.strip().rstrip("/") for u in os.getenv("FRONTEND_URL", "http://localhost:3000").split(",") if u.strip()]
FRONTEND_URL = _raw_frontend_urls[0] if _raw_frontend_urls else "http://localhost:3000"
ALLOWED_FRONTEND_URLS = _raw_frontend_urls or ["http://localhost:3000"]
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")  # empty: emails are printed to the console
MAIL_FROM = os.getenv("MAIL_FROM", "Iveraxis <onboarding@resend.dev>")
SECURITY_EMAIL = os.getenv("SECURITY_EMAIL", "security@iveraxis.com")
CONTACT_TO = os.getenv("CONTACT_TO", "") or SECURITY_EMAIL
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") in ("1", "true", "True")  # set to 1 behind HTTPS
TRUST_PROXY = os.getenv("TRUST_PROXY", "0") in ("1", "true", "True")
ADMIN_EMAILS = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
SESSION_DAYS = 14
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15

# Supabase
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "")
SUPABASE_REPORTS_BUCKET = os.getenv("SUPABASE_REPORTS_BUCKET", "iveraxis-reports") or "iveraxis-reports"

# Abuse protection, monitoring, billing
REDIS_URL = os.getenv("REDIS_URL", "")
SENTRY_DSN = os.getenv("SENTRY_DSN", "")
TURNSTILE_SITE_KEY = os.getenv("TURNSTILE_SITE_KEY", "")
TURNSTILE_SECRET_KEY = os.getenv("TURNSTILE_SECRET_KEY", "")
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
