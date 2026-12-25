import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.permissions import Role
from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.business import BusinessMember
from app.models.inventory import StockLevel, StockMovement
from app.models.job import JobRun, Notification
from app.models.product import Product
from app.schemas.job import JobEnqueueRequest, JobRunResponse, NotificationResponse

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _run_job_handler(db: Session, job: JobRun, force_succeed: bool = False) -> str:
    """Execute the domain logic for a background job and return JSON result."""
    payload = json.loads(job.payload_json or "{}")
    simulate_failures = int(payload.get("simulate_failures", 0))

    if not force_succeed and job.attempts <= simulate_failures:
        raise RuntimeError(f"Simulated transient failure on attempt {job.attempts}")

    if job.job_type == "inventory_reconcile":
        products = (
            db.query(Product)
            .filter(Product.business_id == job.business_id, Product.is_pending_receipt.is_(False))
            .all()
        )
        sums = dict(
            db.query(
                StockMovement.product_id,
                func.coalesce(func.sum(StockMovement.quantity_delta), 0),
            )
            .filter(StockMovement.business_id == job.business_id)
            .group_by(StockMovement.product_id)
            .all()
        )
        drifts = 0
        for p in products:
            lvl = (
                db.query(StockLevel)
                .filter(StockLevel.business_id == job.business_id, StockLevel.product_id == p.id)
                .first()
            )
            cached = lvl.quantity_on_hand if lvl else p.stock_quantity
            if cached != int(sums.get(p.id, 0)):
                drifts += 1
        return json.dumps({"checked_products": len(products), "drifts_found": drifts})

    if job.job_type == "low_stock_notify":
        low_items = (
            db.query(Product)
            .filter(
                Product.business_id == job.business_id,
                Product.is_archived.is_(False),
                Product.is_pending_receipt.is_(False),
                Product.stock_quantity <= Product.low_stock_threshold,
            )
            .all()
        )
        if not low_items:
            return json.dumps({"low_stock_count": 0, "notifications_sent": 0})

        recipients = (
            db.query(BusinessMember)
            .filter(
                BusinessMember.business_id == job.business_id,
                BusinessMember.role.in_([Role.OWNER.value, Role.MANAGER.value]),
            )
            .all()
        )
        names = ", ".join(f"{p.name} ({p.stock_quantity})" for p in low_items[:5])
        sent = 0
        for member in recipients:
            db.add(
                Notification(
                    business_id=job.business_id,
                    user_id=member.user_id,
                    title=f"Low Stock Alert ({len(low_items)} item(s))",
                    message=f"Restock recommended for: {names}",
                    channel="in_app",
                )
            )
            sent += 1
        return json.dumps({"low_stock_count": len(low_items), "notifications_sent": sent})

    return json.dumps({"status": "completed", "job_type": job.job_type})


def execute_job_attempt(db: Session, job: JobRun, force_succeed: bool = False) -> JobRun:
    """Run one attempt with exponential backoff retry and dead-letter transition."""
    now = datetime.now(timezone.utc)
    job.attempts += 1
    job.status = "running"
    job.updated_at = now

    try:
        job.result_json = _run_job_handler(db, job, force_succeed=force_succeed)
        job.status = "succeeded"
        job.last_error = None
        job.next_retry_at = None
        job.finished_at = now
    except Exception as exc:
        job.last_error = str(exc)
        if job.attempts < job.max_attempts:
            backoff_seconds = 2 ** job.attempts
            job.status = "retrying"
            job.next_retry_at = now + timedelta(seconds=backoff_seconds)
        else:
            job.status = "dead_letter"
            job.next_retry_at = None
            job.finished_at = now

    db.commit()
    db.refresh(job)
    return job


@router.get("/", response_model=list[JobRunResponse])
def list_jobs(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("jobs:manage")),
) -> list[JobRun]:
    """List background job runs for the active business."""
    return (
        db.query(JobRun)
        .filter(JobRun.business_id == tenant.business.id)
        .order_by(JobRun.id.desc())
        .limit(100)
        .all()
    )


@router.post("/enqueue", response_model=JobRunResponse, status_code=status.HTTP_201_CREATED)
def enqueue_job(
    payload: JobEnqueueRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("jobs:manage")),
) -> JobRun:
    """Enqueue a background job and optionally execute the first attempt immediately."""
    job = JobRun(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        job_type=payload.job_type.strip(),
        payload_json=json.dumps({"simulate_failures": payload.simulate_failures}),
        status="queued",
        attempts=0,
        max_attempts=payload.max_attempts,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if payload.run_immediately:
        job = execute_job_attempt(db, job)
    return job


@router.post("/{job_id}/run", response_model=JobRunResponse)
def run_job_step(
    job_id: int,
    force_succeed: bool = Query(default=False),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("jobs:manage")),
) -> JobRun:
    """Process the next attempt for a queued or retrying job."""
    job = (
        db.query(JobRun)
        .filter(JobRun.id == job_id, JobRun.business_id == tenant.business.id)
        .first()
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if job.status not in ("queued", "retrying"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot run job in status '{job.status}'",
        )
    return execute_job_attempt(db, job, force_succeed=force_succeed)


@router.post("/{job_id}/retry", response_model=JobRunResponse)
def retry_dead_letter_job(
    job_id: int,
    clear_simulated_failure: bool = Query(default=True),
    run_immediately: bool = Query(default=True),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("jobs:manage")),
) -> JobRun:
    """Admin retry/requeue endpoint for dead-letter or failed jobs."""
    job = (
        db.query(JobRun)
        .filter(JobRun.id == job_id, JobRun.business_id == tenant.business.id)
        .first()
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if job.status not in ("dead_letter", "retrying"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only dead_letter or retrying jobs can be retried (current: {job.status})",
        )

    if clear_simulated_failure:
        job.payload_json = json.dumps({"simulate_failures": 0})
    job.status = "queued"
    job.max_attempts = max(job.max_attempts, job.attempts + 1)
    job.next_retry_at = None
    job.finished_at = None
    db.commit()
    db.refresh(job)

    if run_immediately:
        job = execute_job_attempt(db, job, force_succeed=clear_simulated_failure)
    return job


@router.get("/notifications", response_model=list[NotificationResponse])
def list_notifications(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("notifications:read")),
) -> list[Notification]:
    """List in-app notifications for the active business."""
    return (
        db.query(Notification)
        .filter(Notification.business_id == tenant.business.id)
        .order_by(Notification.id.desc())
        .limit(50)
        .all()
    )


@router.post("/notifications/{notif_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notif_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("notifications:read")),
) -> Notification:
    """Mark an in-app notification as read."""
    notif = (
        db.query(Notification)
        .filter(Notification.id == notif_id, Notification.business_id == tenant.business.id)
        .first()
    )
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")

    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return notif
