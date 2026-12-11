from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CategoryCreate(BaseModel):
    """Payload for creating a grocery category or subcategory."""

    name: str = Field(min_length=1, max_length=80)
    parent_id: int | None = None


class CategoryUpdate(BaseModel):
    """Payload for renaming or reparenting a category."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    parent_id: int | None = None


class CategoryResponse(BaseModel):
    """Flat category representation returned by API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    name: str
    parent_id: int | None
    created_at: datetime


class CategoryTreeNode(BaseModel):
    """Hierarchical category node with nested children."""

    id: int
    name: str
    parent_id: int | None
    children: list["CategoryTreeNode"] = Field(default_factory=list)


CategoryTreeNode.model_rebuild()
