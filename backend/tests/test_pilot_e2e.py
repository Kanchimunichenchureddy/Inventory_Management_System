"""Week 16 End-to-End Pilot Onboarding, Backup/Restore, and Core Contract Tests."""

import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.gettempdir()) / 'pytest_init.db'}"
os.environ["LLM_PROVIDER"] = "none"

import app.database as db_mod  # noqa: E402
import app.models  # noqa: F401, E402
from app.main import app  # noqa: E402
from scripts.backup_restore import backup_sqlite, restore_sqlite  # noqa: E402


def _bind_test_db(db_path: Path):
    """Point SQLAlchemy engine & SessionLocal at an isolated SQLite file."""
    db_mod.engine.dispose()
    new_engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(new_engine, "connect")
    def _configure(conn, _rec):  # type: ignore[no-untyped-def]
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    db_mod.engine = new_engine
    db_mod.SessionLocal.configure(bind=new_engine)
    db_mod.Base.metadata.create_all(bind=new_engine)
    return new_engine


def test_seed_free_pilot_shops_and_first_sale(tmp_path: Path) -> None:
    """Verify 3 pilot shops onboard cleanly without seeds and record first POS sales."""
    db_path = tmp_path / "pilot.db"
    engine = _bind_test_db(db_path)

    try:
        for idx in range(1, 4):
            client = TestClient(app)
            reg = client.post(
                "/auth/register",
                json={
                    "email": f"pilot{idx}@shop.com",
                    "full_name": f"Pilot Owner {idx}",
                    "store_name": f"Pilot Mart {idx}",
                    "password": "password123",
                },
            )
            assert reg.status_code == 201

            prod = client.post(
                "/products/",
                json={
                    "name": f"Fresh Apples {idx}",
                    "sku": f"APL-{idx:03d}",
                    "category": "Produce",
                    "unit": "kg",
                    "cost_price": 1.50,
                    "selling_price": 3.00,
                    "stock_quantity": 25,
                    "low_stock_threshold": 5,
                },
            )
            assert prod.status_code == 201
            pid = prod.json()["id"]

            sale = client.post("/sales/", json={"product_id": pid, "quantity": 2})
            assert sale.status_code == 201
            assert sale.json()["invoice_number"] == "INV-000001"

            reconcile = client.post("/inventory/reconcile")
            assert reconcile.status_code == 200
            assert reconcile.json()["drifts_found"] == 0
    finally:
        engine.dispose()


def test_backup_and_verified_restore(tmp_path: Path) -> None:
    """Verify hot SQLite backup + checksum + integrity-checked restore recovers all data."""
    db_path = tmp_path / "safemart.db"
    engine1 = _bind_test_db(db_path)

    try:
        client = TestClient(app)
        assert (
            client.post(
                "/auth/register",
                json={
                    "email": "backup@shop.com",
                    "full_name": "Backup Owner",
                    "store_name": "SafeMart",
                    "password": "password123",
                },
            ).status_code
            == 201
        )
        prod = client.post(
            "/products/",
            json={
                "name": "Jasmine Rice",
                "sku": "RIC-100",
                "cost_price": 8.0,
                "selling_price": 14.0,
                "stock_quantity": 50,
            },
        ).json()
        assert client.post("/sales/", json={"product_id": prod["id"], "quantity": 5}).status_code == 201

        backup_file = tmp_path / "backups" / "safemart.db"
        backup_sqlite(db_path, backup_file)
        assert backup_file.exists()
        assert backup_file.with_suffix(".db.sha256").exists()
    finally:
        engine1.dispose()

    # Simulate catastrophic DB deletion (including WAL/SHM sidecars)
    for sidecar in [db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")]:
        if sidecar.exists():
            sidecar.unlink()
    assert not db_path.exists()

    # Restore and verify data integrity
    restore_sqlite(backup_file, db_path)
    assert db_path.exists()

    engine2 = _bind_test_db(db_path)
    try:
        restored_client = TestClient(app)
        assert (
            restored_client.post(
                "/auth/login",
                json={"email": "backup@shop.com", "password": "password123"},
            ).status_code
            == 200
        )
        products = restored_client.get("/products/").json()
        assert len(products) == 1 and products[0]["stock_quantity"] == 45
        sales = restored_client.get("/sales/").json()
        assert len(sales) == 1 and sales[0]["invoice_number"] == "INV-000001"
    finally:
        engine2.dispose()
