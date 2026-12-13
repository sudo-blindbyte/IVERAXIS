"""Subscription plans, seat/asset limits, and scan credit ledger helpers."""
import os
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import CreditAccount, CreditTransaction, Organization, now


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    max_assets: int
    max_members: int
    monthly_credits: int
    price_inr: int
    price_usd: int


PLANS: dict[str, Plan] = {
    "free": Plan("free", "Free", 1, 1, 10, 0, 0),
    "starter": Plan("starter", "Starter", 2, 1, 15, 499, 9),
    "growth": Plan("growth", "Growth", 5, 3, 80, 1499, 25),
    "business": Plan("business", "Business", 15, 10, 300, 3999, 59),
}

SCAN_COSTS: dict[str, int] = {"quick": 1, "standard": 5, "advanced": 15}


def plan_for(org: Organization) -> Plan:
    p = PLANS.get(org.plan_code, PLANS["free"])
    if p.code == "free":
        env_max = int(os.getenv("MAX_ASSETS", "1"))
        if env_max != p.max_assets:
            return Plan(p.code, p.name, env_max, p.max_members, p.monthly_credits, p.price_inr, p.price_usd)
    return p


def ensure_credit_account(db: Session, org_id: str) -> CreditAccount:
    acc = db.get(CreditAccount, org_id)
    if not acc:
        acc = CreditAccount(organization_id=org_id, balance=10, reserved=0)
        db.add(acc)
        db.flush()
    return acc


def available_credits(acc: CreditAccount) -> int:
    return max(0, acc.balance - acc.reserved)


def reserve_credits(db: Session, org_id: str, scan_id: str, category: str) -> int:
    cost = SCAN_COSTS[category]
    acc = ensure_credit_account(db, org_id)
    if available_credits(acc) < cost:
        raise HTTPException(402, f"Not enough scan credits ({cost} needed, {available_credits(acc)} available). Upgrade or buy credits.")
    acc.reserved += cost
    acc.updated_at = now()
    db.add(CreditTransaction(
        organization_id=org_id,
        scan_id=scan_id,
        delta=-cost,
        kind="reserve",
        description=f"Reserved {cost} credit{'s' if cost != 1 else ''} for {category} scan",
    ))
    return cost


def settle_credits(db: Session, scan) -> None:
    if scan.credits_settled or scan.credit_cost <= 0:
        return
    acc = ensure_credit_account(db, scan.organization_id)
    cost = scan.credit_cost
    acc.balance = max(0, acc.balance - cost)
    acc.reserved = max(0, acc.reserved - cost)
    acc.updated_at = now()
    scan.credits_settled = True
    db.add(CreditTransaction(
        organization_id=scan.organization_id,
        scan_id=scan.id,
        delta=0,
        kind="settle",
        description=f"Settled {cost} credit{'s' if cost != 1 else ''} for completed scan",
    ))


def refund_credits(db: Session, scan, reason: str = "Scan did not complete") -> None:
    if scan.credits_settled or scan.credit_cost <= 0:
        return
    acc = ensure_credit_account(db, scan.organization_id)
    cost = scan.credit_cost
    acc.reserved = max(0, acc.reserved - cost)
    acc.updated_at = now()
    scan.credits_settled = True
    db.add(CreditTransaction(
        organization_id=scan.organization_id,
        scan_id=scan.id,
        delta=cost,
        kind="refund",
        description=f"Refunded {cost} credit{'s' if cost != 1 else ''}: {reason[:120]}",
    ))
