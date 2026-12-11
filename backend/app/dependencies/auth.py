from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.permissions import Role, has_permission
from app.core.security import decode_access_token
from app.database import get_db
from app.models.admin import SupportAccessGrant
from app.models.business import Business, BusinessMember
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class TenantContext:
    """Resolved tenant workspace and member role for the current request."""

    user: User
    business: Business
    role: str


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Extract and validate JWT from HttpOnly cookie (or Bearer header), returning User."""
    token: str | None = request.cookies.get("access_token")
    if not token and credentials is not None and credentials.credentials:
        token = credentials.credentials

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token)
    if payload is None or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _check_support_grant(db: Session, user: User, business_id: int) -> Business | None:
    """Return Business if a platform admin holds an active, unexpired SupportAccessGrant."""
    if not user.is_platform_admin:
        return None
    now = datetime.now(timezone.utc)
    grants = (
        db.query(SupportAccessGrant)
        .filter(
            SupportAccessGrant.admin_user_id == user.id,
            SupportAccessGrant.business_id == business_id,
            SupportAccessGrant.revoked_at.is_(None),
        )
        .all()
    )
    for g in grants:
        if _as_utc(g.expires_at) > now:
            return db.query(Business).filter(Business.id == business_id).first()
    return None


def get_tenant_context(
    x_business_id: int | None = Header(default=None, alias="X-Business-Id"),
    x_business_slug: str | None = Header(default=None, alias="X-Business-Slug"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantContext:
    """Resolve the active Business and verify membership or active SupportAccessGrant."""
    if x_business_id is not None:
        membership = (
            db.query(BusinessMember)
            .filter(
                BusinessMember.business_id == x_business_id,
                BusinessMember.user_id == current_user.id,
            )
            .first()
        )
        if membership is not None:
            return TenantContext(user=current_user, business=membership.business, role=membership.role)

        supported_biz = _check_support_grant(db, current_user, x_business_id)
        if supported_biz is not None:
            return TenantContext(user=current_user, business=supported_biz, role=Role.OWNER.value)

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this business",
        )

    if x_business_slug is not None:
        business = db.query(Business).filter(Business.slug == x_business_slug.strip()).first()
        if business is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this business",
            )
        membership = (
            db.query(BusinessMember)
            .filter(
                BusinessMember.business_id == business.id,
                BusinessMember.user_id == current_user.id,
            )
            .first()
        )
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this business",
            )
        return TenantContext(user=current_user, business=business, role=membership.role)

    membership = (
        db.query(BusinessMember)
        .filter(BusinessMember.user_id == current_user.id)
        .order_by(BusinessMember.id.asc())
        .first()
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active business membership. Complete onboarding or accept an invitation.",
        )

    return TenantContext(user=current_user, business=membership.business, role=membership.role)


def require_permission(permission: str) -> Callable[[TenantContext], TenantContext]:
    """Return a FastAPI dependency that enforces a permission from PERMISSION_MATRIX."""

    def _checker(tenant: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if not has_permission(tenant.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{tenant.role}' does not have permission '{permission}'",
            )
        return tenant

    return _checker


def require_platform_admin(current_user: User = Depends(get_current_user)) -> User:
    """Restrict platform admin endpoints strictly to verified platform admins."""
    if not current_user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator access required",
        )
    return current_user
