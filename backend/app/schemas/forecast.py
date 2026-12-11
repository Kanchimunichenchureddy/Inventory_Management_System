from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ForecastRunRequest(BaseModel):
    """Payload to trigger a demand forecast run."""

    horizon_days: int = Field(default=7, ge=1, le=14)


class ForecastPointResponse(BaseModel):
    """Forecast point for one product on one future date."""

    model_config = ConfigDict(from_attributes=True)

    product_id: int
    product_name: str
    sku: str
    forecast_date: date
    predicted_qty: float
    lower_bound: float
    upper_bound: float
    baseline_qty: float


class ForecastExclusionResponse(BaseModel):
    """Product that failed the minimum data sufficiency gate."""

    model_config = ConfigDict(from_attributes=True)

    product_id: int
    product_name: str
    sku: str
    history_days: int
    non_zero_days: int
    reason: str


class ForecastRunResponse(BaseModel):
    """Full forecast run payload with points, exclusions, accuracy, and stale flag."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    horizon_days: int
    model_name: str
    baseline_name: str
    wape: float | None
    baseline_wape: float | None
    eligible_products: int
    insufficient_data_count: int
    is_stale: bool
    status: str
    created_at: datetime
    points: list[ForecastPointResponse]
    exclusions: list[ForecastExclusionResponse]


class ForecastAccuracyResponse(BaseModel):
    """Honest comparison between the forecasting model and baseline WAPE."""

    latest_run_id: int | None
    model_name: str
    model_wape: float | None
    baseline_name: str
    baseline_wape: float | None
    beats_baseline: bool | None
    created_at: datetime | None
