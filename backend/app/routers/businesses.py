import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import Role, has_permission
from app.core.security import generate_opaque_token, hash_password
from app.database import get_db
from app.dependencies.auth import (
    TenantContext,
    get_current_user,
    get_tenant_context,
    require_permission,
)
from app.models.business import Business, BusinessInvitation, BusinessMember
from app.models.user import User
from app.routers.audit import record_audit
from app.schemas.business import (
    BusinessCreate,
    BusinessDetailResponse,
    BusinessResponse,
    BusinessUpdate,
    InvitationAcceptRequest,
    InvitationCreate,
    InvitationResponse,
    MemberDirectCreate,
    MemberResponse,
    MemberRoleUpdate,
)

router = APIRouter(prefix="/businesses", tags=["Businesses"])


def _as_utc(dt: datetime) -> datetime:
    """Normalize SQLite naive datetimes to UTC for safe comparison."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _unique_slug(db: Session, name: str) -> str:
    """Generate a unique URL-safe slug for a business."""
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "store"
    if db.query(Business).filter(Business.slug == base).first() is None:
        return base
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _to_business_response(business: Business, role: str | None = None) -> BusinessResponse:
    """Map a Business ORM row to BusinessResponse."""
    return BusinessResponse(
        id=business.id,
        name=business.name,
        slug=business.slug,
        currency=business.currency,
        timezone=business.timezone,
        tax_rate=business.tax_rate,
        owner_id=business.owner_id,
        created_at=business.created_at,
        role=role,
    )


def _to_member_response(member: BusinessMember) -> MemberResponse:
    """Map a BusinessMember ORM row with joined User info."""
    return MemberResponse(
        id=member.id,
        business_id=member.business_id,
        user_id=member.user_id,
        email=member.user.email,
        full_name=member.user.full_name,
        role=member.role,
        joined_at=member.joined_at,
    )


@router.get("/", response_model=list[BusinessResponse])
def list_my_businesses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[BusinessResponse]:
    """List all businesses the authenticated user belongs to."""
    memberships = (
        db.query(BusinessMember)
        .options(joinedload(BusinessMember.business))
        .filter(BusinessMember.user_id == current_user.id)
        .order_by(BusinessMember.id.asc())
        .all()
    )
    return [_to_business_response(m.business, role=m.role) for m in memberships]


@router.post("/onboard", response_model=BusinessResponse, status_code=status.HTTP_201_CREATED)
def onboard_business(
    payload: BusinessCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BusinessResponse:
    """Create a new business and owner membership atomically in one transaction."""
    name = payload.name.strip()
    business = Business(
        name=name,
        slug=_unique_slug(db, name),
        currency=payload.currency.strip().upper(),
        timezone=payload.timezone.strip(),
        tax_rate=payload.tax_rate,
        owner_id=current_user.id,
    )
    db.add(business)
    db.flush()

    membership = BusinessMember(
        business_id=business.id,
        user_id=current_user.id,
        role=Role.OWNER.value,
    )
    db.add(membership)
    db.commit()
    db.refresh(business)
    return _to_business_response(business, role=Role.OWNER.value)


@router.get("/by-slug/{slug}", response_model=BusinessResponse)
def resolve_by_slug(
    slug: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BusinessResponse:
    """Resolve a business by slug only if the authenticated user is a member."""
    business = db.query(Business).filter(Business.slug == slug.strip()).first()
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")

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
    return _to_business_response(business, role=membership.role)


@router.get("/current", response_model=BusinessDetailResponse)
def get_current_business(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
) -> BusinessDetailResponse:
    """Return active business details, members, and pending invitations."""
    members = (
        db.query(BusinessMember)
        .options(joinedload(BusinessMember.user))
        .filter(BusinessMember.business_id == tenant.business.id)
        .order_by(BusinessMember.id.asc())
        .all()
    )
    invitations: list[BusinessInvitation] = []
    if has_permission(tenant.role, "business:invite_staff"):
        invitations = (
            db.query(BusinessInvitation)
            .filter(
                BusinessInvitation.business_id == tenant.business.id,
                BusinessInvitation.status == "pending",
            )
            .order_by(BusinessInvitation.id.desc())
            .all()
        )

    return BusinessDetailResponse(
        business=_to_business_response(tenant.business, role=tenant.role),
        current_role=tenant.role,
        members=[_to_member_response(m) for m in members],
        invitations=[InvitationResponse.model_validate(inv) for inv in invitations],
    )


@router.put("/current", response_model=BusinessResponse)
def update_current_business(
    payload: BusinessUpdate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("business:update_settings")),
) -> BusinessResponse:
    """Update active business settings (owner only)."""
    business = db.query(Business).filter(Business.id == tenant.business.id).first()
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")

    update_data = payload.model_dump(exclude_unset=True)
    before = {k: getattr(business, k) for k in update_data}
    for field, value in update_data.items():
        if field == "currency" and isinstance(value, str):
            setattr(business, field, value.strip().upper())
        elif isinstance(value, str):
            setattr(business, field, value.strip())
        else:
            setattr(business, field, value)

    after = {k: getattr(business, k) for k in update_data}
    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="business.update_settings",
        entity_type="business",
        entity_id=business.id,
        before=before,
        after=after,
    )
    db.commit()
    db.refresh(business)
    return _to_business_response(business, role=tenant.role)


@router.post(
    "/current/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    payload: InvitationCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("business:invite_staff")),
) -> BusinessInvitation:
    """Invite a teammate to the active business (managers can only invite staff)."""
    if payload.role == Role.MANAGER.value and not has_permission(
        tenant.role, "business:invite_manager"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the business owner can invite managers",
        )

    email = payload.email.lower().strip()
    existing_user = db.query(User).filter(User.email == email).first()
    if existing_user is not None:
        existing_member = (
            db.query(BusinessMember)
            .filter(
                BusinessMember.business_id == tenant.business.id,
                BusinessMember.user_id == existing_user.id,
            )
            .first()
        )
        if existing_member is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This user is already a member of the business",
            )

    invitation = BusinessInvitation(
        business_id=tenant.business.id,
        email=email,
        role=payload.role,
        invite_token=generate_opaque_token(),
        status="pending",
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return invitation


@router.post("/invitations/accept", response_model=BusinessResponse)
def accept_invitation(
    payload: InvitationAcceptRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BusinessResponse:
    """Accept a pending business invitation matching the authenticated user's email."""
    invitation = (
        db.query(BusinessInvitation)
        .filter(BusinessInvitation.invite_token == payload.invite_token.strip())
        .first()
    )
    now = datetime.now(timezone.utc)
    if (
        invitation is None
        or invitation.status != "pending"
        or _as_utc(invitation.expires_at) <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired invitation token",
        )

    if invitation.email.lower() != current_user.email.lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invitation belongs to a different email address",
        )

    existing_member = (
        db.query(BusinessMember)
        .filter(
            BusinessMember.business_id == invitation.business_id,
            BusinessMember.user_id == current_user.id,
        )
        .first()
    )
    if existing_member is None:
        member = BusinessMember(
            business_id=invitation.business_id,
            user_id=current_user.id,
            role=invitation.role,
        )
        db.add(member)

    invitation.status = "accepted"
    db.commit()

    business = db.query(Business).filter(Business.id == invitation.business_id).first()
    assert business is not None
    return _to_business_response(business, role=invitation.role)


@router.post(
    "/current/members/create",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_member_directly(
    payload: MemberDirectCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("business:invite_staff")),
) -> MemberResponse:
    """Create a new staff or manager user account directly inside the active store."""
    if payload.role == Role.MANAGER.value and not has_permission(
        tenant.role, "business:invite_manager"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the business owner can create managers",
        )

    email = payload.email.lower().strip()
    existing_user = db.query(User).filter(User.email == email).first()
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Use 'Send Invite' so they can join with an invite token.",
        )

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        store_name=tenant.business.name,
        hashed_password=hash_password(payload.password),
        is_platform_admin=False,
    )
    db.add(user)
    db.flush()

    member = BusinessMember(
        business_id=tenant.business.id,
        user_id=user.id,
        role=payload.role,
    )
    db.add(member)
    db.flush()

    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="member.create",
        entity_type="business_member",
        entity_id=member.id,
        before=None,
        after={"email": email, "role": payload.role},
    )
    db.commit()
    member = (
        db.query(BusinessMember)
        .options(joinedload(BusinessMember.user))
        .filter(BusinessMember.id == member.id)
        .one()
    )
    return _to_member_response(member)


def _validate_member_management_scope(
    actor_role: str,
    target_current_role: str,
    new_role: str | None = None,
) -> None:
    """Enforce hierarchy: owners manage everyone except owners; managers only manage sales/inventory staff."""
    if target_current_role == Role.OWNER.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot modify or remove the business owner",
        )
    if not has_permission(actor_role, "business:manage_managers"):
        if target_current_role == Role.MANAGER.value:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the business owner can modify or remove managers",
            )
        if new_role == Role.MANAGER.value:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the business owner can assign the manager role",
            )


@router.patch("/current/members/{member_id}", response_model=MemberResponse)
def update_member_role(
    member_id: int,
    payload: MemberRoleUpdate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("business:manage_members")),
) -> MemberResponse:
    """Update a teammate's role inside the active business (owners manage all; managers manage staff)."""
    member = (
        db.query(BusinessMember)
        .options(joinedload(BusinessMember.user))
        .filter(
            BusinessMember.id == member_id,
            BusinessMember.business_id == tenant.business.id,
        )
        .first()
    )
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    _validate_member_management_scope(tenant.role, member.role, payload.role)

    old_role = member.role
    member.role = payload.role
    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="member.role_update",
        entity_type="business_member",
        entity_id=member.id,
        before={"role": old_role, "email": member.user.email},
        after={"role": member.role, "email": member.user.email},
    )
    db.commit()
    db.refresh(member)
    return _to_member_response(member)


@router.delete("/current/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    member_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("business:manage_members")),
) -> None:
    """Remove a teammate from the active business (owners manage non-owners; managers manage staff)."""
    member = (
        db.query(BusinessMember)
        .options(joinedload(BusinessMember.user))
        .filter(
            BusinessMember.id == member_id,
            BusinessMember.business_id == tenant.business.id,
        )
        .first()
    )
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    _validate_member_management_scope(tenant.role, member.role)

    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="member.remove",
        entity_type="business_member",
        entity_id=member.id,
        before={"role": member.role, "email": member.user.email},
        after=None,
    )
    db.delete(member)
    db.commit()
