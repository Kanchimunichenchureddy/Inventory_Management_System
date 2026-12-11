"""Role-based access control tests verifying Manager, Sales Staff, and Inventory Staff boundaries."""

import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.gettempdir()) / 'pytest_rbac_init.db'}"
os.environ["LLM_PROVIDER"] = "none"

from tests.test_pilot_e2e import _bind_test_db  # noqa: E402
from app.main import app  # noqa: E402


def test_manager_permissions_and_staff_management(tmp_path: Path) -> None:
    """Verify Manager can run full store ops and manage Sales/Inventory staff without platform/owner rights."""
    engine = _bind_test_db(tmp_path / "manager_rbac.db")
    try:
        owner_client = TestClient(app)
        reg_owner = owner_client.post(
            "/auth/register",
            json={
                "email": "owner@store.com",
                "full_name": "Store Owner",
                "store_name": "GreenBasket",
                "password": "password123",
            },
        )
        assert reg_owner.status_code == 201
        biz = owner_client.get("/businesses/").json()[0]
        hdr = {"X-Business-Id": str(biz["id"])}

        # Owner invites two managers
        inv_mgr1 = owner_client.post(
            "/businesses/current/invitations",
            headers=hdr,
            json={"email": "mgr1@store.com", "role": "manager"},
        )
        assert inv_mgr1.status_code == 201
        inv_mgr2 = owner_client.post(
            "/businesses/current/invitations",
            headers=hdr,
            json={"email": "mgr2@store.com", "role": "manager"},
        )
        assert inv_mgr2.status_code == 201

        mgr1_client = TestClient(app)
        assert (
            mgr1_client.post(
                "/auth/register",
                json={
                    "email": "mgr1@store.com",
                    "full_name": "Manager One",
                    "store_name": "Temp1",
                    "password": "password123",
                },
            ).status_code
            == 201
        )
        assert (
            mgr1_client.post(
                "/businesses/invitations/accept",
                json={"invite_token": inv_mgr1.json()["invite_token"]},
            ).status_code
            == 200
        )

        mgr2_client = TestClient(app)
        assert (
            mgr2_client.post(
                "/auth/register",
                json={
                    "email": "mgr2@store.com",
                    "full_name": "Manager Two",
                    "store_name": "Temp2",
                    "password": "password123",
                },
            ).status_code
            == 201
        )
        assert (
            mgr2_client.post(
                "/businesses/invitations/accept",
                json={"invite_token": inv_mgr2.json()["invite_token"]},
            ).status_code
            == 200
        )

        # Manager CANNOT manage platform or change store settings
        assert mgr1_client.get("/admin/overview", headers=hdr).status_code == 403
        assert (
            mgr1_client.put("/businesses/current", headers=hdr, json={"tax_rate": 12.0}).status_code
            == 403
        )
        assert (
            mgr1_client.post(
                "/businesses/current/invitations",
                headers=hdr,
                json={"email": "blocked_mgr@store.com", "role": "manager"},
            ).status_code
            == 403
        )

        # Manager CAN invite sales_staff and switch their role to inventory_staff
        inv_staff = mgr1_client.post(
            "/businesses/current/invitations",
            headers=hdr,
            json={"email": "cashier@store.com", "role": "sales_staff"},
        )
        assert inv_staff.status_code == 201

        staff_client = TestClient(app)
        assert (
            staff_client.post(
                "/auth/register",
                json={
                    "email": "cashier@store.com",
                    "full_name": "Cashier Joe",
                    "store_name": "TempStaff",
                    "password": "password123",
                },
            ).status_code
            == 201
        )
        assert (
            staff_client.post(
                "/businesses/invitations/accept",
                json={"invite_token": inv_staff.json()["invite_token"]},
            ).status_code
            == 200
        )

        detail = mgr1_client.get("/businesses/current", headers=hdr).json()
        members = {m["email"]: m for m in detail["members"]}
        owner_member = members["owner@store.com"]
        mgr2_member = members["mgr2@store.com"]
        staff_member = members["cashier@store.com"]

        # Manager cannot modify Owner or another Manager, nor promote staff to Manager
        assert (
            mgr1_client.patch(
                f"/businesses/current/members/{owner_member['id']}",
                headers=hdr,
                json={"role": "sales_staff"},
            ).status_code
            == 400
        )
        assert (
            mgr1_client.patch(
                f"/businesses/current/members/{mgr2_member['id']}",
                headers=hdr,
                json={"role": "sales_staff"},
            ).status_code
            == 403
        )
        assert (
            mgr1_client.patch(
                f"/businesses/current/members/{staff_member['id']}",
                headers=hdr,
                json={"role": "manager"},
            ).status_code
            == 403
        )

        # Manager CAN update sales_staff <-> inventory_staff and remove them
        switched = mgr1_client.patch(
            f"/businesses/current/members/{staff_member['id']}",
            headers=hdr,
            json={"role": "inventory_staff"},
        )
        assert switched.status_code == 200
        assert switched.json()["role"] == "inventory_staff"
        assert (
            mgr1_client.delete(
                f"/businesses/current/members/{staff_member['id']}", headers=hdr
            ).status_code
            == 204
        )

        # Manager CAN run products, suppliers, purchases, inventory, sales, and full analytics
        prod = mgr1_client.post(
            "/products/",
            headers=hdr,
            json={
                "name": "Fresh Milk",
                "sku": "MLK-01",
                "category": "Dairy",
                "unit": "L",
                "cost_price": 2.0,
                "selling_price": 3.0,
                "stock_quantity": 20,
                "low_stock_threshold": 5,
            },
        )
        assert prod.status_code == 201
        pid = prod.json()["id"]

        sup = mgr1_client.post(
            "/suppliers/",
            headers=hdr,
            json={"name": "Dairy Co", "contact_name": "Sam", "phone": "555-0100", "email": ""},
        )
        assert sup.status_code == 201

        po = mgr1_client.post(
            "/purchases/",
            headers=hdr,
            json={
                "product_id": pid,
                "supplier_id": sup.json()["id"],
                "quantity": 10,
                "unit_cost": 2.0,
                "receive_immediately": True,
            },
        )
        assert po.status_code == 201
        assert po.json()["status"] == "received"

        adj = mgr1_client.post(
            "/inventory/adjustments",
            headers=hdr,
            json={"product_id": pid, "quantity_delta": -2, "reason": "Damaged"},
        )
        assert adj.status_code == 201

        sale = mgr1_client.post(
            "/sales/",
            headers=hdr,
            json={"items": [{"product_id": pid, "quantity": 3}], "payment_method": "Cash"},
        )
        assert sale.status_code == 201
        assert sale.json()["invoice_number"] == "INV-000001"

        analytics = mgr1_client.get("/analytics/report", headers=hdr)
        assert analytics.status_code == 200
        assert analytics.json()["pnl"] is not None
    finally:
        engine.dispose()


def test_register_with_role_invite_and_direct_member_create(tmp_path: Path) -> None:
    """Verify Register role+invite onboarding and Owner/Manager direct staff creation."""
    engine = _bind_test_db(tmp_path / "register_role.db")
    try:
        owner_client = TestClient(app)
        assert (
            owner_client.post(
                "/auth/register",
                json={
                    "email": "boss@fresh.com",
                    "full_name": "Boss",
                    "store_name": "FreshHub",
                    "password": "password123",
                    "role": "owner",
                },
            ).status_code
            == 201
        )
        biz = owner_client.get("/businesses/").json()[0]
        hdr = {"X-Business-Id": str(biz["id"])}

        # Registering as manager without invite_token must fail cleanly
        no_invite = TestClient(app).post(
            "/auth/register",
            json={
                "email": "rogue@fresh.com",
                "full_name": "Rogue",
                "password": "password123",
                "role": "manager",
            },
        )
        assert no_invite.status_code == 400

        # Invite manager -> register directly with role='manager' + invite_token
        inv = owner_client.post(
            "/businesses/current/invitations",
            headers=hdr,
            json={"email": "invited_mgr@fresh.com", "role": "manager"},
        )
        assert inv.status_code == 201

        invited_client = TestClient(app)
        reg_mgr = invited_client.post(
            "/auth/register",
            json={
                "email": "invited_mgr@fresh.com",
                "full_name": "Invited Manager",
                "password": "password123",
                "role": "manager",
                "invite_token": inv.json()["invite_token"],
            },
        )
        assert reg_mgr.status_code == 201
        mgr_businesses = invited_client.get("/businesses/").json()
        assert len(mgr_businesses) == 1
        assert mgr_businesses[0]["id"] == biz["id"]
        assert mgr_businesses[0]["role"] == "manager"

        # Owner creates a direct manager login; that manager creates a direct sales_staff login
        direct_mgr = owner_client.post(
            "/businesses/current/members/create",
            headers=hdr,
            json={
                "full_name": "Direct Manager",
                "email": "direct_mgr@fresh.com",
                "password": "password123",
                "role": "manager",
            },
        )
        assert direct_mgr.status_code == 201
        assert direct_mgr.json()["role"] == "manager"

        dm_client = TestClient(app)
        assert (
            dm_client.post(
                "/auth/login",
                json={"email": "direct_mgr@fresh.com", "password": "password123"},
            ).status_code
            == 200
        )

        # Direct manager can create sales_staff directly, but NOT another manager
        assert (
            dm_client.post(
                "/businesses/current/members/create",
                headers=hdr,
                json={
                    "full_name": "Cashier Lee",
                    "email": "cashier_lee@fresh.com",
                    "password": "password123",
                    "role": "sales_staff",
                },
            ).status_code
            == 201
        )
        assert (
            dm_client.post(
                "/businesses/current/members/create",
                headers=hdr,
                json={
                    "full_name": "Second Mgr",
                    "email": "sec_mgr@fresh.com",
                    "password": "password123",
                    "role": "manager",
                },
            ).status_code
            == 403
        )
    finally:
        engine.dispose()
