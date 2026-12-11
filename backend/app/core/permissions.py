from enum import Enum


class Role(str, Enum):
    """Supported store membership roles aligned with the 4-role permission matrix."""

    OWNER = "owner"
    MANAGER = "manager"
    SALES_STAFF = "sales_staff"
    INVENTORY_STAFF = "inventory_staff"
    STAFF = "staff"  # Legacy alias mapped alongside SALES_STAFF


ALL_ROLES = {
    Role.OWNER,
    Role.MANAGER,
    Role.SALES_STAFF,
    Role.INVENTORY_STAFF,
    Role.STAFF,
}

# Explicit server-side permission matrix
PERMISSION_MATRIX: dict[str, set[str]] = {
    "business:read": ALL_ROLES,
    "business:update_settings": {Role.OWNER},
    "business:manage_members": {Role.OWNER, Role.MANAGER},
    "business:manage_managers": {Role.OWNER},
    "business:invite_manager": {Role.OWNER},
    "business:invite_staff": {Role.OWNER, Role.MANAGER},
    "categories:read": ALL_ROLES,
    "categories:write": {Role.OWNER, Role.MANAGER},
    "products:read": ALL_ROLES,
    "products:write": {Role.OWNER, Role.MANAGER},
    "products:write_limited": {Role.OWNER, Role.MANAGER, Role.INVENTORY_STAFF},
    "inventory:read": ALL_ROLES,
    "inventory:write": {Role.OWNER, Role.MANAGER, Role.INVENTORY_STAFF},
    "inventory:reconcile": {Role.OWNER, Role.MANAGER, Role.INVENTORY_STAFF},
    "sales:read": {Role.OWNER, Role.MANAGER, Role.SALES_STAFF, Role.STAFF},
    "sales:create": {Role.OWNER, Role.MANAGER, Role.SALES_STAFF, Role.STAFF},
    "sales:manage": {Role.OWNER, Role.MANAGER},
    "suppliers:read": {Role.OWNER, Role.MANAGER, Role.INVENTORY_STAFF},
    "suppliers:write": {Role.OWNER, Role.MANAGER},
    "purchases:read": {Role.OWNER, Role.MANAGER, Role.INVENTORY_STAFF},
    "purchases:write": {Role.OWNER, Role.MANAGER},
    "purchases:receive": {Role.OWNER, Role.MANAGER, Role.INVENTORY_STAFF},
    "invoices:read": {Role.OWNER, Role.MANAGER, Role.INVENTORY_STAFF},
    "invoices:write": {Role.OWNER, Role.MANAGER},
    "expenses:read": {Role.OWNER, Role.MANAGER},
    "expenses:write": {Role.OWNER, Role.MANAGER},
    "dashboard:read": {Role.OWNER, Role.MANAGER},
    "analytics:read_ops": ALL_ROLES,
    "analytics:read_margin": {Role.OWNER, Role.MANAGER},
    "jobs:manage": {Role.OWNER, Role.MANAGER},
    "notifications:read": ALL_ROLES,
    "audit:read": {Role.OWNER},
    "forecasts:read": {Role.OWNER, Role.MANAGER, Role.INVENTORY_STAFF, Role.SALES_STAFF, Role.STAFF},
    "forecasts:run": {Role.OWNER, Role.MANAGER},
    "anomalies:read": {Role.OWNER, Role.MANAGER},
    "anomalies:run": {Role.OWNER, Role.MANAGER},
    "anomalies:ack": {Role.OWNER, Role.MANAGER},
    "ai:read_stock": ALL_ROLES,
    "ai:read_finance": {Role.OWNER, Role.MANAGER},
    "ai:manage": {Role.OWNER, Role.MANAGER},
}


def has_permission(role: str, permission: str) -> bool:
    """Return True if the given role grants the requested permission."""
    allowed = PERMISSION_MATRIX.get(permission, set())
    return role in allowed
