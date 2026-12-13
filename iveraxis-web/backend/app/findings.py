"""Findings management (Part 8): list, filter, triage status, analyst notes, and status history."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .audit import audit
from .auth import Ctx, org_ctx
from .db import get_db
from .models import Asset, Finding, FindingHistory, FindingNote
from .ratelimit import client_ip

router = APIRouter(prefix="/api/findings", tags=["findings"])
TRIAGE_ROLES = ("owner", "security_admin", "analyst")


class FindingPatchIn(BaseModel):
    status: Literal["open", "fixed", "accepted", "false_positive"]
    note: str = Field(default="", max_length=400)


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


def _get_finding(db: Session, ctx: Ctx, finding_id: str) -> Finding:
    f = db.get(Finding, finding_id)
    if not f or f.organization_id != ctx.org_id:
        raise HTTPException(404, "Finding not found.")
    return f


def _finding_summary(f: Finding, hostname: str = "", notes_count: int = 0) -> dict:
    return {
        "id": f.id,
        "asset_id": f.asset_id,
        "hostname": hostname,
        "first_scan_id": f.first_scan_id,
        "last_scan_id": f.last_scan_id,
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
        "last_seen": f.last_seen.isoformat(),
        "notes_count": notes_count,
    }


def _finding_detail(db: Session, f: Finding) -> dict:
    asset = db.get(Asset, f.asset_id)
    notes = db.scalars(select(FindingNote).where(FindingNote.finding_id == f.id).order_by(FindingNote.created_at.asc())).all()
    history = db.scalars(select(FindingHistory).where(FindingHistory.finding_id == f.id).order_by(FindingHistory.at.desc())).all()
    data = _finding_summary(f, asset.hostname if asset else "", len(notes))
    data["notes"] = [{"id": n.id, "author": n.author_name, "body": n.body, "created_at": n.created_at.isoformat()} for n in notes]
    data["history"] = [{"id": h.id, "actor": h.actor_name, "from_status": h.from_status, "to_status": h.to_status, "note": h.note, "at": h.at.isoformat()} for h in history]
    return data


@router.get("")
def list_findings(
    asset_id: str | None = None,
    scan_id: str | None = None,
    status: str | None = None,
    severity: str | None = None,
    ctx: Ctx = Depends(org_ctx),
    db: Session = Depends(get_db),
):
    order = case({"critical": 0, "high": 1, "medium": 2, "low": 3}, value=Finding.severity, else_=4)
    q = select(Finding).where(Finding.organization_id == ctx.org_id)
    if asset_id:
        q = q.where(Finding.asset_id == asset_id)
    if scan_id:
        q = q.where(Finding.last_scan_id == scan_id)
    if status:
        q = q.where(Finding.status == status)
    if severity:
        q = q.where(Finding.severity == severity)
    rows = db.scalars(q.order_by(order, Finding.last_seen.desc(), Finding.title)).all()
    assets = {a.id: a.hostname for a in db.scalars(select(Asset).where(Asset.organization_id == ctx.org_id)).all()}
    note_counts = dict(
        db.execute(
            select(FindingNote.finding_id, func.count()).where(FindingNote.organization_id == ctx.org_id).group_by(FindingNote.finding_id)
        ).all()
    )
    return [_finding_summary(f, assets.get(f.asset_id, ""), note_counts.get(f.id, 0)) for f in rows]


@router.get("/{finding_id}")
def one_finding(finding_id: str, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    return _finding_detail(db, _get_finding(db, ctx, finding_id))


@router.patch("/{finding_id}")
def update_status(finding_id: str, body: FindingPatchIn, request: Request, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    if ctx.role not in TRIAGE_ROLES:
        raise HTTPException(403, "Your role cannot update findings.")
    f = _get_finding(db, ctx, finding_id)
    prev = f.status
    note_text = body.note.strip()
    if prev != body.status or note_text:
        f.status = body.status
        db.add(FindingHistory(
            finding_id=f.id,
            organization_id=ctx.org_id,
            user_id=ctx.user.id,
            actor_name=ctx.user.name,
            from_status=prev,
            to_status=body.status,
            note=note_text,
        ))
        if note_text:
            db.add(FindingNote(
                finding_id=f.id,
                organization_id=ctx.org_id,
                user_id=ctx.user.id,
                author_name=ctx.user.name,
                body=note_text,
            ))
        audit(db, ctx.org_id, ctx.user.id, "finding.status", f"{f.id}:{prev}->{body.status}", ip=client_ip(request))
        db.commit()
    return _finding_detail(db, f)


@router.post("/{finding_id}/notes", status_code=201)
def add_note(finding_id: str, body: NoteIn, request: Request, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    if ctx.role not in TRIAGE_ROLES:
        raise HTTPException(403, "Your role cannot add finding notes.")
    f = _get_finding(db, ctx, finding_id)
    db.add(FindingNote(
        finding_id=f.id,
        organization_id=ctx.org_id,
        user_id=ctx.user.id,
        author_name=ctx.user.name,
        body=body.body.strip(),
    ))
    audit(db, ctx.org_id, ctx.user.id, "finding.note", f.id, ip=client_ip(request))
    db.commit()
    return _finding_detail(db, f)
