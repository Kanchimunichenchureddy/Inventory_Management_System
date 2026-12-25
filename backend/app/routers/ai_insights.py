import json
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.gemini import generate_grounded_answer
from app.core.permissions import has_permission
from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.ai_insight import AiInsight, AssistantConversation
from app.models.anomaly import AnomalyAlert
from app.models.expense import Expense
from app.models.forecast import ForecastRun
from app.models.product import Product
from app.models.purchase import Purchase
from app.models.sale import Sale
from app.schemas.ai_insight import (
    AiInsightCreate,
    AiInsightResponse,
    AiSummaryResponse,
    AssistantConversationResponse,
    ReorderRecommendation,
)

router = APIRouter(prefix="/ai_insights", tags=["AI Insights"])

DAILY_QUOTA_DEFAULT = int(os.getenv("ASSISTANT_DAILY_QUOTA", "50"))
CACHE_TTL_SECONDS = 60
_assistant_cache: dict[str, tuple[float, dict]] = {}

TOOL_CATALOGUE = {
    "tool_stock_status": "ai:read_stock",
    "tool_sales_volume": "ai:read_stock",
    "tool_latest_forecast": "forecasts:read",
    "tool_financial_pnl": "ai:read_finance",
    "tool_anomalies": "anomalies:read",
}


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _today_quota_used(db: Session, business_id: int) -> int:
    today = datetime.now(timezone.utc).date()
    rows = (
        db.query(AiInsight)
        .filter(
            AiInsight.business_id == business_id,
            AiInsight.cached.is_(False),
            AiInsight.refused.is_(False),
        )
        .all()
    )
    return sum(1 for r in rows if _as_utc(r.created_at).date() == today)


def _to_insight_response(row: AiInsight) -> AiInsightResponse:
    return AiInsightResponse(
        id=row.id,
        business_id=row.business_id,
        user_id=row.user_id,
        conversation_id=row.conversation_id,
        insight_type=row.insight_type,
        prompt=row.prompt,
        response=row.response,
        refused=row.refused,
        tools_used=json.loads(row.tools_used_json or "[]"),
        citations=json.loads(row.citations_json or "[]"),
        based_on=row.based_on,
        numbers_verified=row.numbers_verified,
        cached=row.cached,
        created_at=row.created_at,
    )


def _compute_store_summary(db: Session, tenant: TenantContext) -> AiSummaryResponse:
    """Compute live store KPIs and reorder recommendations scoped to the active business."""
    business_id = tenant.business.id
    can_view_finance = has_permission(tenant.role, "ai:read_finance")

    products = (
        db.query(Product)
        .filter(
            Product.business_id == business_id,
            Product.is_archived.is_(False),
            Product.is_pending_receipt.is_(False),
        )
        .all()
    )
    sales = (
        db.query(Sale)
        .options(joinedload(Sale.items))
        .filter(Sale.business_id == business_id, Sale.status == "completed")
        .all()
    )

    units_sold_by_product: dict[int, int] = defaultdict(int)
    for sale in sales:
        for item in sale.items:
            units_sold_by_product[item.product_id] += item.quantity

    total_revenue: float | None = None
    total_purchases: float | None = None
    total_expenses: float | None = None
    net_profit: float | None = None

    if can_view_finance:
        purchases = (
            db.query(Purchase)
            .filter(Purchase.business_id == business_id, Purchase.status == "received")
            .all()
        )
        expenses = db.query(Expense).filter(Expense.business_id == business_id).all()
        total_revenue = round(sum(float(s.total_amount) for s in sales), 2)
        total_purchases = round(sum(float(p.total_cost) for p in purchases), 2)
        total_expenses = round(sum(float(e.amount) for e in expenses), 2)
        net_profit = round(total_revenue - total_purchases - total_expenses, 2)

    top_selling_product: str | None = None
    if units_sold_by_product:
        top_product_id = max(units_sold_by_product, key=lambda pid: units_sold_by_product[pid])
        matched = next((p for p in products if p.id == top_product_id), None)
        if matched:
            top_selling_product = f"{matched.name} ({units_sold_by_product[top_product_id]} {matched.unit})"

    reorder_recommendations: list[ReorderRecommendation] = []
    for product in products:
        if product.stock_quantity <= product.low_stock_threshold:
            sold = units_sold_by_product.get(product.id, 0)
            target_stock = max(product.low_stock_threshold * 2, sold + product.low_stock_threshold, 10)
            recommended_qty = max(target_stock - product.stock_quantity, 1)
            est_cost = round(recommended_qty * product.cost_price, 2) if can_view_finance else None
            reorder_recommendations.append(
                ReorderRecommendation(
                    product_id=product.id,
                    name=product.name,
                    category=product.category,
                    current_stock=product.stock_quantity,
                    threshold=product.low_stock_threshold,
                    units_sold=sold,
                    recommended_reorder_qty=recommended_qty,
                    estimated_restock_cost=est_cost,
                )
            )

    return AiSummaryResponse(
        total_products=len(products),
        low_stock_count=len(reorder_recommendations),
        total_revenue=total_revenue,
        total_purchases=total_purchases,
        total_expenses=total_expenses,
        net_profit=net_profit,
        top_selling_product=top_selling_product,
        quota_used=_today_quota_used(db, business_id),
        quota_limit=DAILY_QUOTA_DEFAULT,
        reorder_recommendations=reorder_recommendations,
    )


def _verify_numbers_grounded(answer: str, allowed_numbers: set[float]) -> bool:
    """Post-check: confirm every numeric value in the answer comes from executed tool output."""
    tokens = re.findall(r"(?<![A-Za-z0-9#-])(-?\d+(?:\.\d+)?)", answer)
    for tok in tokens:
        val = round(float(tok), 2)
        if not any(abs(val - allowed) <= 0.01 for allowed in allowed_numbers):
            return False
    return True


def _run_grounded_assistant(
    prompt: str,
    db: Session,
    tenant: TenantContext,
) -> dict:
    """Execute role-filtered tools and compose a grounded, cited, post-checked response."""
    q = prompt.lower()
    business_id = tenant.business.id
    currency = tenant.business.currency

    # Financial / anomaly probes by staff are strictly refused
    asks_finance = any(
        w in q for w in ["profit", "revenue", "expense", "margin", "money", "finance", "cogs", "cost"]
    )
    asks_anomaly = any(w in q for w in ["anomaly", "anomalies", "spike", "drop"])

    if asks_finance and not has_permission(tenant.role, TOOL_CATALOGUE["tool_financial_pnl"]):
        return {
            "response": (
                "Refused: financial and profit metrics (revenue, COGS, expenses, margins) "
                "require owner or manager permissions."
            ),
            "refused": True,
            "tools_used": [],
            "citations": ["role_policy: staff cannot access financial tools"],
            "based_on": f"Permission check for role '{tenant.role}' in {tenant.business.name}",
            "numbers_verified": True,
        }

    if asks_anomaly and not has_permission(tenant.role, TOOL_CATALOGUE["tool_anomalies"]):
        return {
            "response": "Refused: financial anomaly alerts require owner or manager permissions.",
            "refused": True,
            "tools_used": [],
            "citations": ["role_policy: staff cannot access anomaly tools"],
            "based_on": f"Permission check for role '{tenant.role}' in {tenant.business.name}",
            "numbers_verified": True,
        }

    summary = _compute_store_summary(db, tenant)
    tools_used: list[str] = ["tool_stock_status", "tool_sales_volume"]
    citations: list[str] = [
        f"products ({summary.total_products} active)",
        f"low_stock ({summary.low_stock_count} alert(s))",
    ]
    allowed_numbers: set[float] = {
        float(summary.total_products),
        float(summary.low_stock_count),
    }

    if summary.top_selling_product:
        citations.append(f"top_seller ({summary.top_selling_product})")
        for m in re.findall(r"\d+(?:\.\d+)?", summary.top_selling_product):
            allowed_numbers.add(round(float(m), 2))

    for rec in summary.reorder_recommendations:
        allowed_numbers.update({
            float(rec.current_stock),
            float(rec.threshold),
            float(rec.recommended_reorder_qty),
        })
        if rec.estimated_restock_cost is not None:
            allowed_numbers.add(round(float(rec.estimated_restock_cost), 2))

    store_context: dict = {
        "business": tenant.business.name,
        "currency": currency,
        "total_products": summary.total_products,
        "low_stock_count": summary.low_stock_count,
        "top_selling_product": summary.top_selling_product,
        "reorder_recommendations": [r.model_dump() for r in summary.reorder_recommendations],
    }

    if asks_finance and summary.total_revenue is not None:
        tools_used.append("tool_financial_pnl")
        assert summary.total_purchases is not None
        assert summary.total_expenses is not None
        assert summary.net_profit is not None
        allowed_numbers.update({
            round(summary.total_revenue, 2),
            round(summary.total_purchases, 2),
            round(summary.total_expenses, 2),
            round(summary.net_profit, 2),
        })
        citations.append("sales_pnl & expenses")
        store_context["financials"] = {
            "total_revenue": summary.total_revenue,
            "total_purchases": summary.total_purchases,
            "total_expenses": summary.total_expenses,
            "net_profit": summary.net_profit,
        }
        answer = (
            f"Store Financial Snapshot ({tenant.business.name}, {currency}):\n"
            f"- Total Sales Revenue: {currency} {summary.total_revenue:.2f}\n"
            f"- Received Purchases: {currency} {summary.total_purchases:.2f}\n"
            f"- Operating Expenses: {currency} {summary.total_expenses:.2f}\n"
            f"- Net Cash Position: {currency} {summary.net_profit:.2f}\n"
            f"- Top Seller: {summary.top_selling_product or 'No sales recorded yet'}"
        )
    elif asks_anomaly:
        tools_used.append("tool_anomalies")
        open_alerts = (
            db.query(AnomalyAlert)
            .filter(AnomalyAlert.business_id == business_id, AnomalyAlert.status == "open")
            .all()
        )
        citations.append(f"anomaly_alerts ({len(open_alerts)} open)")
        allowed_numbers.add(float(len(open_alerts)))
        store_context["open_anomalies"] = [
            {
                "severity": al.severity,
                "anomaly_type": al.anomaly_type,
                "observed_value": round(al.observed_value, 2),
                "baseline_median": round(al.baseline_median, 2),
                "robust_z_score": round(al.robust_z_score, 2),
            }
            for al in open_alerts[:5]
        ]
        if not open_alerts:
            answer = f"There are {len(open_alerts)} open anomaly alerts in {tenant.business.name}."
        else:
            lines = [f"Found {len(open_alerts)} open anomaly alert(s):"]
            for al in open_alerts[:5]:
                allowed_numbers.update({round(al.observed_value, 2), round(al.baseline_median, 2), round(al.robust_z_score, 2)})
                lines.append(
                    f"- [{al.severity}] {al.anomaly_type}: observed {currency} {al.observed_value:.2f} "
                    f"vs median {currency} {al.baseline_median:.2f} (z={al.robust_z_score:.2f})"
                )
            answer = "\n".join(lines)
    elif any(w in q for w in ["forecast", "predict", "demand"]):
        tools_used.append("tool_latest_forecast")
        latest_run = (
            db.query(ForecastRun)
            .filter(ForecastRun.business_id == business_id)
            .order_by(ForecastRun.id.desc())
            .first()
        )
        if latest_run is None:
            store_context["latest_forecast"] = None
            answer = (
                f"No demand forecast run exists yet for {tenant.business.name}. "
                f"Active catalog size is {summary.total_products} product(s)."
            )
        else:
            citations.append(f"forecast_run #{latest_run.id}")
            allowed_numbers.update({
                float(latest_run.horizon_days),
                float(latest_run.eligible_products),
                float(latest_run.insufficient_data_count),
            })
            wape_note = ""
            if latest_run.wape is not None:
                allowed_numbers.add(round(latest_run.wape, 2))
                wape_note = f", backtest WAPE {latest_run.wape:.2f}%"
            store_context["latest_forecast"] = {
                "horizon_days": latest_run.horizon_days,
                "eligible_products": latest_run.eligible_products,
                "insufficient_data_count": latest_run.insufficient_data_count,
                "wape": round(latest_run.wape, 2) if latest_run.wape is not None else None,
            }
            answer = (
                f"Latest {latest_run.horizon_days}-day forecast for {tenant.business.name}: "
                f"{latest_run.eligible_products} eligible product(s), "
                f"{latest_run.insufficient_data_count} excluded for insufficient history{wape_note}."
            )
    elif any(w in q for w in ["restock", "reorder", "low", "stock", "inventory"]):
        if not summary.reorder_recommendations:
            answer = (
                f"All {summary.total_products} active products in {tenant.business.name} "
                "are above their low-stock thresholds. No immediate restock is required."
            )
        else:
            lines = [f"Found {summary.low_stock_count} low-stock item(s) needing restock:"]
            total_budget = 0.0
            can_cost = has_permission(tenant.role, "ai:read_finance")
            for item in summary.reorder_recommendations:
                cost_str = ""
                if can_cost and item.estimated_restock_cost is not None:
                    total_budget += item.estimated_restock_cost
                    cost_str = f" (est. {currency} {item.estimated_restock_cost:.2f})"
                lines.append(
                    f"- {item.name}: {item.current_stock} on hand (threshold {item.threshold}) -> "
                    f"Order {item.recommended_reorder_qty} units{cost_str}"
                )
            if can_cost:
                total_budget = round(total_budget, 2)
                allowed_numbers.add(total_budget)
                store_context["total_restock_budget"] = total_budget
                lines.append(f"Total estimated restock budget: {currency} {total_budget:.2f}")
            answer = "\n".join(lines)
    else:
        can_fin = has_permission(tenant.role, "ai:read_finance") and summary.total_revenue is not None
        fin_line = ""
        if can_fin:
            tools_used.append("tool_financial_pnl")
            assert summary.total_revenue is not None and summary.net_profit is not None
            allowed_numbers.update({round(summary.total_revenue, 2), round(summary.net_profit, 2)})
            store_context["financials"] = {
                "total_revenue": summary.total_revenue,
                "net_profit": summary.net_profit,
            }
            fin_line = f"- Revenue: {currency} {summary.total_revenue:.2f} | Net: {currency} {summary.net_profit:.2f}\n"
        answer = (
            f"Store Brief for {tenant.business.name} ({summary.total_products} active products):\n"
            f"{fin_line}"
            f"- Low-Stock Alerts: {summary.low_stock_count}\n"
            f"- Top Seller: {summary.top_selling_product or 'No sales yet'}"
        )

    engine_used = "deterministic"
    gemini_answer = generate_grounded_answer(prompt, store_context, tenant.role)
    if gemini_answer and _verify_numbers_grounded(gemini_answer, allowed_numbers):
        answer = gemini_answer
        engine_used = "gemini"

    numbers_ok = _verify_numbers_grounded(answer, allowed_numbers)
    based_on = (
        f"Based on live {tenant.business.name} records ({', '.join(citations)}) "
        f"under role '{tenant.role}' [{engine_used}]."
    )

    return {
        "response": answer,
        "refused": False,
        "tools_used": tools_used,
        "citations": citations,
        "based_on": based_on[:255],
        "numbers_verified": numbers_ok,
    }


@router.get("/summary", response_model=AiSummaryResponse)
def get_ai_summary(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("ai:read_stock")),
) -> AiSummaryResponse:
    """Return live AI store intelligence KPIs, quota, and reorder recommendations."""
    return _compute_store_summary(db, tenant)


@router.get("/conversations", response_model=list[AssistantConversationResponse])
def list_conversations(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("ai:read_stock")),
) -> list[AssistantConversation]:
    """List persisted assistant conversations for the current user in this business."""
    return (
        db.query(AssistantConversation)
        .filter(
            AssistantConversation.business_id == tenant.business.id,
            AssistantConversation.user_id == tenant.user.id,
        )
        .order_by(AssistantConversation.id.desc())
        .all()
    )


@router.post("/conversations", response_model=AssistantConversationResponse, status_code=201)
def create_conversation(
    title: str = Query(default="Store Assistant", min_length=1, max_length=120),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("ai:read_stock")),
) -> AssistantConversation:
    """Create a new persisted assistant conversation thread."""
    conv = AssistantConversation(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        title=title.strip(),
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


@router.get("/", response_model=list[AiInsightResponse])
def list_insights(
    conversation_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("ai:read_stock")),
) -> list[AiInsightResponse]:
    """List saved AI assistant messages for the active business."""
    query = db.query(AiInsight).filter(AiInsight.business_id == tenant.business.id)
    if not has_permission(tenant.role, "ai:read_finance"):
        query = query.filter(AiInsight.user_id == tenant.user.id)
    if conversation_id is not None:
        query = query.filter(AiInsight.conversation_id == conversation_id)
    rows = query.order_by(AiInsight.id.desc()).all()
    return [_to_insight_response(r) for r in rows]


@router.post("/", response_model=AiInsightResponse, status_code=status.HTTP_201_CREATED)
def ask_ai_assistant(
    payload: AiInsightCreate,
    simulate_down_header: str | None = Header(default=None, alias="X-Simulate-Provider-Down"),
    quota_override_header: int | None = Header(default=None, alias="X-Assistant-Quota"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("ai:read_stock")),
) -> AiInsightResponse:
    """
    Execute grounded assistant query with role-filtered tools, post-check, quota, cache,
    and graceful 503 degradation when the LLM provider is unavailable.
    """
    provider_down = (
        payload.simulate_provider_down
        or (simulate_down_header or "").lower() == "true"
        or os.getenv("ASSISTANT_PROVIDER_DOWN", "false").lower() == "true"
    )
    if provider_down:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Assistant provider is temporarily unavailable; core store operations remain active.",
        )

    conv_id = payload.conversation_id
    if conv_id is not None:
        conv = (
            db.query(AssistantConversation)
            .filter(
                AssistantConversation.id == conv_id,
                AssistantConversation.business_id == tenant.business.id,
                AssistantConversation.user_id == tenant.user.id,
            )
            .first()
        )
        if conv is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    norm_prompt = " ".join(payload.prompt.strip().lower().split())
    cache_key = f"{tenant.business.id}:{tenant.role}:{norm_prompt}"
    cached_entry = _assistant_cache.get(cache_key)
    is_cached = False
    result: dict | None = None

    if cached_entry is not None and time.monotonic() < cached_entry[0]:
        result = cached_entry[1]
        is_cached = True
    else:
        quota_limit = quota_override_header if quota_override_header is not None else DAILY_QUOTA_DEFAULT
        if _today_quota_used(db, tenant.business.id) >= quota_limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Daily assistant quota ({quota_limit}) reached for this business",
            )
        result = _run_grounded_assistant(payload.prompt, db, tenant)
        if not result["refused"]:
            _assistant_cache[cache_key] = (time.monotonic() + CACHE_TTL_SECONDS, result)

    insight = AiInsight(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        conversation_id=conv_id,
        insight_type=payload.insight_type.strip(),
        prompt=payload.prompt.strip(),
        response=result["response"],
        refused=result["refused"],
        tools_used_json=json.dumps(result["tools_used"]),
        citations_json=json.dumps(result["citations"]),
        based_on=result["based_on"],
        numbers_verified=result["numbers_verified"],
        cached=is_cached,
    )
    db.add(insight)
    db.commit()
    db.refresh(insight)
    return _to_insight_response(insight)


@router.delete("/{insight_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_insight(
    insight_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("ai:manage")),
) -> None:
    """Delete a saved AI insight owned by the active business."""
    insight = (
        db.query(AiInsight)
        .filter(
            AiInsight.id == insight_id,
            AiInsight.business_id == tenant.business.id,
        )
        .first()
    )
    if insight is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI insight not found")

    db.delete(insight)
    db.commit()
