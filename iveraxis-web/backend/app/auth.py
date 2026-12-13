import hashlib
import io
import secrets
from dataclasses import dataclass
from datetime import timedelta
from html import escape

import pyotp
import segno
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import mail
from .audit import audit
from .config import ADMIN_EMAILS, COOKIE_SECURE, FRONTEND_URL, LOCKOUT_MINUTES, MAX_FAILED_LOGINS, SESSION_DAYS, TURNSTILE_SITE_KEY
from .db import get_db
from .models import CreditAccount, CreditTransaction, EmailToken, LoginEvent, Organization, OrganizationMember, User, UserSession, now
from .ratelimit import check_rate_limit, client_ip, throttle, verify_captcha

router = APIRouter(prefix="/api/auth", tags=["auth"])
ph = PasswordHasher()  # Argon2id by default
DUMMY_HASH = ph.hash("not-a-real-password")  # keeps unknown-email logins as slow as real ones
COOKIE = "iv_session"


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


class Password(BaseModel):
    password: str = Field(min_length=12, max_length=128)


class RegisterIn(Password):
    name: str = Field(min_length=1, max_length=120)
    org: str = Field(min_length=1, max_length=160)
    email: EmailStr
    captcha_token: str | None = Field(default=None, max_length=4096)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    totp_code: str | None = Field(default=None, max_length=32)


class TokenIn(BaseModel):
    token: str = Field(max_length=100)


class ResetIn(Password):
    token: str = Field(max_length=100)


class EmailIn(BaseModel):
    email: EmailStr


class TwoFactorCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=32)


class TwoFactorVerifyIn(BaseModel):
    challenge_token: str = Field(max_length=120)
    code: str = Field(min_length=6, max_length=32)


class TwoFactorDisableIn(BaseModel):
    password: str = Field(max_length=128)
    code: str = Field(min_length=6, max_length=32)


class ProfilePatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


def issue_token(db: Session, user: User, kind: str, hours: float) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(EmailToken(user_id=user.id, kind=kind, token_hash=sha(raw), expires_at=now() + timedelta(hours=hours)))
    return raw


def use_token(db: Session, raw: str, kind: str) -> User:
    t = db.scalar(select(EmailToken).where(EmailToken.token_hash == sha(raw), EmailToken.kind == kind))
    if not t or t.used_at or t.expires_at < now():
        raise HTTPException(400, "This link is invalid or has expired. Request a new one.")
    t.used_at = now()
    return db.get(User, t.user_id)


def _verify_totp_or_recovery(user: User, raw_code: str) -> bool:
    code = raw_code.strip().replace(" ", "").upper()
    if user.totp_secret and code.isdigit() and len(code) == 6:
        if pyotp.TOTP(user.totp_secret).verify(code, valid_window=1):
            return True
    hashed = sha(code)
    hashes = list(user.totp_recovery_hashes or [])
    if hashed in hashes:
        hashes.remove(hashed)
        user.totp_recovery_hashes = hashes
        return True
    return False


def _issue_session(db: Session, user: User, request: Request, response: Response) -> None:
    raw = secrets.token_urlsafe(32)
    db.add(UserSession(
        user_id=user.id,
        token_hash=sha(raw),
        expires_at=now() + timedelta(days=SESSION_DAYS),
        user_agent=request.headers.get("user-agent", "")[:300],
        ip=client_ip(request),
    ))
    db.commit()
    response.set_cookie(COOKIE, raw, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=COOKIE_SECURE, path="/")


def me_payload(db: Session, user: User) -> dict:
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id))
    org = db.get(Organization, m.organization_id) if m else None
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "org": org.name if org else None,
        "org_id": org.id if org else None,
        "plan": org.plan_code if org else "free",
        "role": m.role if m else None,
        "totp_enabled": user.totp_enabled,
        "is_superadmin": user.is_superadmin,
    }


def _send_login_alert(user: User, request: Request) -> None:
    ip = client_ip(request)
    reset_link = f"{FRONTEND_URL}/forgot-password"
    timestamp = now().strftime("%Y-%m-%d %H:%M UTC")
    text = (
        f"Hi {user.name}, a sign-in to your Iveraxis account completed at {timestamp} "
        f"from IP address {ip}. If this wasn't you, reset your password: {reset_link}"
    )
    html = (
        f"<p>Hi {escape(user.name)},</p>"
        f"<p>A sign-in to your Iveraxis account completed at {escape(timestamp)} "
        f"from IP address <strong>{escape(ip)}</strong>.</p>"
        f'<p>If this wasn\'t you, <a href="{escape(reset_link, quote=True)}">reset your password</a>.</p>'
    )
    mail.send_detailed(
        user.email,
        "New sign-in to your Iveraxis account",
        html,
        link=reset_link,
        text=text,
    )


def current_session(iv_session: str | None = Cookie(default=None), db: Session = Depends(get_db)) -> tuple[User, UserSession]:
    s = db.scalar(select(UserSession).where(UserSession.token_hash == sha(iv_session or "")))
    if not s or s.expires_at < now():
        raise HTTPException(401, "Not signed in.")
    user = db.get(User, s.user_id)
    if not user or user.suspended:
        raise HTTPException(403, "This account is suspended.")
    return user, s


def current_user(pair: tuple[User, UserSession] = Depends(current_session)) -> User:
    return pair[0]


@router.get("/config")
def auth_config():
    return {"turnstile_site_key": TURNSTILE_SITE_KEY}


@router.post("/register", status_code=202, dependencies=[Depends(throttle)])
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    verify_captcha(body.captcha_token, ip)
    email = body.email.lower()
    # same answer whether or not the email exists, so this cannot be used to find accounts
    if not db.scalar(select(User).where(User.email == email)):
        user = User(email=email, name=body.name.strip(), password_hash=ph.hash(body.password))
        org = Organization(name=body.org.strip())
        db.add_all([user, org])
        db.flush()
        db.add(OrganizationMember(user_id=user.id, organization_id=org.id, role="owner"))
        db.add(CreditAccount(organization_id=org.id, balance=10, reserved=0))
        db.add(CreditTransaction(organization_id=org.id, delta=10, kind="grant", description="Free trial credits"))
        raw = issue_token(db, user, "verify", 48)
        audit(db, org.id, user.id, "auth.registered", email, ip=ip)
        db.commit()
        link = f"{FRONTEND_URL}/verify-email?token={raw}"
        mail.send(email, "Confirm your Iveraxis email", f'<p>Hi {user.name},</p><p><a href="{link}">Confirm your email</a> to finish creating your account. The link works for 48 hours.</p>', link)
    return {"message": "Check your email for a confirmation link."}


@router.post("/verify-email", dependencies=[Depends(throttle)])
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    user = use_token(db, body.token, "verify")
    user.email_verified_at = now()
    db.commit()
    return {"message": "Email confirmed. You can sign in."}


@router.post("/resend-verification", status_code=202, dependencies=[Depends(throttle)])
def resend_verification(body: EmailIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user and not user.email_verified_at and not user.suspended:
        raw = issue_token(db, user, "verify", 48)
        db.commit()
        link = f"{FRONTEND_URL}/verify-email?token={raw}"
        mail.send(
            user.email,
            "Confirm your Iveraxis email",
            f'<p>Hi {user.name},</p><p><a href="{link}">Confirm your email</a> to finish creating your account. The link works for 48 hours.</p>',
            link,
        )
    return {"message": "If that account exists and still needs confirmation, a fresh link has been sent."}


@router.post("/login", dependencies=[Depends(throttle)])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip, email = client_ip(request), body.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user and user.locked_until and user.locked_until > now():
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")
    ok = False
    try:
        ph.verify(user.password_hash if user else DUMMY_HASH, body.password)
        ok = user is not None
    except VerifyMismatchError:
        pass
    db.add(LoginEvent(user_id=user.id if user else None, email=email, ok=ok, ip=ip))
    if not ok:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED_LOGINS:
                user.locked_until, user.failed_logins = now() + timedelta(minutes=LOCKOUT_MINUTES), 0
        db.commit()
        raise HTTPException(401, "Email or password is incorrect.")
    if user.suspended:
        db.commit()
        raise HTTPException(403, "This account has been suspended.")
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id))
    org = db.get(Organization, m.organization_id) if m else None
    if org and org.suspended:
        db.commit()
        raise HTTPException(403, "This organization has been suspended.")
    if not user.email_verified_at:
        db.commit()
        raise HTTPException(403, "Confirm your email first. Check your inbox for the link.")

    user.failed_logins, user.locked_until = 0, None
    if email in ADMIN_EMAILS and not user.is_superadmin:
        user.is_superadmin = True
    if user.totp_enabled:
        if body.totp_code:
            if not _verify_totp_or_recovery(user, body.totp_code):
                db.commit()
                raise HTTPException(401, "Invalid two-factor authentication code.")
        else:
            challenge = issue_token(db, user, "2fa", hours=0.15)  # ~9 minutes
            db.commit()
            return {"requires_2fa": True, "challenge_token": challenge}

    _issue_session(db, user, request, response)
    _send_login_alert(user, request)
    return me_payload(db, user)


@router.post("/2fa/verify", dependencies=[Depends(throttle)])
def verify_2fa(body: TwoFactorVerifyIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    check_rate_limit(db, f"2fa:{ip}", limit=10, window_seconds=60)
    t = db.scalar(select(EmailToken).where(EmailToken.token_hash == sha(body.challenge_token), EmailToken.kind == "2fa"))
    if not t or t.used_at or t.expires_at < now():
        raise HTTPException(400, "Two-factor session expired. Sign in again.")
    user = db.get(User, t.user_id)
    if not user or user.suspended:
        raise HTTPException(403, "This account has been suspended.")
    if not _verify_totp_or_recovery(user, body.code):
        raise HTTPException(401, "Invalid verification code.")
    t.used_at = now()
    _issue_session(db, user, request, response)
    _send_login_alert(user, request)
    return me_payload(db, user)


@router.post("/2fa/setup")
def setup_2fa(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.totp_enabled:
        raise HTTPException(409, "Two-factor authentication is already enabled.")
    secret = pyotp.random_base32()
    user.totp_secret = secret
    db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="Iveraxis")
    qr_svg = segno.make(uri).svg_inline(scale=4)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": qr_svg}


@router.post("/2fa/enable")
def enable_2fa(body: TwoFactorCodeIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.totp_enabled:
        raise HTTPException(409, "Two-factor authentication is already enabled.")
    if not user.totp_secret:
        raise HTTPException(400, "Start two-factor setup first.")
    if not pyotp.TOTP(user.totp_secret).verify(body.code.strip().replace(" ", ""), valid_window=1):
        raise HTTPException(400, "That 6-digit code does not match. Check your authenticator app clock and try again.")
    codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]
    user.totp_recovery_hashes = [sha(c) for c in codes]
    user.totp_enabled = True
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id))
    audit(db, m.organization_id if m else None, user.id, "auth.2fa.enabled", user.email, ip=client_ip(request))
    db.commit()
    return {"message": "Two-factor authentication enabled.", "recovery_codes": codes}


@router.post("/2fa/disable")
def disable_2fa(body: TwoFactorDisableIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.totp_enabled:
        raise HTTPException(400, "Two-factor authentication is not enabled.")
    try:
        ph.verify(user.password_hash, body.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Current password is incorrect.")
    if not _verify_totp_or_recovery(user, body.code):
        raise HTTPException(401, "Invalid two-factor or recovery code.")
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_recovery_hashes = []
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id))
    audit(db, m.organization_id if m else None, user.id, "auth.2fa.disabled", user.email, ip=client_ip(request))
    db.commit()
    return {"message": "Two-factor authentication disabled."}


@router.post("/logout")
def logout(response: Response, iv_session: str | None = Cookie(default=None), db: Session = Depends(get_db)):
    db.execute(delete(UserSession).where(UserSession.token_hash == sha(iv_session or "")))
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"message": "Signed out."}


@router.post("/logout-all")
def logout_all(response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"message": "Signed out everywhere."}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return me_payload(db, user)


@router.patch("/me")
def update_profile(body: ProfilePatchIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.name = body.name.strip()
    db.commit()
    return me_payload(db, user)


@router.post("/change-password")
def change_password(body: ChangePasswordIn, request: Request, pair: tuple[User, UserSession] = Depends(current_session), db: Session = Depends(get_db)):
    user, sess = pair
    try:
        ph.verify(user.password_hash, body.current_password)
    except VerifyMismatchError:
        raise HTTPException(401, "Current password is incorrect.")
    user.password_hash = ph.hash(body.new_password)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.id != sess.id))
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id))
    audit(db, m.organization_id if m else None, user.id, "auth.password.changed", user.email, ip=client_ip(request))
    db.commit()
    return {"message": "Password updated. Other sessions have been signed out."}


@router.get("/sessions")
def list_sessions(pair: tuple[User, UserSession] = Depends(current_session), db: Session = Depends(get_db)):
    user, cur = pair
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at > now()).order_by(UserSession.created_at.desc())).all()
    return [{"id": s.id, "created_at": s.created_at.isoformat(), "expires_at": s.expires_at.isoformat(), "user_agent": s.user_agent, "ip": s.ip, "current": s.id == cur.id} for s in rows]


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(UserSession, session_id)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Session not found.")
    db.delete(s)
    db.commit()
    return {"message": "Session revoked."}


@router.get("/login-history")
def login_history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(LoginEvent).where(LoginEvent.user_id == user.id).order_by(LoginEvent.at.desc()).limit(20)).all()
    return [{"id": e.id, "ok": e.ok, "ip": e.ip, "at": e.at.isoformat()} for e in rows]


@router.post("/forgot-password", status_code=202, dependencies=[Depends(throttle)])
def forgot(body: EmailIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user and user.email_verified_at:
        raw = issue_token(db, user, "reset", 1)
        db.commit()
        link = f"{FRONTEND_URL}/reset-password?token={raw}"
        mail.send(user.email, "Reset your Iveraxis password", f'<p><a href="{link}">Choose a new password</a>. The link works for 1 hour. If you did not ask for this, ignore this email.</p>', link)
    return {"message": "If that email has an account, a reset link is on its way."}


@router.post("/reset-password", dependencies=[Depends(throttle)])
def reset(body: ResetIn, db: Session = Depends(get_db)):
    user = use_token(db, body.token, "reset")
    user.password_hash, user.failed_logins, user.locked_until = ph.hash(body.password), 0, None
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))  # old sessions must not survive a reset
    db.commit()
    return {"message": "Password changed. Sign in with the new one."}


@dataclass
class Ctx:
    user: User
    org_id: str
    role: str


def org_ctx(user: User = Depends(current_user), db: Session = Depends(get_db)) -> Ctx:
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id))
    if not m:
        raise HTTPException(403, "No organization.")
    org = db.get(Organization, m.organization_id)
    if org and org.suspended:
        raise HTTPException(403, "This organization is suspended.")
    return Ctx(user, m.organization_id, m.role)
