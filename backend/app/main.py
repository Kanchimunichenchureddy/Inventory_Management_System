import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

import app.models  # noqa: F401 - ensures all SQLAlchemy models are registered before create_all
from app.core.metrics import metrics_store
from app.database import Base, engine, ensure_schema_columns
from app.routers import (
    admin_router,
    ai_insights_router,
    analytics_router,
    anomalies_router,
    audit_router,
    auth_router,
    businesses_router,
    categories_router,
    dashboard_router,
    expenses_router,
    forecasts_router,
    inventory_router,
    invoices_router,
    jobs_router,
    products_router,
    purchases_router,
    sales_router,
    suppliers_router,
)

Base.metadata.create_all(bind=engine)
ensure_schema_columns()

app = FastAPI(
    title="Grocery Management System with AI",
    description="Modular 1-to-1 full-stack Grocery Management & AI Intelligence API",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_and_observability_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Attach X-Request-Id, OWASP security headers, and record Prometheus metrics."""
    incoming_id = request.headers.get("X-Request-Id", "").strip()
    request_id = incoming_id if 8 <= len(incoming_id) <= 64 else uuid.uuid4().hex

    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    metrics_store.observe(response.status_code, elapsed_ms)

    response.headers["X-Request-Id"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Simple liveness endpoint."""
    return {"status": "ok"}


app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(businesses_router)
app.include_router(dashboard_router)
app.include_router(analytics_router)
app.include_router(forecasts_router)
app.include_router(anomalies_router)
app.include_router(categories_router)
app.include_router(products_router)
app.include_router(inventory_router)
app.include_router(sales_router)
app.include_router(suppliers_router)
app.include_router(invoices_router)
app.include_router(purchases_router)
app.include_router(expenses_router)
app.include_router(jobs_router)
app.include_router(audit_router)
app.include_router(ai_insights_router)
