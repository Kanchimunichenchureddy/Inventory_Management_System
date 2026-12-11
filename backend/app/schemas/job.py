from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class JobEnqueueRequest(BaseModel):
    """Payload for enqueuing a background job."""

    job_type: str = Field(min_length=1, max_length=80)
    max_attempts: int = Field(default=3, ge=1, le=10)
    simulate_failures: int = Field(default=0, ge=0, le=10)
    run_immediately: bool = True


class JobRunResponse(BaseModel):
    """Job execution state returned by API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    job_type: str
    payload_json: str
    status: str
    attempts: int
    max_attempts: int
    next_retry_at: datetime | None
    last_error: str | None
    result_json: str | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


class NotificationResponse(BaseModel):
    """Notification entry for a store user."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int | None
    title: str
    message: str
    channel: str
    is_read: bool
    created_at: datetime
