import asyncio
import json
import os
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .assets import get_asset
from .audit import audit
from .auth import Ctx, org_ctx
from .authz import authorize_scan
from .db import SessionLocal, get_db
from .models import Asset, Finding, Scan, ScanEvent, now
from .plans import refund_credits, reserve_credits
from .ratelimit import client_ip, throttle
from .reports import build_scan_pdf
from . import supabase_client

router = APIRouter(prefix="/api/scans", tags=["scans"])
RUN_ROLES = ("owner", "security_admin", "analyst")
MAX_CONCURRENT = int(os.getenv("MAX_CONCURRENT_SCANS", "1"))
TERMINAL = ("completed", "failed", "cancelled")


class ScanIn(BaseModel):
    asset_id: str = Field(max_length=32)
    category: Literal["quick", "standard"]  # advanced arrives in Phase 2


def get_scan(db: Session, ctx: Ctx, scan_id: str) -> Scan:
    s = db.get(Scan, scan_id)
    if not s or s.organization_id != ctx.org_id:
        raise HTTPException(404, "Scan not found.")
    return s


def out(db: Session, s: Scan) -> dict:
    counts = dict(db.execute(select(Finding.severity, func.count()).where(Finding.last_scan_id == s.id).group_by(Finding.severity)).all())
    asset = db.get(Asset, s.asset_id)
    return {
        "id": s.id,
        "asset_id": s.asset_id,
        "hostname": asset.hostname if asset else "",
        "category": s.category,
        "status": s.status,
        "progress": s.progress,
        "stage": s.stage,
        "error": s.error,
        "credit_cost": s.credit_cost,
        "created_at": s.created_at.isoformat(),
        "finished_at": s.finished_at.isoformat() if s.finished_at else None,
        "findings": counts,
    }


@router.post("", status_code=201, dependencies=[Depends(throttle)])
def create(body: ScanIn, request: Request, response: Response, idempotency_key: str = Header(min_length=8, max_length=64), ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    if ctx.role not in RUN_ROLES:
        raise HTTPException(403, "Your role cannot start scans.")
    prior = db.scalar(select(Scan).where(Scan.organization_id == ctx.org_id, Scan.idempotency_key == idempotency_key))
    if prior:  # a repeated click or retry returns the same scan and never charges or runs twice
        response.status_code = 200
        return out(db, prior)
    asset, ip = get_asset(db, ctx, body.asset_id), client_ip(request)
    auth, why = authorize_scan(db, asset, body.category)
    if not auth:
        audit(db, ctx.org_id, ctx.user.id, "scan.denied", asset.hostname, "denied", ip)
        db.commit()
        raise HTTPException(403, why)
    if db.scalar(select(func.count()).select_from(Scan).where(Scan.organization_id == ctx.org_id, Scan.status.in_(("queued", "running")))) >= MAX_CONCURRENT:
        raise HTTPException(429, "A scan is already queued or running. Wait for it to finish or cancel it.")
    s = Scan(organization_id=ctx.org_id, asset_id=asset.id, category=body.category, created_by=ctx.user.id, idempotency_key=idempotency_key)
    db.add(s)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return out(db, db.scalar(select(Scan).where(Scan.organization_id == ctx.org_id, Scan.idempotency_key == idempotency_key)))
    s.credit_cost = reserve_credits(db, ctx.org_id, s.id, body.category)
    db.add_all([
        ScanEvent(scan_id=s.id, type="scan.created", data={"target": asset.hostname, "category": s.category}),
        ScanEvent(scan_id=s.id, type="scan.authorized", data={"authorization": auth.id}),
    ])
    audit(db, ctx.org_id, ctx.user.id, "scan.created", asset.hostname, ip=ip)
    db.commit()
    return out(db, s)


@router.get("")
def list_scans(asset_id: str | None = None, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    q = select(Scan).where(Scan.organization_id == ctx.org_id).order_by(Scan.created_at.desc()).limit(30)
    return [out(db, s) for s in db.scalars(q.where(Scan.asset_id == asset_id) if asset_id else q)]


@router.get("/{scan_id}")
def one(scan_id: str, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    return out(db, get_scan(db, ctx, scan_id))


@router.get("/{scan_id}/findings")
def findings(scan_id: str, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    s = get_scan(db, ctx, scan_id)
    order = case({"critical": 0, "high": 1, "medium": 2, "low": 3}, value=Finding.severity, else_=4)
    rows = db.scalars(select(Finding).where(Finding.last_scan_id == s.id).order_by(order, Finding.title))
    return [
        {
            "id": f.id,
            "title": f.title,
            "severity": f.severity,
            "confidence": f.confidence,
            "category": f.category,
            "url": f.url,
            "source": f.source,
            "description": f.description,
            "remediation": f.remediation,
            "status": f.status,
            "first_seen": f.first_seen.isoformat(),
        }
        for f in rows
    ]


@router.get("/{scan_id}/report")
def download_report(scan_id: str, request: Request, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    s = get_scan(db, ctx, scan_id)
    asset = db.get(Asset, s.asset_id)
    pdf_bytes = build_scan_pdf(db, s)
    if supabase_client.is_configured():
        try:
            supabase_client.upload_report(f"{s.organization_id}/{s.id}.pdf", pdf_bytes)
        except Exception:
            pass
    audit(db, ctx.org_id, ctx.user.id, "report.downloaded", s.id, ip=client_ip(request))
    db.commit()
    host = (asset.hostname if asset else "site").replace("/", "_")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="iveraxis-report-{host}-{s.id[:8]}.pdf"'},
    )


@router.post("/{scan_id}/cancel")
def cancel(scan_id: str, request: Request, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    if ctx.role not in RUN_ROLES:
        raise HTTPException(403, "Your role cannot cancel scans.")
    s = get_scan(db, ctx, scan_id)
    if s.status in TERMINAL:
        return out(db, s)
    if s.status == "queued":
        s.status, s.finished_at = "cancelled", now()
        refund_credits(db, s, "Cancelled before starting")
        db.add(ScanEvent(scan_id=s.id, type="scan.cancelled", data={}))
    else:
        s.cancel_requested = True  # the worker stops before its next stage
    audit(db, ctx.org_id, ctx.user.id, "scan.cancel", s.id, ip=client_ip(request))
    db.commit()
    return out(db, s)


@router.get("/{scan_id}/events")
async def events(scan_id: str, request: Request, after: int = 0, last_event_id: str | None = Header(default=None), ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    get_scan(db, ctx, scan_id)
    cursor = int(last_event_id) if last_event_id and last_event_id.isdigit() else after  # reconnects resume where they left off

    async def stream():
        nonlocal cursor
        quiet = 0
        for _ in range(3600):  # about 30 minutes
            if await request.is_disconnected():
                return
            with SessionLocal() as d:
                rows = d.scalars(select(ScanEvent).where(ScanEvent.scan_id == scan_id, ScanEvent.id > cursor).order_by(ScanEvent.id).limit(100)).all()
                status = d.get(Scan, scan_id).status
            for e in rows:
                cursor = e.id
                yield f"id: {e.id}\nevent: {e.type}\ndata: {json.dumps({**e.data, 'at': e.at.isoformat()})}\n\n"
            if not rows and status in TERMINAL:
                return
            quiet = 0 if rows else quiet + 1
            if quiet and quiet % 30 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
