from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditLogResponse(BaseModel):
    """Audit log entry with actor, action, entity, and JSON diff."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    actor_email: str
    action: str
    entity_type: str
    entity_id: int | None
    diff_json: str
    created_at: datetime
