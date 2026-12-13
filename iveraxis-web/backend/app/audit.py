from sqlalchemy.orm import Session

from .models import AuditLog


def audit(db: Session, org_id: str | None, user_id: str | None, action: str, target: str = "", result: str = "ok", ip: str = "") -> None:
    """Append-only. The caller commits, so the entry is saved with the change it describes."""
    db.add(AuditLog(organization_id=org_id, user_id=user_id, action=action, target=target[:120], result=result, ip=ip))
