from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.category import Category
from app.schemas.category import (
    CategoryCreate,
    CategoryResponse,
    CategoryTreeNode,
    CategoryUpdate,
)

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("/", response_model=list[CategoryResponse])
def list_categories(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("categories:read")),
) -> list[Category]:
    """List all categories belonging to the active business."""
    return (
        db.query(Category)
        .filter(Category.business_id == tenant.business.id)
        .order_by(Category.name.asc(), Category.id.asc())
        .all()
    )


@router.get("/tree", response_model=list[CategoryTreeNode])
def get_category_tree(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("categories:read")),
) -> list[CategoryTreeNode]:
    """Return the hierarchical category tree for the active business."""
    rows = (
        db.query(Category)
        .filter(Category.business_id == tenant.business.id)
        .order_by(Category.name.asc(), Category.id.asc())
        .all()
    )
    nodes: dict[int, CategoryTreeNode] = {
        row.id: CategoryTreeNode(id=row.id, name=row.name, parent_id=row.parent_id, children=[])
        for row in rows
    }
    roots: list[CategoryTreeNode] = []
    for row in rows:
        node = nodes[row.id]
        if row.parent_id is not None and row.parent_id in nodes:
            nodes[row.parent_id].children.append(node)
        else:
            roots.append(node)
    return roots


@router.post("/", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("categories:write")),
) -> Category:
    """Create a category or subcategory scoped to the active business."""
    name = payload.name.strip()
    if payload.parent_id is not None:
        parent = (
            db.query(Category)
            .filter(
                Category.id == payload.parent_id,
                Category.business_id == tenant.business.id,
            )
            .first()
        )
        if parent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Parent category not found in this business",
            )

    duplicate = (
        db.query(Category)
        .filter(
            Category.business_id == tenant.business.id,
            Category.name == name,
            Category.parent_id == payload.parent_id,
        )
        .first()
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Category '{name}' already exists under this parent",
        )

    category = Category(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        name=name,
        parent_id=payload.parent_id,
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


@router.put("/{category_id}", response_model=CategoryResponse)
def update_category(
    category_id: int,
    payload: CategoryUpdate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("categories:write")),
) -> Category:
    """Rename or reparent a category owned by the active business."""
    category = (
        db.query(Category)
        .filter(
            Category.id == category_id,
            Category.business_id == tenant.business.id,
        )
        .first()
    )
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")

    update_data = payload.model_dump(exclude_unset=True)
    if "parent_id" in update_data and update_data["parent_id"] is not None:
        if update_data["parent_id"] == category.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A category cannot be its own parent",
            )
        parent = (
            db.query(Category)
            .filter(
                Category.id == update_data["parent_id"],
                Category.business_id == tenant.business.id,
            )
            .first()
        )
        if parent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Parent category not found in this business",
            )

    for field, value in update_data.items():
        setattr(category, field, value.strip() if isinstance(value, str) else value)

    db.commit()
    db.refresh(category)
    return category


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("categories:write")),
) -> None:
    """Delete a category owned by the active business."""
    category = (
        db.query(Category)
        .filter(
            Category.id == category_id,
            Category.business_id == tenant.business.id,
        )
        .first()
    )
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")

    db.delete(category)
    db.commit()
