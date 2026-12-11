from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BusinessCreate(BaseModel):
    """Payload for onboarding a new grocery store."""

    name: str = Field(min_length=1, max_length=150)
    currency: str = Field(default="USD", min_length=1, max_length=10)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    tax_rate: float = Field(default=0.0, ge=0.0, le=100.0)


class BusinessUpdate(BaseModel):
    """Payload for updating business settings (owner only)."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    currency: str | None = Field(default=None, min_length=1, max_length=10)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    tax_rate: float | None = Field(default=None, ge=0.0, le=100.0)


class BusinessResponse(BaseModel):
    """Business summary with the authenticated user's role."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    currency: str
    timezone: str
    tax_rate: float
    owner_id: int
    created_at: datetime
    role: str | None = None


class MemberResponse(BaseModel):
    """Member entry inside a business."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    email: str
    full_name: str
    role: str
    joined_at: datetime


class MemberRoleUpdate(BaseModel):
    """Payload for changing a member's role."""

    role: Literal["manager", "sales_staff", "inventory_staff", "staff"]


class MemberDirectCreate(BaseModel):
    """Payload for an Owner or Manager to create a team member login directly."""

    full_name: str = Field(min_length=1, max_length=150)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    role: Literal["manager", "sales_staff", "inventory_staff", "staff"] = "sales_staff"


class InvitationCreate(BaseModel):
    """Payload for inviting a teammate into a business."""

    email: str = Field(min_length=3, max_length=255)
    role: Literal["manager", "sales_staff", "inventory_staff", "staff"] = "sales_staff"


class InvitationResponse(BaseModel):
    """Invitation record returned by API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    email: str
    role: str
    invite_token: str
    status: str
    expires_at: datetime
    created_at: datetime


class InvitationAcceptRequest(BaseModel):
    """Payload for accepting a store invitation."""

    invite_token: str = Field(min_length=10)


class BusinessDetailResponse(BaseModel):
    """Active business detail including members, pending invitations, and current role."""

    business: BusinessResponse
    current_role: str
    members: list[MemberResponse]
    invitations: list[InvitationResponse]
