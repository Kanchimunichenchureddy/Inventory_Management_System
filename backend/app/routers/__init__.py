from app.routers.admin import router as admin_router
from app.routers.ai_insights import router as ai_insights_router
from app.routers.analytics import router as analytics_router
from app.routers.anomalies import router as anomalies_router
from app.routers.audit import router as audit_router
from app.routers.auth import router as auth_router
from app.routers.businesses import router as businesses_router
from app.routers.categories import router as categories_router
from app.routers.dashboard import router as dashboard_router
from app.routers.expenses import router as expenses_router
from app.routers.forecasts import router as forecasts_router
from app.routers.inventory import router as inventory_router
from app.routers.invoices import router as invoices_router
from app.routers.jobs import router as jobs_router
from app.routers.products import router as products_router
from app.routers.purchases import router as purchases_router
from app.routers.sales import router as sales_router
from app.routers.suppliers import router as suppliers_router

__all__ = [
    "admin_router",
    "ai_insights_router",
    "analytics_router",
    "anomalies_router",
    "audit_router",
    "auth_router",
    "businesses_router",
    "categories_router",
    "dashboard_router",
    "expenses_router",
    "forecasts_router",
    "inventory_router",
    "invoices_router",
    "jobs_router",
    "products_router",
    "purchases_router",
    "sales_router",
    "suppliers_router",
]
