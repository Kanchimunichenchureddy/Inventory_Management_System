from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class UserCreate(BaseModel):
    """Payload for registering a new grocery store owner or invited team member."""

    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=150)
    store_name: str = Field(default="My Grocery Store", min_length=1, max_length=150)
    password: str = Field(min_length=6, max_length=128)
    role: Literal["owner", "manager", "sales_staff", "inventory_staff", "staff"] | None = None
    invite_token: str | None = Field(default=None, max_length=128)


class UserUpdate(BaseModel):
    """Payload for updating user profile fields."""

    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    store_name: str | None = Field(default=None, min_length=1, max_length=150)


class UserResponse(BaseModel):
    """Public user profile returned by API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    store_name: str
    is_platform_admin: bool
    created_at: datetime
