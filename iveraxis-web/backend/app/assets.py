import re
import secrets
from datetime import timedelta
from typing import Literal
from zoneinfo import ZoneInfo, available_timezones

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .audit import audit
from .auth import Ctx, org_ctx
from .authz import active
from .db import get_db
from .models import Asset, AssetAuthorization, AssetVerification, Organization, now
from .net import clean_hostname, dns_txt, fetch_text
from .plans import plan_for
from .ratelimit import client_ip, throttle

router = APIRouter(prefix="/api/assets", tags=["assets"])
VERIFY_DAYS = 90
FILE_PATH = "/.well-known/iveraxis-verify.txt"
PATH_RE = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@%/-]{0,199}$")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def writer(ctx: Ctx = Depends(org_ctx)) -> Ctx:
    if ctx.role not in ("owner", "security_admin"):
        raise HTTPException(403, "Your role cannot change websites or authorizations.")
    return ctx


def get_asset(db: Session, ctx: Ctx, asset_id: str) -> Asset:
    a = db.get(Asset, asset_id)
    if not a or a.organization_id != ctx.org_id:  # another organization's asset looks like it does not exist
        raise HTTPException(404, "Website not found.")
    return a


def status_of(db: Session, a: Asset) -> str:
    t = now()
    if a.suspended:
        return "suspended"
    if not a.verified_at:
        return "pending_verification"
    if not a.verified_until or a.verified_until <= t:
        return "expired"
    auths = db.scalars(select(AssetAuthorization).where(AssetAuthorization.asset_id == a.id).order_by(AssetAuthorization.created_at)).all()
    if any(active(x, t) for x in auths):
        return "authorized"
    return "revoked" if auths and auths[-1].revoked_at else "authorization_pending"


def auth_out(x: AssetAuthorization) -> dict:
    return {
        "id": x.id,
        "paths": x.paths,
        "excluded_paths": x.excluded_paths,
        "categories": x.categories,
        "intensity": x.intensity,
        "window_start": x.window_start,
        "window_end": x.window_end,
        "tz": x.tz,
        "expires_at": x.expires_at.isoformat(),
        "revoked": x.revoked_at is not None,
        "active": active(x, now()),
    }


def asset_out(db: Session, a: Asset) -> dict:
    auths = db.scalars(select(AssetAuthorization).where(AssetAuthorization.asset_id == a.id).order_by(AssetAuthorization.created_at.desc())).all()
    return {
        "id": a.id,
        "hostname": a.hostname,
        "environment": a.environment,
        "status": status_of(db, a),
        "verified_until": a.verified_until.isoformat() if a.verified_until else None,
        "verify": {"token": f"iveraxis-verify={a.verify_token}", "dns_name": f"_iveraxis.{a.hostname}", "file_url": f"https://{a.hostname}{FILE_PATH}"},
        "authorizations": [auth_out(x) for x in auths],
    }


class AssetIn(BaseModel):
    hostname: str = Field(max_length=300)
    environment: Literal["production", "staging"] = "production"

    @field_validator("hostname")
    @classmethod
    def host(cls, v: str) -> str:
        try:
            return clean_hostname(v)
        except ValueError as e:
            raise ValueError(str(e))


class VerifyIn(BaseModel):
    method: Literal["dns", "file"]


class AuthIn(BaseModel):
    paths: list[str] = Field(default=["/"], min_length=1, max_length=20)
    excluded_paths: list[str] = Field(default=[], max_length=20)
    categories: list[Literal["quick", "standard", "advanced"]] = Field(min_length=1)
    intensity: Literal["low", "medium", "high"] = "low"
    window_start: str | None = None
    window_end: str | None = None
    tz: str = "Asia/Kolkata"
    days: int = Field(default=30, ge=1, le=90)
    advanced_ack: bool = False

    @field_validator("paths", "excluded_paths")
    @classmethod
    def paths_ok(cls, v: list[str]) -> list[str]:
        for p in v:
            if not PATH_RE.match(p) or ".." in p:
                raise ValueError(f"'{p}' is not a valid path. Paths start with / and have no '..'.")
        return v

    @model_validator(mode="after")
    def window(self):
        if bool(self.window_start) != bool(self.window_end):
            raise ValueError("Set both the start and end of the time window, or neither.")
        for t in (self.window_start, self.window_end):
            if t and not HHMM.match(t):
                raise ValueError("Times look like 02:00.")
        if self.tz not in available_timezones():
            raise ValueError("Unknown time zone.")
        return self


@router.get("")
def list_assets(ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    return [asset_out(db, a) for a in db.scalars(select(Asset).where(Asset.organization_id == ctx.org_id).order_by(Asset.created_at))]


@router.post("", status_code=201, dependencies=[Depends(throttle)])
def add_asset(body: AssetIn, request: Request, ctx: Ctx = Depends(writer), db: Session = Depends(get_db)):
    org = db.get(Organization, ctx.org_id)
    max_assets = plan_for(org).max_assets
    if len(db.scalars(select(Asset.id).where(Asset.organization_id == ctx.org_id)).all()) >= max_assets:
        raise HTTPException(402, f"Your plan allows {max_assets} website{'s' if max_assets != 1 else ''}. Remove one or upgrade.")
    a = Asset(organization_id=ctx.org_id, hostname=body.hostname, environment=body.environment, verify_token=secrets.token_urlsafe(24))
    db.add(a)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You already added this website.")
    audit(db, ctx.org_id, ctx.user.id, "asset.created", a.hostname, ip=client_ip(request))
    db.commit()
    return asset_out(db, a)


@router.delete("/{asset_id}")
def remove_asset(asset_id: str, request: Request, ctx: Ctx = Depends(writer), db: Session = Depends(get_db)):
    a = get_asset(db, ctx, asset_id)
    audit(db, ctx.org_id, ctx.user.id, "asset.deleted", a.hostname, ip=client_ip(request))
    db.delete(a)
    db.commit()
    return {"message": "Website removed."}


@router.post("/{asset_id}/verify", dependencies=[Depends(throttle)])
def verify(asset_id: str, body: VerifyIn, request: Request, ctx: Ctx = Depends(writer), db: Session = Depends(get_db)):
    a = get_asset(db, ctx, asset_id)
    token = f"iveraxis-verify={a.verify_token}"
    ip = client_ip(request)
    try:
        if body.method == "dns":
            ok, evidence = token in dns_txt(f"_iveraxis.{a.hostname}"), f"TXT record at _iveraxis.{a.hostname}"
            if not ok:
                raise ValueError("We could not find that TXT record yet. DNS changes can take a few minutes.")
        else:
            ok, evidence = fetch_text(a.hostname, FILE_PATH) == token, f"File at https://{a.hostname}{FILE_PATH}"
            if not ok:
                raise ValueError("The file loaded, but its content does not match the token exactly.")
    except ValueError as e:
        audit(db, ctx.org_id, ctx.user.id, "asset.verify", a.hostname, "failed", ip)
        db.commit()
        raise HTTPException(422, str(e))
    # one organization at a time may hold a verified website name
    other = db.scalar(select(Asset).where(Asset.hostname == a.hostname, Asset.id != a.id, Asset.verified_until > now()))
    if other:
        raise HTTPException(409, "Another organization has already verified this website. Contact support if that is a mistake.")
    a.verified_at, a.verified_until = now(), now() + timedelta(days=VERIFY_DAYS)
    db.add(AssetVerification(asset_id=a.id, method=body.method, evidence=evidence, verified_by=ctx.user.id))
    audit(db, ctx.org_id, ctx.user.id, "asset.verify", a.hostname, "ok", ip)
    db.commit()
    return asset_out(db, a)


@router.post("/{asset_id}/authorizations", status_code=201)
def authorize(asset_id: str, body: AuthIn, request: Request, ctx: Ctx = Depends(writer), db: Session = Depends(get_db)):
    a = get_asset(db, ctx, asset_id)
    if status_of(db, a) in ("pending_verification", "expired", "suspended"):
        raise HTTPException(409, "Verify ownership of this website first.")
    if "advanced" in body.categories and not (ctx.role == "owner" and body.advanced_ack):
        raise HTTPException(403, "Advanced scans need the organization owner to approve them explicitly.")
    x = AssetAuthorization(
        asset_id=a.id,
        created_by=ctx.user.id,
        paths=body.paths,
        excluded_paths=body.excluded_paths,
        categories=sorted(set(body.categories)),
        intensity=body.intensity,
        window_start=body.window_start,
        window_end=body.window_end,
        tz=body.tz,
        expires_at=now() + timedelta(days=body.days),
    )
    db.add(x)
    audit(db, ctx.org_id, ctx.user.id, "authorization.created", a.hostname, ip=client_ip(request))
    db.commit()
    return asset_out(db, a)


@router.post("/{asset_id}/authorizations/{auth_id}/revoke")
def revoke(asset_id: str, auth_id: str, request: Request, ctx: Ctx = Depends(writer), db: Session = Depends(get_db)):
    a = get_asset(db, ctx, asset_id)
    x = db.get(AssetAuthorization, auth_id)
    if not x or x.asset_id != a.id:
        raise HTTPException(404, "Authorization not found.")
    x.revoked_at = x.revoked_at or now()
    audit(db, ctx.org_id, ctx.user.id, "authorization.revoked", a.hostname, ip=client_ip(request))
    db.commit()
    return asset_out(db, a)
