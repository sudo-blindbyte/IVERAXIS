"""The one place that decides whether a scan may run. The API calls it before queueing and the worker calls it again before every request."""
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Asset, AssetAuthorization, now


def in_window(a: AssetAuthorization, at: datetime) -> bool:
    if not a.window_start or not a.window_end:
        return True
    t = at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(a.tz)).time()
    s, e = time.fromisoformat(a.window_start), time.fromisoformat(a.window_end)
    return s <= t < e if s < e else (t >= s or t < e)  # second form: window that crosses midnight


def active(a: AssetAuthorization, at: datetime) -> bool:
    return a.revoked_at is None and a.expires_at > at


def path_allowed(a: AssetAuthorization, path: str) -> bool:
    under = lambda p: path == p or path.startswith(p.rstrip("/") + "/")  # "/" covers everything
    return any(under(p) for p in a.paths) and not any(under(p) for p in a.excluded_paths)


def authorize_scan(db: Session, asset: Asset, category: str, at: datetime | None = None) -> tuple[AssetAuthorization | None, str]:
    at = at or now()
    if asset.suspended:
        return None, "This website is suspended."
    if not asset.verified_at or not asset.verified_until or asset.verified_until <= at:
        return None, "Ownership of this website is not verified, or the verification expired."
    auths = db.scalars(select(AssetAuthorization).where(AssetAuthorization.asset_id == asset.id)).all()
    live = [a for a in auths if active(a, at) and category in a.categories]
    if not live:
        return None, f"No active authorization allows a {category} scan."
    ok = [a for a in live if in_window(a, at)]
    if not ok:
        return None, "The testing time window is closed."
    return ok[0], ""
