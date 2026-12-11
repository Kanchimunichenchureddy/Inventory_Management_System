from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SupportAccessCreate(BaseModel):
    """Payload for granting time-bounded, audited support access to a tenant."""

    business_id: int = Field(gt=0)
    reason: str = Field(min_length=5, max_length=255)
    duration_minutes: int = Field(default=30, ge=5, le=120)


class SupportAccessResponse(BaseModel):
    """Support access grant record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    admin_user_id: int
    business_id: int
    business_name: str
    reason: str
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime


class AdminBusinessRow(BaseModel):
    """Tenant summary row in Platform Admin console."""

    id: int
    name: str
    slug: str
    currency: str
    owner_id: int
    members_count: int
    products_count: int
    sales_count: int
    created_at: datetime


class AdminForecastSummary(BaseModel):
    """Recent forecast model run summary."""

    id: int
    business_id: int
    model_name: str
    wape: float | None
    baseline_wape: float | None
    eligible_products: int
    created_at: datetime


class AdminOverviewResponse(BaseModel):
    """Platform-wide overview of tenants, jobs, models, telemetry & support grants."""

    total_businesses: int
    total_users: int
    total_sales: int
    active_jobs_queue_depth: int
    dead_letter_jobs: int
    error_rate_pct: float
    avg_latency_ms: float
    businesses: list[AdminBusinessRow]
    recent_models: list[AdminForecastSummary]
    support_grants: list[SupportAccessResponse]
