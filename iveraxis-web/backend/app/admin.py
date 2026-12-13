"""Platform Super Admin dashboard, full CRUD operations, integrations, and audit-log viewer."""
import secrets
from datetime import timedelta
from html import escape
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import mail, supabase_client
from .audit import audit
from .auth import current_user, ph
from .config import (
    RAZORPAY_KEY_ID,
    RAZORPAY_KEY_SECRET,
    REDIS_URL,
    SENTRY_DSN,
    STRIPE_SECRET_KEY,
    TURNSTILE_SITE_KEY,
)
from .db import get_db
from .models import (
    Asset,
    AssetAuthorization,
    AssetVerification,
    AuditLog,
    ContactMessage,
    CreditAccount,
    CreditTransaction,
    Finding,
    Organization,
    OrganizationInvitation,
    OrganizationMember,
    PaymentEvent,
    Scan,
    User,
    UserSession,
    now,
)
from .net import clean_hostname
from .plans import PLANS, ensure_credit_account, refund_credits
from .ratelimit import client_ip
from .reports import build_scan_pdf
from scanner import zap

router = APIRouter(prefix="/api/admin", tags=["admin"])


def require_superadmin(user: User = Depends(current_user)) -> User:
    if not user.is_superadmin:
        raise HTTPException(403, "Platform administrator access required.")
    return user


# ---------- Schemas ----------

class AdminCreditPatchIn(BaseModel):
    plan_code: Literal["free", "starter", "growth", "business"] | None = None
    credit_delta: int = Field(default=0, ge=-10000, le=10000)
    reason: str = Field(min_length=1, max_length=200)


class AdminOrgCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    plan_code: Literal["free", "starter", "growth", "business"] = "free"
    billing_country: str = Field(default="IN", min_length=2, max_length=8)
    initial_credits: int = Field(default=10, ge=0, le=100000)
    owner_email: EmailStr | None = None
    owner_name: str | None = Field(default=None, min_length=1, max_length=120)
    owner_password: str | None = Field(default=None, min_length=12, max_length=128)


class AdminOrgPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    plan_code: Literal["free", "starter", "growth", "business"] | None = None
    billing_country: str | None = Field(default=None, min_length=2, max_length=8)
    suspended: bool | None = None
    credit_delta: int = Field(default=0, ge=-100000, le=100000)
    reason: str = Field(default="Admin update", max_length=200)


class AdminUserCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    organization_id: str | None = Field(default=None, max_length=32)
    org_name: str | None = Field(default=None, min_length=1, max_length=160)
    role: Literal["owner", "security_admin", "analyst", "viewer"] = "owner"
    verified: bool = True
    is_superadmin: bool = False


class AdminUserPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None
    verified: bool | None = None
    is_superadmin: bool | None = None
    suspended: bool | None = None
    new_password: str | None = Field(default=None, min_length=12, max_length=128)
    reset_2fa: bool = False
    organization_id: str | None = Field(default=None, max_length=32)
    role: Literal["owner", "security_admin", "analyst", "viewer"] | None = None


class AdminAssetCreateIn(BaseModel):
    organization_id: str = Field(min_length=1, max_length=32)
    hostname: str = Field(min_length=1, max_length=300)
    environment: Literal["production", "staging"] = "production"
    verified: bool = False
    auto_authorize: bool = False


class AdminAssetPatchIn(BaseModel):
    hostname: str | None = Field(default=None, min_length=1, max_length=300)
    environment: Literal["production", "staging"] | None = None
    verified: bool | None = None
    suspended: bool | None = None


class AdminFindingPatchIn(BaseModel):
    status: Literal["open", "fixed", "accepted", "false_positive"] | None = None
    severity: Literal["critical", "high", "medium", "low", "informational"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)


class AdminTestEmailIn(BaseModel):
    to: EmailStr
    subject: str = Field(default="Iveraxis Resend integration test", min_length=1, max_length=200)
    message: str = Field(default="Resend email delivery is configured and working properly on Iveraxis.", min_length=1, max_length=2000)


class AdminContactReplyIn(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=4000)


class AdminStorageSignIn(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    expires_in: int = Field(default=3600, ge=60, le=86400)


class AdminStorageDeleteIn(BaseModel):
    path: str = Field(min_length=1, max_length=400)


# ---------- Overview & Integrations ----------

@router.get("/overview")
def overview(_: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    return {
        "users": db.scalar(select(func.count()).select_from(User)) or 0,
        "organizations": db.scalar(select(func.count()).select_from(Organization)) or 0,
        "assets": db.scalar(select(func.count()).select_from(Asset)) or 0,
        "scans": db.scalar(select(func.count()).select_from(Scan)) or 0,
        "findings": db.scalar(select(func.count()).select_from(Finding)) or 0,
        "payments": db.scalar(select(func.count()).select_from(PaymentEvent)) or 0,
        "contacts": db.scalar(select(func.count()).select_from(ContactMessage)) or 0,
        "audit_logs": db.scalar(select(func.count()).select_from(AuditLog)) or 0,
    }


@router.get("/integrations")
def integrations_status(live: bool = False, _: User = Depends(require_superadmin)):
    resend_info = mail.status()
    if live:
        resend_info["live"] = mail.verify_connection()
    supa_info = supabase_client.status_summary()
    if live:
        supa_info["live"] = supabase_client.health_check()
    return {
        "resend": resend_info,
        "supabase": supa_info,
        "billing": {
            "razorpay": bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET),
            "stripe": bool(STRIPE_SECRET_KEY),
        },
        "platform": {
            "zap": zap.available(),
            "turnstile": bool(TURNSTILE_SITE_KEY),
            "redis": bool(REDIS_URL),
            "sentry": bool(SENTRY_DSN),
        },
    }


@router.post("/integrations/test-email")
def send_test_email(body: AdminTestEmailIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    try:
        res = mail.send_detailed(
            body.to,
            body.subject.strip(),
            f"<p>{escape(body.message.strip())}</p><hr><p><small>Sent from Iveraxis Admin Panel by {escape(admin.email)}</small></p>",
            text=body.message.strip(),
            strict=True,
        )
    except ValueError as e:
        raise HTTPException(422, str(e))
    audit(db, None, admin.id, "admin.email.test", body.to, ip=client_ip(request))
    db.commit()
    return {"ok": True, "id": res.get("id", ""), "to": body.to}


@router.post("/integrations/test-supabase")
def test_supabase(ensure_bucket: bool = False, request: Request = None, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    health = supabase_client.health_check()
    bucket_res = None
    if ensure_bucket and supabase_client.is_configured():
        try:
            bucket_res = supabase_client.ensure_bucket()
        except Exception as e:
            raise HTTPException(422, str(e))
    if request:
        audit(db, None, admin.id, "admin.supabase.test", str(health.get("reachable", False)), ip=client_ip(request))
        db.commit()
    return {"health": health, "bucket": bucket_res}


@router.get("/storage/reports")
def list_storage_reports(prefix: str = "", _: User = Depends(require_superadmin)):
    if not supabase_client.is_configured():
        return {"configured": False, "items": []}
    try:
        items = supabase_client.list_reports(prefix=prefix)
        return {"configured": True, "items": items}
    except Exception as e:
        raise HTTPException(502, f"Supabase Storage error: {e}")


@router.post("/storage/reports/sign")
def sign_storage_report(body: AdminStorageSignIn, _: User = Depends(require_superadmin)):
    if not supabase_client.is_configured():
        raise HTTPException(400, "Supabase Storage is not configured.")
    try:
        url = supabase_client.create_signed_url(body.path, expires_in=body.expires_in)
        if not url:
            raise HTTPException(404, "Could not create signed URL.")
        return {"url": url}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"Supabase Storage error: {e}")


@router.post("/storage/reports/delete")
def delete_storage_report(body: AdminStorageDeleteIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    if not supabase_client.is_configured():
        raise HTTPException(400, "Supabase Storage is not configured.")
    try:
        ok = supabase_client.delete_report(body.path)
        audit(db, None, admin.id, "admin.storage.deleted", body.path[:120], ip=client_ip(request))
        db.commit()
        return {"ok": ok}
    except Exception as e:
        raise HTTPException(502, f"Supabase Storage error: {e}")


# ---------- Organizations CRUD ----------

@router.get("/organizations")
def list_organizations(q: str | None = None, _: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    stmt = select(Organization).order_by(Organization.created_at.desc()).limit(200)
    if q and q.strip():
        stmt = stmt.where(Organization.name.ilike(f"%{q.strip()}%"))
    orgs = db.scalars(stmt).all()
    out = []
    for o in orgs:
        acc = db.get(CreditAccount, o.id)
        members = db.scalar(select(func.count()).select_from(OrganizationMember).where(OrganizationMember.organization_id == o.id)) or 0
        assets = db.scalar(select(func.count()).select_from(Asset).where(Asset.organization_id == o.id)) or 0
        scans = db.scalar(select(func.count()).select_from(Scan).where(Scan.organization_id == o.id)) or 0
        out.append({
            "id": o.id,
            "name": o.name,
            "plan_code": o.plan_code,
            "billing_country": o.billing_country,
            "suspended": o.suspended,
            "members": members,
            "assets": assets,
            "scans": scans,
            "credits_balance": acc.balance if acc else 0,
            "credits_reserved": acc.reserved if acc else 0,
            "created_at": o.created_at.isoformat(),
        })
    return out


@router.post("/organizations", status_code=201)
def create_organization(body: AdminOrgCreateIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    org = Organization(name=body.name.strip(), plan_code=body.plan_code, billing_country=body.billing_country.upper())
    db.add(org)
    db.flush()
    db.add(CreditAccount(organization_id=org.id, balance=body.initial_credits, reserved=0))
    if body.initial_credits:
        db.add(CreditTransaction(
            organization_id=org.id,
            delta=body.initial_credits,
            kind="grant",
            description="Initial admin organization credits",
        ))
    if body.owner_email:
        email = body.owner_email.lower()
        existing = db.scalar(select(User).where(User.email == email))
        if existing:
            if db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == existing.id)):
                raise HTTPException(409, "Owner email already belongs to another organization.")
            owner = existing
        else:
            if not body.owner_password:
                raise HTTPException(422, "Provide owner_password (12+ chars) when creating a new owner account.")
            owner = User(
                email=email,
                name=(body.owner_name or email.split("@")[0]).strip(),
                password_hash=ph.hash(body.owner_password),
                email_verified_at=now(),
            )
            db.add(owner)
            db.flush()
        db.add(OrganizationMember(user_id=owner.id, organization_id=org.id, role="owner"))

    audit(db, org.id, admin.id, "admin.org.created", org.name, ip=client_ip(request))
    db.commit()
    return {"id": org.id, "name": org.name, "plan_code": org.plan_code}


@router.patch("/organizations/{org_id}")
def update_organization(org_id: str, body: AdminOrgPatchIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    o = db.get(Organization, org_id)
    if not o:
        raise HTTPException(404, "Organization not found.")
    if body.name is not None:
        o.name = body.name.strip()
    if body.plan_code is not None and body.plan_code in PLANS:
        o.plan_code = body.plan_code
    if body.billing_country is not None:
        o.billing_country = body.billing_country.upper()
    if body.suspended is not None:
        o.suspended = body.suspended
        if body.suspended:
            member_ids = db.scalars(select(OrganizationMember.user_id).where(OrganizationMember.organization_id == o.id)).all()
            if member_ids:
                db.execute(delete(UserSession).where(UserSession.user_id.in_(member_ids)))
    if body.credit_delta != 0:
        acc = ensure_credit_account(db, o.id)
        acc.balance = max(0, acc.balance + body.credit_delta)
        acc.updated_at = now()
        db.add(CreditTransaction(
            organization_id=o.id,
            delta=body.credit_delta,
            kind="adjust",
            description=f"Admin adjustment: {body.reason}",
        ))
    audit(db, o.id, admin.id, "admin.org.updated", o.name, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.delete("/organizations/{org_id}")
def delete_organization(org_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    o = db.get(Organization, org_id)
    if not o:
        raise HTTPException(404, "Organization not found.")
    own_membership = db.scalar(
        select(OrganizationMember).where(OrganizationMember.organization_id == o.id, OrganizationMember.user_id == admin.id)
    )
    if own_membership:
        raise HTTPException(400, "Cannot delete the organization you currently belong to.")
    db.execute(delete(AssetVerification).where(AssetVerification.asset_id.in_(select(Asset.id).where(Asset.organization_id == o.id))))
    db.execute(delete(AssetAuthorization).where(AssetAuthorization.asset_id.in_(select(Asset.id).where(Asset.organization_id == o.id))))
    db.execute(delete(Scan).where(Scan.organization_id == o.id))
    db.execute(delete(Finding).where(Finding.organization_id == o.id))
    db.execute(delete(Asset).where(Asset.organization_id == o.id))
    db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.organization_id == o.id))
    db.execute(delete(OrganizationMember).where(OrganizationMember.organization_id == o.id))
    db.execute(delete(CreditTransaction).where(CreditTransaction.organization_id == o.id))
    db.execute(delete(CreditAccount).where(CreditAccount.organization_id == o.id))
    audit(db, None, admin.id, "admin.org.deleted", o.name, ip=client_ip(request))
    db.delete(o)
    db.commit()
    return {"ok": True}


@router.post("/organizations/{org_id}/suspend")
def suspend_org(org_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    o = db.get(Organization, org_id)
    if not o:
        raise HTTPException(404, "Organization not found.")
    o.suspended = True
    member_ids = db.scalars(select(OrganizationMember.user_id).where(OrganizationMember.organization_id == o.id)).all()
    if member_ids:
        db.execute(delete(UserSession).where(UserSession.user_id.in_(member_ids)))
    audit(db, o.id, admin.id, "admin.org.suspended", o.name, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/organizations/{org_id}/unsuspend")
def unsuspend_org(org_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    o = db.get(Organization, org_id)
    if not o:
        raise HTTPException(404, "Organization not found.")
    o.suspended = False
    audit(db, o.id, admin.id, "admin.org.unsuspended", o.name, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/organizations/{org_id}/credits")
def adjust_org_plan_or_credits(org_id: str, body: AdminCreditPatchIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    o = db.get(Organization, org_id)
    if not o:
        raise HTTPException(404, "Organization not found.")
    if body.plan_code and body.plan_code in PLANS:
        o.plan_code = body.plan_code
    if body.credit_delta != 0:
        acc = ensure_credit_account(db, o.id)
        acc.balance = max(0, acc.balance + body.credit_delta)
        acc.updated_at = now()
        db.add(CreditTransaction(
            organization_id=o.id,
            delta=body.credit_delta,
            kind="adjust",
            description=f"Admin adjustment: {body.reason}",
        ))
    audit(db, o.id, admin.id, "admin.org.billing", f"{body.plan_code or o.plan_code}:{body.credit_delta}", ip=client_ip(request))
    db.commit()
    return {"ok": True}


# ---------- Users CRUD ----------

@router.get("/users")
def list_users(q: str | None = None, _: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    stmt = select(User).order_by(User.created_at.desc()).limit(200)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where((User.email.ilike(pat)) | (User.name.ilike(pat)))
    rows = db.scalars(stmt).all()
    org_map = {o.id: o.name for o in db.scalars(select(Organization)).all()}
    mem_map = {m.user_id: m for m in db.scalars(select(OrganizationMember)).all()}
    return [
        {
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "verified": u.email_verified_at is not None,
            "totp_enabled": u.totp_enabled,
            "is_superadmin": u.is_superadmin,
            "suspended": u.suspended,
            "organization_id": mem_map[u.id].organization_id if u.id in mem_map else None,
            "organization_name": org_map.get(mem_map[u.id].organization_id, "") if u.id in mem_map else "",
            "role": mem_map[u.id].role if u.id in mem_map else None,
            "created_at": u.created_at.isoformat(),
        }
        for u in rows
    ]


@router.post("/users", status_code=201)
def create_user(body: AdminUserCreateIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "A user with that email already exists.")

    org: Organization | None = None
    if body.organization_id:
        org = db.get(Organization, body.organization_id)
        if not org:
            raise HTTPException(404, "Organization not found.")
    elif body.org_name:
        org = Organization(name=body.org_name.strip())
        db.add(org)
        db.flush()
        db.add(CreditAccount(organization_id=org.id, balance=10, reserved=0))
        db.add(CreditTransaction(organization_id=org.id, delta=10, kind="grant", description="Free trial credits"))

    u = User(
        email=email,
        name=body.name.strip(),
        password_hash=ph.hash(body.password),
        email_verified_at=now() if body.verified else None,
        is_superadmin=body.is_superadmin,
    )
    db.add(u)
    db.flush()
    if org:
        db.add(OrganizationMember(user_id=u.id, organization_id=org.id, role=body.role))

    audit(db, org.id if org else None, admin.id, "admin.user.created", u.email, ip=client_ip(request))
    db.commit()
    return {"id": u.id, "email": u.email, "name": u.name}


@router.patch("/users/{user_id}")
def update_user(user_id: str, body: AdminUserPatchIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    if u.id == admin.id:
        if body.suspended is True:
            raise HTTPException(400, "Cannot suspend yourself.")
        if body.is_superadmin is False:
            raise HTTPException(400, "Cannot remove your own superadmin access.")

    if body.name is not None:
        u.name = body.name.strip()
    if body.email is not None:
        new_email = body.email.lower()
        existing = db.scalar(select(User).where(User.email == new_email, User.id != u.id))
        if existing:
            raise HTTPException(409, "That email is already used by another user.")
        u.email = new_email
    if body.verified is True and not u.email_verified_at:
        u.email_verified_at = now()
    elif body.verified is False:
        u.email_verified_at = None
    if body.is_superadmin is not None:
        u.is_superadmin = body.is_superadmin
    if body.suspended is not None:
        u.suspended = body.suspended
        if body.suspended:
            db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    if body.new_password:
        u.password_hash = ph.hash(body.new_password)
        u.failed_logins, u.locked_until = 0, None
        db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    if body.reset_2fa:
        u.totp_enabled = False
        u.totp_secret = None
        u.totp_recovery_hashes = []

    if body.organization_id is not None:
        target_org = db.get(Organization, body.organization_id)
        if not target_org:
            raise HTTPException(404, "Organization not found.")
        db.execute(delete(OrganizationMember).where(OrganizationMember.user_id == u.id))
        db.add(OrganizationMember(user_id=u.id, organization_id=target_org.id, role=body.role or "analyst"))
    elif body.role is not None:
        mem = db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == u.id))
        if mem:
            mem.role = body.role

    audit(db, None, admin.id, "admin.user.updated", u.email, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/revoke-sessions")
def revoke_user_sessions(user_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    audit(db, None, admin.id, "admin.user.sessions_revoked", u.email, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.delete("/users/{user_id}")
def delete_user(user_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    if u.id == admin.id:
        raise HTTPException(400, "Cannot delete your own admin account.")
    # Reassign non-nullable creator FKs to acting admin so audit/scan records stay intact
    db.execute(update(Scan).where(Scan.created_by == u.id).values(created_by=admin.id))
    db.execute(update(AssetAuthorization).where(AssetAuthorization.created_by == u.id).values(created_by=admin.id))
    db.execute(update(AssetVerification).where(AssetVerification.verified_by == u.id).values(verified_by=admin.id))
    db.execute(delete(OrganizationInvitation).where(OrganizationInvitation.invited_by == u.id))
    db.execute(delete(OrganizationMember).where(OrganizationMember.user_id == u.id))
    db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    audit(db, None, admin.id, "admin.user.deleted", u.email, ip=client_ip(request))
    db.delete(u)
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/suspend")
def suspend_user(user_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    if u.id == admin.id:
        raise HTTPException(400, "Cannot suspend yourself.")
    u.suspended = True
    db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    audit(db, None, admin.id, "admin.user.suspended", u.email, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/unsuspend")
def unsuspend_user(user_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    u.suspended = False
    audit(db, None, admin.id, "admin.user.unsuspended", u.email, ip=client_ip(request))
    db.commit()
    return {"ok": True}


# ---------- Assets / Websites CRUD ----------

@router.get("/assets")
def list_assets(q: str | None = None, organization_id: str | None = None, _: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    stmt = select(Asset).order_by(Asset.created_at.desc()).limit(200)
    if organization_id:
        stmt = stmt.where(Asset.organization_id == organization_id)
    if q and q.strip():
        stmt = stmt.where(Asset.hostname.ilike(f"%{q.strip()}%"))
    rows = db.scalars(stmt).all()
    org_map = {o.id: o.name for o in db.scalars(select(Organization)).all()}
    scan_counts = dict(db.execute(select(Scan.asset_id, func.count()).group_by(Scan.asset_id)).all())
    return [
        {
            "id": a.id,
            "organization_id": a.organization_id,
            "organization_name": org_map.get(a.organization_id, ""),
            "hostname": a.hostname,
            "environment": a.environment,
            "verified": a.verified_at is not None,
            "verified_until": a.verified_until.isoformat() if a.verified_until else None,
            "suspended": a.suspended,
            "scans": scan_counts.get(a.id, 0),
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.post("/assets", status_code=201)
def create_asset(body: AdminAssetCreateIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    org = db.get(Organization, body.organization_id)
    if not org:
        raise HTTPException(404, "Organization not found.")
    try:
        host = clean_hostname(body.hostname)
    except ValueError as e:
        raise HTTPException(422, str(e))

    a = Asset(
        organization_id=org.id,
        hostname=host,
        environment=body.environment,
        verify_token=secrets.token_urlsafe(24),
        verified_at=now() if body.verified else None,
        verified_until=(now() + timedelta(days=90)) if body.verified else None,
    )
    db.add(a)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This organization already has that website.")

    if body.verified:
        db.add(AssetVerification(asset_id=a.id, method="admin", evidence=f"Verified by admin {admin.email}", verified_by=admin.id))
        if body.auto_authorize:
            db.add(AssetAuthorization(
                asset_id=a.id,
                created_by=admin.id,
                paths=["/"],
                excluded_paths=[],
                categories=["quick", "standard"],
                intensity="low",
                tz="Asia/Kolkata",
                expires_at=now() + timedelta(days=30),
            ))

    audit(db, org.id, admin.id, "admin.asset.created", a.hostname, ip=client_ip(request))
    db.commit()
    return {"id": a.id, "hostname": a.hostname, "organization_id": a.organization_id}


@router.patch("/assets/{asset_id}")
def update_asset(asset_id: str, body: AdminAssetPatchIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a:
        raise HTTPException(404, "Website not found.")
    if body.hostname is not None:
        try:
            a.hostname = clean_hostname(body.hostname)
        except ValueError as e:
            raise HTTPException(422, str(e))
    if body.environment is not None:
        a.environment = body.environment
    if body.verified is True:
        a.verified_at = a.verified_at or now()
        a.verified_until = now() + timedelta(days=90)
        db.add(AssetVerification(asset_id=a.id, method="admin", evidence=f"Verified by admin {admin.email}", verified_by=admin.id))
    elif body.verified is False:
        a.verified_at = None
        a.verified_until = None
    if body.suspended is not None:
        a.suspended = body.suspended
    audit(db, a.organization_id, admin.id, "admin.asset.updated", a.hostname, ip=client_ip(request))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That hostname already exists for this organization.")
    return {"ok": True}


@router.delete("/assets/{asset_id}")
def delete_asset(asset_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a:
        raise HTTPException(404, "Website not found.")
    db.execute(delete(AssetVerification).where(AssetVerification.asset_id == a.id))
    db.execute(delete(AssetAuthorization).where(AssetAuthorization.asset_id == a.id))
    db.execute(delete(Finding).where(Finding.asset_id == a.id))
    db.execute(delete(Scan).where(Scan.asset_id == a.id))
    audit(db, a.organization_id, admin.id, "admin.asset.deleted", a.hostname, ip=client_ip(request))
    db.delete(a)
    db.commit()
    return {"ok": True}


@router.post("/assets/{asset_id}/suspend")
def suspend_asset(asset_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a:
        raise HTTPException(404, "Website not found.")
    a.suspended = True
    audit(db, a.organization_id, admin.id, "admin.asset.suspended", a.hostname, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/assets/{asset_id}/unsuspend")
def unsuspend_asset(asset_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    a = db.get(Asset, asset_id)
    if not a:
        raise HTTPException(404, "Website not found.")
    a.suspended = False
    audit(db, a.organization_id, admin.id, "admin.asset.unsuspended", a.hostname, ip=client_ip(request))
    db.commit()
    return {"ok": True}


# ---------- Scans & Findings Admin Management ----------

@router.get("/scans")
def list_all_scans(status: str | None = None, organization_id: str | None = None, _: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    stmt = select(Scan).order_by(Scan.created_at.desc()).limit(100)
    if status:
        stmt = stmt.where(Scan.status == status)
    if organization_id:
        stmt = stmt.where(Scan.organization_id == organization_id)
    rows = db.scalars(stmt).all()
    org_map = {o.id: o.name for o in db.scalars(select(Organization)).all()}
    asset_map = {a.id: a.hostname for a in db.scalars(select(Asset)).all()}
    finding_counts = dict(db.execute(select(Finding.last_scan_id, func.count()).group_by(Finding.last_scan_id)).all())
    return [
        {
            "id": s.id,
            "organization_id": s.organization_id,
            "organization_name": org_map.get(s.organization_id, ""),
            "asset_id": s.asset_id,
            "hostname": asset_map.get(s.asset_id, ""),
            "category": s.category,
            "status": s.status,
            "progress": s.progress,
            "stage": s.stage,
            "error": s.error,
            "credit_cost": s.credit_cost,
            "findings_count": finding_counts.get(s.id, 0),
            "created_at": s.created_at.isoformat(),
            "finished_at": s.finished_at.isoformat() if s.finished_at else None,
        }
        for s in rows
    ]


@router.post("/scans/{scan_id}/cancel")
def admin_cancel_scan(scan_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    s = db.get(Scan, scan_id)
    if not s:
        raise HTTPException(404, "Scan not found.")
    if s.status in ("completed", "failed", "cancelled"):
        return {"ok": True, "status": s.status}
    if s.status == "queued":
        s.status, s.finished_at = "cancelled", now()
        refund_credits(db, s, "Cancelled by admin")
    else:
        s.cancel_requested = True
    audit(db, s.organization_id, admin.id, "admin.scan.cancelled", s.id, ip=client_ip(request))
    db.commit()
    return {"ok": True, "status": s.status}


@router.post("/scans/{scan_id}/archive")
def admin_archive_scan_report(scan_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    s = db.get(Scan, scan_id)
    if not s:
        raise HTTPException(404, "Scan not found.")
    if not supabase_client.is_configured():
        raise HTTPException(400, "Supabase Storage is not configured (set SUPABASE_URL and keys).")
    pdf_bytes = build_scan_pdf(db, s)
    try:
        path = supabase_client.upload_report(f"{s.organization_id}/{s.id}.pdf", pdf_bytes)
    except Exception as e:
        raise HTTPException(502, f"Failed to upload report to Supabase Storage: {e}")
    audit(db, s.organization_id, admin.id, "admin.scan.archived", path or s.id, ip=client_ip(request))
    db.commit()
    return {"ok": True, "path": path}


@router.delete("/scans/{scan_id}")
def admin_delete_scan(scan_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    s = db.get(Scan, scan_id)
    if not s:
        raise HTTPException(404, "Scan not found.")
    audit(db, s.organization_id, admin.id, "admin.scan.deleted", s.id, ip=client_ip(request))
    db.delete(s)
    db.commit()
    return {"ok": True}


@router.get("/findings")
def list_all_findings(severity: str | None = None, status: str | None = None, organization_id: str | None = None, _: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    stmt = select(Finding).order_by(Finding.last_seen.desc()).limit(150)
    if severity:
        stmt = stmt.where(Finding.severity == severity)
    if status:
        stmt = stmt.where(Finding.status == status)
    if organization_id:
        stmt = stmt.where(Finding.organization_id == organization_id)
    rows = db.scalars(stmt).all()
    org_map = {o.id: o.name for o in db.scalars(select(Organization)).all()}
    asset_map = {a.id: a.hostname for a in db.scalars(select(Asset)).all()}
    return [
        {
            "id": f.id,
            "organization_id": f.organization_id,
            "organization_name": org_map.get(f.organization_id, ""),
            "hostname": asset_map.get(f.asset_id, ""),
            "title": f.title,
            "severity": f.severity,
            "confidence": f.confidence,
            "status": f.status,
            "url": f.url,
            "last_seen": f.last_seen.isoformat(),
        }
        for f in rows
    ]


@router.patch("/findings/{finding_id}")
def admin_update_finding(finding_id: str, body: AdminFindingPatchIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    f = db.get(Finding, finding_id)
    if not f:
        raise HTTPException(404, "Finding not found.")
    if body.status is not None:
        f.status = body.status
    if body.severity is not None:
        f.severity = body.severity
    if body.title is not None:
        f.title = body.title.strip()
    audit(db, f.organization_id, admin.id, "admin.finding.updated", f.id, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.delete("/findings/{finding_id}")
def admin_delete_finding(finding_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    f = db.get(Finding, finding_id)
    if not f:
        raise HTTPException(404, "Finding not found.")
    audit(db, f.organization_id, admin.id, "admin.finding.deleted", f.title[:100], ip=client_ip(request))
    db.delete(f)
    db.commit()
    return {"ok": True}


# ---------- Contact Messages CRUD + Resend Reply ----------

@router.get("/contacts")
def list_contacts(_: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    rows = db.scalars(select(ContactMessage).order_by(ContactMessage.created_at.desc()).limit(200)).all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "email": c.email,
            "message": c.message,
            "ip": c.ip,
            "created_at": c.created_at.isoformat(),
        }
        for c in rows
    ]


@router.post("/contacts/{msg_id}/reply")
def reply_contact(msg_id: str, body: AdminContactReplyIn, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    c = db.get(ContactMessage, msg_id)
    if not c:
        raise HTTPException(404, "Message not found.")
    try:
        res = mail.send_detailed(
            c.email,
            body.subject.strip(),
            f"<p>Hi {escape(c.name)},</p><p>{escape(body.message.strip()).replace(chr(10), '<br>')}</p>",
            text=body.message.strip(),
            reply_to=admin.email,
            strict=True,
        )
    except ValueError as e:
        raise HTTPException(422, str(e))
    audit(db, None, admin.id, "admin.contact.replied", c.email, ip=client_ip(request))
    db.commit()
    return {"ok": True, "id": res.get("id", "")}


@router.delete("/contacts/{msg_id}")
def delete_contact(msg_id: str, request: Request, admin: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    c = db.get(ContactMessage, msg_id)
    if not c:
        raise HTTPException(404, "Message not found.")
    audit(db, None, admin.id, "admin.contact.deleted", c.email, ip=client_ip(request))
    db.delete(c)
    db.commit()
    return {"ok": True}


# ---------- Audit Logs ----------

@router.get("/audit-logs")
def all_audit_logs(organization_id: str | None = None, action: str | None = None, limit: int = 100, _: User = Depends(require_superadmin), db: Session = Depends(get_db)):
    q = select(AuditLog)
    if organization_id:
        q = q.where(AuditLog.organization_id == organization_id)
    if action:
        q = q.where(AuditLog.action.contains(action))
    rows = db.scalars(q.order_by(AuditLog.at.desc()).limit(min(limit, 300))).all()
    return [
        {"id": r.id, "organization_id": r.organization_id, "user_id": r.user_id, "action": r.action, "target": r.target, "result": r.result, "ip": r.ip, "at": r.at.isoformat()}
        for r in rows
    ]
