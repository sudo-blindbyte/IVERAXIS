"""Billing, plans, credit ledger, Razorpay (India) and Stripe (international) checkout & webhooks."""
import hashlib
import hmac
import json
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .audit import audit
from .auth import Ctx, org_ctx
from .config import FRONTEND_URL, RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET, STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET
from .db import get_db
from .models import CreditTransaction, Organization, PaymentEvent, now
from .plans import PLANS, available_credits, ensure_credit_account, plan_for
from .ratelimit import client_ip

router = APIRouter(prefix="/api/billing", tags=["billing"])


class CheckoutIn(BaseModel):
    plan_code: Literal["starter", "growth", "business"]
    provider: Literal["razorpay", "stripe"] = "razorpay"


def _apply_purchase(db: Session, provider: str, event_id: str, org_id: str, plan_code: str, amount_minor: int, currency: str, summary: dict) -> bool:
    org = db.get(Organization, org_id)
    plan = PLANS.get(plan_code)
    if not org or not plan:
        return False
    pe = PaymentEvent(
        provider=provider,
        event_id=event_id,
        organization_id=org.id,
        plan_code=plan.code,
        credits=plan.monthly_credits,
        amount_minor=amount_minor,
        currency=currency,
        status="paid",
        raw_summary=summary,
    )
    db.add(pe)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return False  # idempotent replay protection

    org.plan_code = plan.code
    acc = ensure_credit_account(db, org.id)
    acc.balance += plan.monthly_credits
    acc.updated_at = now()
    db.add(CreditTransaction(
        organization_id=org.id,
        delta=plan.monthly_credits,
        kind="purchase",
        description=f"{plan.name} plan activation (+{plan.monthly_credits} credits)",
        provider=provider,
        provider_ref=event_id,
    ))
    audit(db, org.id, None, "billing.activated", f"{provider}:{plan.code}:{plan.monthly_credits}")
    db.commit()
    return True


def _verify_stripe_sig(payload: bytes, sig_header: str, secret: str) -> bool:
    parts = dict(item.split("=", 1) for item in sig_header.split(",") if "=" in item)
    ts, v1 = parts.get("t"), parts.get("v1")
    if not ts or not v1:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, v1)


@router.get("")
def billing_overview(ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    org = db.get(Organization, ctx.org_id)
    plan = plan_for(org)
    acc = ensure_credit_account(db, org.id)
    db.commit()
    txs = db.scalars(
        select(CreditTransaction)
        .where(CreditTransaction.organization_id == org.id)
        .order_by(CreditTransaction.created_at.desc())
        .limit(30)
    ).all()
    return {
        "plan": {
            "code": plan.code,
            "name": plan.name,
            "max_assets": plan.max_assets,
            "max_members": plan.max_members,
            "monthly_credits": plan.monthly_credits,
            "price_inr": plan.price_inr,
            "price_usd": plan.price_usd,
        },
        "credits": {"balance": acc.balance, "reserved": acc.reserved, "available": available_credits(acc)},
        "providers": {
            "razorpay": bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET),
            "stripe": bool(STRIPE_SECRET_KEY),
        },
        "plans": [
            {
                "code": p.code,
                "name": p.name,
                "max_assets": p.max_assets,
                "max_members": p.max_members,
                "monthly_credits": p.monthly_credits,
                "price_inr": p.price_inr,
                "price_usd": p.price_usd,
            }
            for p in PLANS.values()
        ],
        "transactions": [
            {"id": t.id, "delta": t.delta, "kind": t.kind, "description": t.description, "provider": t.provider, "created_at": t.created_at.isoformat()}
            for t in txs
        ],
    }


@router.post("/checkout")
def create_checkout(body: CheckoutIn, request: Request, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    if ctx.role != "owner":
        raise HTTPException(403, "Only the organization owner can change billing plans.")
    plan = PLANS[body.plan_code]
    if body.provider == "razorpay":
        if not (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET):
            raise HTTPException(503, "Razorpay is not configured on this server yet.")
        r = httpx.post(
            "https://api.razorpay.com/v1/orders",
            auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET),
            json={
                "amount": plan.price_inr * 100,
                "currency": "INR",
                "receipt": f"iv_{ctx.org_id[:12]}_{plan.code}",
                "notes": {"organization_id": ctx.org_id, "plan_code": plan.code, "user_id": ctx.user.id},
            },
            timeout=10,
        )
        if r.status_code >= 400:
            raise HTTPException(502, "Could not create Razorpay order.")
        order = r.json()
        audit(db, ctx.org_id, ctx.user.id, "billing.checkout", f"razorpay:{plan.code}", ip=client_ip(request))
        db.commit()
        return {"provider": "razorpay", "key_id": RAZORPAY_KEY_ID, "order_id": order["id"], "amount": order["amount"], "currency": "INR", "plan": plan.code}

    if not STRIPE_SECRET_KEY:
        raise HTTPException(503, "Stripe is not configured on this server yet.")
    r = httpx.post(
        "https://api.stripe.com/v1/checkout/sessions",
        headers={"Authorization": f"Bearer {STRIPE_SECRET_KEY}"},
        data={
            "mode": "payment",
            "success_url": f"{FRONTEND_URL}/dashboard/billing?paid=1",
            "cancel_url": f"{FRONTEND_URL}/dashboard/billing?cancelled=1",
            "line_items[0][price_data][currency]": "usd",
            "line_items[0][price_data][product_data][name]": f"Iveraxis {plan.name} ({plan.monthly_credits} credits)",
            "line_items[0][price_data][unit_amount]": str(plan.price_usd * 100),
            "line_items[0][quantity]": "1",
            "metadata[organization_id]": ctx.org_id,
            "metadata[plan_code]": plan.code,
        },
        timeout=10,
    )
    if r.status_code >= 400:
        raise HTTPException(502, "Could not create Stripe checkout session.")
    sess = r.json()
    audit(db, ctx.org_id, ctx.user.id, "billing.checkout", f"stripe:{plan.code}", ip=client_ip(request))
    db.commit()
    return {"provider": "stripe", "checkout_url": sess.get("url"), "session_id": sess.get("id")}


@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request, x_razorpay_signature: str = Header(default=""), db: Session = Depends(get_db)):
    if not RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(503, "Webhook secret not configured.")
    body = await request.body()
    expected = hmac.new(RAZORPAY_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, x_razorpay_signature):
        raise HTTPException(400, "Invalid signature.")
    payload = json.loads(body)
    event = payload.get("event", "")
    if event in ("payment.captured", "order.paid"):
        ent = payload.get("payload", {}).get("payment", {}).get("entity") or payload.get("payload", {}).get("order", {}).get("entity") or {}
        notes = ent.get("notes") or {}
        org_id = notes.get("organization_id", "")
        plan_code = notes.get("plan_code", "")
        event_id = ent.get("id") or payload.get("account_id", "") + ":" + str(payload.get("created_at", ""))
        _apply_purchase(db, "razorpay", event_id, org_id, plan_code, int(ent.get("amount", 0)), ent.get("currency", "INR"), {"event": event})
    return {"ok": True}


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request, stripe_signature: str = Header(default=""), db: Session = Depends(get_db)):
    if not STRIPE_WEBHOOK_SECRET:
        raise HTTPException(503, "Webhook secret not configured.")
    body = await request.body()
    if not _verify_stripe_sig(body, stripe_signature, STRIPE_WEBHOOK_SECRET):
        raise HTTPException(400, "Invalid signature.")
    payload = json.loads(body)
    if payload.get("type") == "checkout.session.completed":
        obj = payload.get("data", {}).get("object", {})
        meta = obj.get("metadata") or {}
        org_id = meta.get("organization_id", "")
        plan_code = meta.get("plan_code", "")
        event_id = payload.get("id") or obj.get("id", "")
        _apply_purchase(db, "stripe", event_id, org_id, plan_code, int(obj.get("amount_total", 0)), (obj.get("currency") or "usd").upper(), {"type": payload.get("type")})
    return {"ok": True}
