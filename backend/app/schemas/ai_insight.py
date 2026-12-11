from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AssistantConversationResponse(BaseModel):
    """Persisted conversation thread summary."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    title: str
    created_at: datetime


class AiInsightCreate(BaseModel):
    """Payload for asking the grounded Grocery AI Assistant."""

    prompt: str = Field(min_length=1, max_length=1000)
    insight_type: str = Field(default="assistant_chat", min_length=1, max_length=60)
    conversation_id: int | None = Field(default=None, gt=0)
    simulate_provider_down: bool = False


class AiInsightResponse(BaseModel):
    """Persisted grounded AI assistant response with citations & post-check."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    conversation_id: int | None
    insight_type: str
    prompt: str
    response: str
    refused: bool
    tools_used: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    based_on: str
    numbers_verified: bool
    cached: bool
    created_at: datetime


class ReorderRecommendation(BaseModel):
    """AI reorder recommendation for a low-stock grocery item."""

    product_id: int
    name: str
    category: str
    current_stock: int
    threshold: int
    units_sold: int
    recommended_reorder_qty: int
    estimated_restock_cost: float | None = None


class AiSummaryResponse(BaseModel):
    """Live AI store intelligence snapshot (financial fields redacted for staff)."""

    total_products: int
    low_stock_count: int
    total_revenue: float | None = None
    total_purchases: float | None = None
    total_expenses: float | None = None
    net_profit: float | None = None
    top_selling_product: str | None = None
    quota_used: int = 0
    quota_limit: int = 50
    reorder_recommendations: list[ReorderRecommendation]
