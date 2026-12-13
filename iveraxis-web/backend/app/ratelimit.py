"""Persistent rate limiting (Redis when REDIS_URL is set, otherwise SQL table) and registration captcha."""
from datetime import timedelta

import httpx
from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import REDIS_URL, TRUST_PROXY, TURNSTILE_SECRET_KEY
from .db import get_db
from .models import RateLimitHit, now

_redis_client = None


def _redis():
    global _redis_client
    if not REDIS_URL:
        return None
    if _redis_client is None:
        import redis
        _redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=2)
    return _redis_client


def client_ip(request: Request) -> str:
    if TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if fwd:
            return fwd[:64]
        real = request.headers.get("x-real-ip", "").strip()
        if real:
            return real[:64]
    return (request.client.host if request.client else "?")[:64]


def check_rate_limit(db: Session, key: str, limit: int = 30, window_seconds: int = 60) -> None:
    r = _redis()
    if r is not None:
        try:
            rkey = f"rl:{key}"
            count = r.incr(rkey)
            if count == 1:
                r.expire(rkey, window_seconds)
            if count > limit:
                raise HTTPException(429, "Too many requests. Wait a minute and try again.")
            return
        except HTTPException:
            raise
        except Exception:
            pass  # fall back to DB limiter if Redis is momentarily unreachable

    cutoff = now() - timedelta(seconds=window_seconds)
    db.execute(delete(RateLimitHit).where(RateLimitHit.key == key, RateLimitHit.at < cutoff))
    count = db.scalar(select(func.count()).select_from(RateLimitHit).where(RateLimitHit.key == key, RateLimitHit.at >= cutoff)) or 0
    if count >= limit:
        db.commit()
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    db.add(RateLimitHit(key=key, at=now()))
    db.commit()


def throttle(request: Request, db: Session = Depends(get_db)) -> None:
    check_rate_limit(db, f"ip:{client_ip(request)}", limit=30, window_seconds=60)


def verify_captcha(token: str | None, ip: str) -> None:
    """Verify Cloudflare Turnstile token when TURNSTILE_SECRET_KEY is configured."""
    if not TURNSTILE_SECRET_KEY:
        return
    if not token:
        raise HTTPException(400, "Complete the security check before submitting.")
    try:
        r = httpx.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={"secret": TURNSTILE_SECRET_KEY, "response": token, "remoteip": ip},
            timeout=5,
        )
        ok = bool(r.json().get("success"))
    except Exception:
        ok = False
    if not ok:
        raise HTTPException(400, "Security check failed. Please try again.")
