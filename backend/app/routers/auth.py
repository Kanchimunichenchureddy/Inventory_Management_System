import os
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.permissions import Role
from app.core.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    COOKIE_SECURE,
    REFRESH_TOKEN_EXPIRE_DAYS,
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    login_rate_limiter,
    verify_password,
)
from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.business import Business, BusinessInvitation, BusinessMember
from app.models.user import PasswordResetToken, RefreshToken, User
from app.schemas.auth import (
    AuthSessionResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    ResetPasswordRequest,
)
from app.schemas.user import UserCreate, UserResponse

router = APIRouter(prefix="/auth", tags=["Auth"])


def _as_utc(dt: datetime) -> datetime:
    """Normalize SQLite naive datetimes to UTC for safe comparison."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _unique_slug(db: Session, name: str) -> str:
    """Generate a unique URL-safe business slug."""
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "store"
    if db.query(Business).filter(Business.slug == base).first() is None:
        return base
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Attach access and refresh tokens as HttpOnly cookies (never exposed to JS)."""
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        path="/",
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        path="/",
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


def _clear_auth_cookies(response: Response) -> None:
    """Expire both HttpOnly auth cookies."""
    response.delete_cookie(key="access_token", path="/", samesite="lax")
    response.delete_cookie(key="refresh_token", path="/", samesite="lax")


def _issue_session_cookies(
    db: Session,
    user: User,
    response: Response,
    message: str,
    family_id: str | None = None,
) -> AuthSessionResponse:
    """Mint access + rotating refresh tokens and store them in HttpOnly cookies."""
    fam_id = family_id or uuid.uuid4().hex
    raw_refresh = generate_opaque_token()
    refresh_row = RefreshToken(
        user_id=user.id,
        family_id=fam_id,
        token_hash=hash_token(raw_refresh),
        expires_at=datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_row)
    db.commit()

    access_token = create_access_token({"sub": str(user.id), "email": user.email})
    _set_auth_cookies(response, access_token, raw_refresh)
    return AuthSessionResponse(authenticated=True, message=message)


@router.post("/register", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserCreate,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Register a user as Store Owner (new store) or invited Team Member (via invite_token)."""
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    raw_invite = (payload.invite_token or "").strip() or None
    invitation: BusinessInvitation | None = None

    if raw_invite is not None:
        invitation = (
            db.query(BusinessInvitation)
            .filter(BusinessInvitation.invite_token == raw_invite)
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
        if invitation.email.lower() != email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This invitation belongs to a different email address",
            )
        if payload.role is not None and payload.role != invitation.role:
            alias_match = payload.role in {"sales_staff", "staff"} and invitation.role in {"sales_staff", "staff"}
            if not alias_match:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invite token is for role '{invitation.role}', not '{payload.role}'",
                )
    elif payload.role is not None and payload.role != Role.OWNER.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registering as Manager, Sales Staff, or Inventory Staff requires an invite token from your Store Owner or Manager.",
        )

    admin_emails = {
        e.strip().lower()
        for e in os.getenv("ADMIN_EMAILS", "").split(",")
        if e.strip()
    }

    if invitation is not None:
        invited_business = db.query(Business).filter(Business.id == invitation.business_id).first()
        if invited_business is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invited store not found")

        user = User(
            email=email,
            full_name=payload.full_name.strip(),
            store_name=invited_business.name,
            hashed_password=hash_password(payload.password),
            is_platform_admin=email in admin_emails,
        )
        db.add(user)
        db.flush()

        membership = BusinessMember(
            business_id=invited_business.id,
            user_id=user.id,
            role=invitation.role,
        )
        db.add(membership)
        invitation.status = "accepted"
        db.commit()
        db.refresh(user)
        return _issue_session_cookies(
            db, user, response, f"Registered and joined {invited_business.name} as {invitation.role}"
        )

    store_name = payload.store_name.strip() or "My Grocery Store"
    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        store_name=store_name,
        hashed_password=hash_password(payload.password),
        is_platform_admin=email in admin_emails,
    )
    db.add(user)
    db.flush()

    business = Business(
        name=store_name,
        slug=_unique_slug(db, store_name),
        owner_id=user.id,
    )
    db.add(business)
    db.flush()

    membership = BusinessMember(
        business_id=business.id,
        user_id=user.id,
        role=Role.OWNER.value,
    )
    db.add(membership)
    db.commit()
    db.refresh(user)
    return _issue_session_cookies(db, user, response, "Account registered successfully")


@router.post("/login", response_model=AuthSessionResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Authenticate credentials with rate limiting and set HttpOnly auth cookies."""
    email = payload.email.lower().strip()
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"{client_ip}:{email}"

    if login_rate_limiter.is_blocked(rate_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait 60 seconds and try again.",
        )

    user = db.query(User).filter(User.email == email).first()
    if user is None or not verify_password(payload.password, user.hashed_password):
        login_rate_limiter.record_failure(rate_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    login_rate_limiter.reset(rate_key)
    return _issue_session_cookies(db, user, response, "Signed in successfully")


@router.post("/refresh", response_model=AuthSessionResponse)
def refresh_tokens(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Rotate refresh cookie token and revoke the entire family if reuse is detected."""
    raw_refresh = request.cookies.get("refresh_token") or (
        payload.refresh_token if payload else None
    )
    if not raw_refresh:
        _clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token",
        )

    token_hash = hash_token(raw_refresh)
    token_row = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()

    if token_row is None:
        _clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    now = datetime.now(timezone.utc)

    if token_row.revoked_at is not None:
        db.query(RefreshToken).filter(
            RefreshToken.family_id == token_row.family_id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        _clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected; session family revoked",
        )

    if _as_utc(token_row.expires_at) <= now:
        token_row.revoked_at = now
        db.commit()
        _clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired",
        )

    user = db.query(User).filter(User.id == token_row.user_id).first()
    if user is None:
        _clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    token_row.revoked_at = now
    return _issue_session_cookies(
        db, user, response, "Session refreshed", family_id=token_row.family_id
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Revoke the refresh token family and clear HttpOnly auth cookies."""
    raw_refresh = request.cookies.get("refresh_token") or (
        payload.refresh_token if payload else None
    )
    if raw_refresh:
        token_hash = hash_token(raw_refresh)
        token_row = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
        if token_row is not None:
            now = datetime.now(timezone.utc)
            db.query(RefreshToken).filter(
                RefreshToken.family_id == token_row.family_id,
                RefreshToken.revoked_at.is_(None),
            ).update({"revoked_at": now}, synchronize_session=False)
            db.commit()

    _clear_auth_cookies(response)
    return MessageResponse(message="Logged out successfully")


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> ForgotPasswordResponse:
    """Create a short-lived password reset token for the user if the email exists."""
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        return ForgotPasswordResponse(
            message="If an account exists for that email, a reset token has been generated."
        )

    raw_reset = generate_opaque_token()
    reset_row = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_token(raw_reset),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    db.add(reset_row)
    db.commit()

    return ForgotPasswordResponse(
        message="Password reset token generated. Use it below to set a new password.",
        dev_reset_token=raw_reset,
    )


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: ResetPasswordRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Reset password, revoke active refresh tokens, and clear auth cookies."""
    token_hash = hash_token(payload.token)
    reset_row = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash)
        .first()
    )
    now = datetime.now(timezone.utc)

    if (
        reset_row is None
        or reset_row.used_at is not None
        or _as_utc(reset_row.expires_at) <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        )

    user = db.query(User).filter(User.id == reset_row.user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.hashed_password = hash_password(payload.new_password)
    reset_row.used_at = now

    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id,
        RefreshToken.revoked_at.is_(None),
    ).update({"revoked_at": now}, synchronize_session=False)
    db.commit()

    _clear_auth_cookies(response)
    return MessageResponse(message="Password updated successfully. Please sign in.")


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    """Return the currently authenticated user profile."""
    return current_user
