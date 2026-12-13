"""In-app notifications and scan completion email alerts."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import mail
from .auth import Ctx, org_ctx
from .config import FRONTEND_URL
from .db import get_db
from .models import Notification, User, now

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def notify_scan_finished(db: Session, scan, host: str, findings_counts: dict[str, int]) -> None:
    crit = findings_counts.get("critical", 0)
    high = findings_counts.get("high", 0)
    total = sum(findings_counts.values())
    if scan.status == "completed":
        if crit > 0:
            title = f"Critical issues found on {host}"
            kind = "scan.critical"
        elif high > 0:
            title = f"High-severity issues found on {host}"
            kind = "scan.high"
        else:
            title = f"Scan completed for {host}"
            kind = "scan.completed"
        body = f"{scan.category.title()} scan finished with {total} finding{'s' if total != 1 else ''} ({crit} critical, {high} high)."
    else:
        title = f"Scan {scan.status} for {host}"
        kind = f"scan.{scan.status}"
        body = scan.error or f"The {scan.category} scan ended with status: {scan.status}."

    db.add(Notification(
        organization_id=scan.organization_id,
        user_id=scan.created_by,
        kind=kind,
        title=title[:200],
        body=body,
        link=f"/dashboard/scans?scan={scan.id}",
    ))
    db.commit()

    # Email alert when scan completes with critical/high issues or fails unexpectedly
    user = db.get(User, scan.created_by)
    if user and (crit > 0 or high > 0 or scan.status in ("completed", "failed")):
        link = f"{FRONTEND_URL}/dashboard/scans?scan={scan.id}"
        try:
            mail.send(
                user.email,
                f"[Iveraxis] {title}",
                f"<p>Hi {user.name},</p><p>{body}</p><p><a href=\"{link}\">View scan details and findings</a></p>",
                link,
            )
        except Exception:
            pass  # never crash the worker if outbound email fails


@router.get("")
def list_notifications(ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Notification)
        .where(Notification.organization_id == ctx.org_id)
        .order_by(Notification.created_at.desc())
        .limit(30)
    ).all()
    unread = sum(1 for n in rows if n.read_at is None)
    return {
        "unread_count": unread,
        "items": [
            {
                "id": n.id,
                "kind": n.kind,
                "title": n.title,
                "body": n.body,
                "link": n.link,
                "read": n.read_at is not None,
                "created_at": n.created_at.isoformat(),
            }
            for n in rows
        ],
    }


@router.post("/{notification_id}/read")
def mark_read(notification_id: str, ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if not n or n.organization_id != ctx.org_id:
        raise HTTPException(404, "Notification not found.")
    n.read_at = n.read_at or now()
    db.commit()
    return {"ok": True}


@router.post("/read-all")
def mark_all_read(ctx: Ctx = Depends(org_ctx), db: Session = Depends(get_db)):
    db.execute(
        update(Notification)
        .where(Notification.organization_id == ctx.org_id, Notification.read_at.is_(None))
        .values(read_at=now())
    )
    db.commit()
    return {"ok": True}
