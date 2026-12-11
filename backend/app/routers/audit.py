import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.audit import AuditLog
from app.models.user import User
from app.schemas.audit import AuditLogResponse

router = APIRouter(prefix="/audit", tags=["Audit"])


def record_audit(
    db: Session,
    *,
    business_id: int,
    user: User,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an immutable audit log entry with before/after diff. Caller owns db.commit()."""
    diff_payload = {"before": before, "after": after}
    entry = AuditLog(
        business_id=business_id,
        user_id=user.id,
        actor_email=user.email,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        diff_json=json.dumps(diff_payload, default=str),
    )
    db.add(entry)
    return entry


@router.get("/", response_model=list[AuditLogResponse])
def list_audit_logs(
    days: int = Query(default=30, ge=1, le=365),
    action: str = Query(default=""),
    entity_type: str = Query(default=""),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("audit:read")),
) -> list[AuditLog]:
    """Return audit feed for the active business over the last N days (owner only)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    query = db.query(AuditLog).filter(
        AuditLog.business_id == tenant.business.id,
        AuditLog.created_at >= cutoff,
    )
    if action.strip():
        query = query.filter(AuditLog.action == action.strip())
    if entity_type.strip():
        query = query.filter(AuditLog.entity_type == entity_type.strip())

    return query.order_by(AuditLog.id.desc()).limit(200).all()
