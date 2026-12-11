from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class AnomalyAlertResponse(BaseModel):
    """Persisted anomaly alert returned by API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    dedupe_key: str
    anomaly_type: str
    metric_date: date
    severity: str
    observed_value: float
    baseline_median: float
    robust_z_score: float
    explanation: str
    status: str
    acknowledged_by: int | None
    acknowledged_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AnomalyDetectResponse(BaseModel):
    """Result of running anomaly detection across recent store data."""

    warm_up_expenses: bool
    warm_up_revenue: bool
    detected_new: int
    updated_existing: int
    alerts: list[AnomalyAlertResponse]
