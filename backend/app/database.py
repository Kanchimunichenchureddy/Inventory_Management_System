import os
from collections.abc import Generator
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

load_dotenv()


def _resolve_database_url() -> str:
    """Resolve DATABASE_URL from env, or build a MySQL URL from DB_* fields, falling back to SQLite."""
    explicit_url = os.getenv("DATABASE_URL", "").strip()
    if explicit_url:
        return explicit_url

    db_host = os.getenv("DB_HOST", "").strip()
    db_name = os.getenv("DB_NAME", "").strip()
    if db_host and db_name:
        db_port = os.getenv("DB_PORT", "3306").strip() or "3306"
        db_user = quote_plus(os.getenv("DB_USER", "root").strip() or "root")
        db_password = quote_plus(os.getenv("DB_PASSWORD", ""))
        return f"mysql+pymysql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}?charset=utf8mb4"

    return "sqlite:///./grocery_ai.db"


DATABASE_URL = _resolve_database_url()
IS_SQLITE = DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
else:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=int(os.getenv("DB_POOL_RECYCLE_SECONDS", "3600")),
        pool_size=int(os.getenv("DB_POOL_SIZE", "10")),
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Shared SQLAlchemy 2.0 declarative base for all database models."""


def ensure_schema_columns() -> None:
    """Apply lightweight idempotent column additions on existing local databases."""
    inspector = inspect(engine)
    if "products" in inspector.get_table_names():
        cols = {col["name"] for col in inspector.get_columns("products")}
        if "is_pending_receipt" not in cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE products ADD COLUMN is_pending_receipt BOOLEAN NOT NULL DEFAULT 0"
                    )
                )


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session and ensure it closes after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
