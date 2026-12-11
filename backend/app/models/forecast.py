from datetime import date, datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.product import Product


class ForecastRun(Base):
    """Persisted demand forecasting run with honest WAPE & baseline comparison."""

    __tablename__ = "forecast_runs"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    model_name: Mapped[str] = mapped_column(String(60), nullable=False, default="seasonal_trend_v1")
    baseline_name: Mapped[str] = mapped_column(String(60), nullable=False, default="naive_7d_avg")
    wape: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_wape: Mapped[float | None] = mapped_column(Float, nullable=True)
    eligible_products: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    insufficient_data_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    points: Mapped[list["ForecastPoint"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    exclusions: Mapped[list["ForecastExclusion"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ForecastPoint(Base):
    """Single day demand forecast with 80% prediction interval for a product."""

    __tablename__ = "forecast_points"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("forecast_runs.id", ondelete="CASCADE"), index=True
    )
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    forecast_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    predicted_qty: Mapped[float] = mapped_column(Float, nullable=False)
    lower_bound: Mapped[float] = mapped_column(Float, nullable=False)
    upper_bound: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_qty: Mapped[float] = mapped_column(Float, nullable=False)

    run: Mapped["ForecastRun"] = relationship(back_populates="points")
    product: Mapped["Product"] = relationship()


class ForecastExclusion(Base):
    """Product excluded from forecasting because it failed data sufficiency gates."""

    __tablename__ = "forecast_exclusions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("forecast_runs.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    product_name: Mapped[str] = mapped_column(String(150), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    history_days: Mapped[int] = mapped_column(Integer, nullable=False)
    non_zero_days: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)

    run: Mapped["ForecastRun"] = relationship(back_populates="exclusions")
