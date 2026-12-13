"""Team members, invitations, and organization audit log viewer."""
import secrets
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import mail
from .audit import audit
from .auth import Ctx, org_ctx, ph, sha
from .config import FRONTEND_URL
from .db import get_db
from .models import AuditLog, Organization, OrganizationInvitation, OrganizationMember, User, now
from .plans import plan_for
from .ratelimit import client_ip, throttle

router = APIRouter(prefix="/api", tags=["team"])


class InviteIn(BaseModel):
    email: EmailStr
    role: Literal["security_admin", "analyst", "viewer"] = "analyst"


class AcceptInviteIn(BaseModel):
    token: str = Field(max_length=120)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    password: str | None = Field(default=None, min_length=12, max_length=128)


class RolePatchIn(BaseModel):
    role: Literal["security_admin", "analyst", "viewer"]


def _require_admin(ctx: Ctx) -> None:
    if ctx.role not in ("owner", "security_admin"):
        raise HTTPException(403, "Only owners and security admins can manage team members.")


@router.get("/team")
def list_team(ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    rows = db.execute(
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.organization_id == ctx.org_id)
        .order_by(User.created_at)
    ).all()
    org = db.get(Organization, ctx.org_id)
    plan = plan_for(org)
    invites = []
    if ctx.role in ("owner", "security_admin"):
        inv_rows = db.scalars(
            select(OrganizationInvitation)
            .where(
                OrganizationInvitation.organization_id == ctx.org_id,
                OrganizationInvitation.accepted_at.is_(None),
                OrganizationInvitation.expires_at > now(),
            )
            .order_by(OrganizationInvitation.created_at.desc())
        ).all()
        invites = [{"id": i.id, "email": i.email, "role": i.role, "expires_at": i.expires_at.isoformat()} for i in inv_rows]
    return {
        "max_members": plan.max_members,
        "members": [
            {"user_id": u.id, "name": u.name, "email": u.email, "role": m.role, "totp_enabled": u.totp_enabled, "suspended": u.suspended}
            for m, u in rows
        ],
        "invitations": invites,
    }


@router.post("/team/invite", status_code=201, dependencies=[Depends(throttle)])
def invite_member(body: InviteIn, request: Request, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    _require_admin(ctx)
    org = db.get(Organization, ctx.org_id)
    plan = plan_for(org)
    member_count = len(db.scalars(select(OrganizationMember.user_id).where(OrganizationMember.organization_id == ctx.org_id)).all())
    pending_count = len(
        db.scalars(
            select(OrganizationInvitation.id).where(
                OrganizationInvitation.organization_id == ctx.org_id,
                OrganizationInvitation.accepted_at.is_(None),
                OrganizationInvitation.expires_at > now(),
            )
        ).all()
    )
    if member_count + pending_count >= plan.max_members:
        raise HTTPException(402, f"Your {plan.name} plan allows up to {plan.max_members} team member{'s' if plan.max_members != 1 else ''}. Upgrade to invite more.")

    email = body.email.lower()
    existing_user = db.scalar(select(User).where(User.email == email))
    if existing_user:
        if db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == existing_user.id)):
            raise HTTPException(409, "That user already belongs to an organization.")

    db.execute(
        delete(OrganizationInvitation).where(
            OrganizationInvitation.organization_id == ctx.org_id,
            OrganizationInvitation.email == email,
            OrganizationInvitation.accepted_at.is_(None),
        )
    )
    raw = secrets.token_urlsafe(32)
    inv = OrganizationInvitation(
        organization_id=ctx.org_id,
        email=email,
        role=body.role,
        invited_by=ctx.user.id,
        token_hash=sha(raw),
        expires_at=now() + timedelta(days=7),
    )
    db.add(inv)
    audit(db, ctx.org_id, ctx.user.id, "team.invited", f"{email}:{body.role}", ip=client_ip(request))
    db.commit()

    link = f"{FRONTEND_URL}/accept-invite?token={raw}"
    mail.send(
        email,
        f"You are invited to {org.name} on Iveraxis",
        f'<p>{ctx.user.name} invited you to join <b>{org.name}</b> as <b>{body.role}</b>.</p><p><a href="{link}">Accept invitation</a> (valid for 7 days).</p>',
        link,
    )
    return {"id": inv.id, "email": inv.email, "role": inv.role, "expires_at": inv.expires_at.isoformat()}


@router.post("/team/accept", dependencies=[Depends(throttle)])
def accept_invite(body: AcceptInviteIn, request: Request, db: Session = Depends(get_db)):
    inv = db.scalar(select(OrganizationInvitation).where(OrganizationInvitation.token_hash == sha(body.token)))
    if not inv or inv.accepted_at or inv.expires_at < now():
        raise HTTPException(400, "This invitation is invalid or has expired.")
    user = db.scalar(select(User).where(User.email == inv.email))
    if user:
        if db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id)):
            raise HTTPException(409, "This email already belongs to an organization.")
        if not user.email_verified_at:
            user.email_verified_at = now()
    else:
        if not body.name or not body.password:
            raise HTTPException(422, "Enter your name and a password of at least 12 characters to accept this invitation.")
        user = User(email=inv.email, name=body.name.strip(), password_hash=ph.hash(body.password), email_verified_at=now())
        db.add(user)
        db.flush()

    db.add(OrganizationMember(user_id=user.id, organization_id=inv.organization_id, role=inv.role))
    inv.accepted_at = now()
    audit(db, inv.organization_id, user.id, "team.accepted", user.email, ip=client_ip(request))
    db.commit()
    return {"message": "Invitation accepted. You can sign in now."}


@router.patch("/team/members/{user_id}")
def update_member_role(user_id: str, body: RolePatchIn, request: Request, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    if ctx.role != "owner":
        raise HTTPException(403, "Only the organization owner can change roles.")
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.organization_id == ctx.org_id, OrganizationMember.user_id == user_id))
    if not m:
        raise HTTPException(404, "Member not found.")
    if m.role == "owner":
        raise HTTPException(400, "Cannot demote the organization owner.")
    m.role = body.role
    audit(db, ctx.org_id, ctx.user.id, "team.role", f"{user_id}:{body.role}", ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.delete("/team/members/{user_id}")
def remove_member(user_id: str, request: Request, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    if ctx.role != "owner":
        raise HTTPException(403, "Only the organization owner can remove members.")
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.organization_id == ctx.org_id, OrganizationMember.user_id == user_id))
    if not m:
        raise HTTPException(404, "Member not found.")
    if m.role == "owner":
        raise HTTPException(400, "Cannot remove the organization owner.")
    db.delete(m)
    audit(db, ctx.org_id, ctx.user.id, "team.removed", user_id, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.delete("/team/invitations/{invite_id}")
def revoke_invite(invite_id: str, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    _require_admin(ctx)
    inv = db.get(OrganizationInvitation, invite_id)
    if not inv or inv.organization_id != ctx.org_id:
        raise HTTPException(404, "Invitation not found.")
    db.delete(inv)
    db.commit()
    return {"ok": True}


@router.get("/audit-logs")
def org_audit_logs(limit: int = 100, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    _require_admin(ctx)
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.organization_id == ctx.org_id)
        .order_by(AuditLog.at.desc())
        .limit(min(limit, 200))
    ).all()
    return [
        {"id": r.id, "user_id": r.user_id, "action": r.action, "target": r.target, "result": r.result, "ip": r.ip, "at": r.at.isoformat()}
        for r in rows
    ]
