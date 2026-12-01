"""Engine, session factory (Unit of Work: moi request / moi tool call mot session) va migration Alembic.

Khoi dong app -> run_migrations(): `alembic upgrade head` ngay trong tien trinh (khoa advisory de nhieu replica
khong chay chong nhau). DB cu (tao bang create_all truoc khi co Alembic, chua co bang alembic_version) duoc
nhan dien va "stamp" revision baseline roi moi upgrade -> khong tao lai bang, khong mat du lieu.
"""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import Base

log = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]
BASELINE_REVISION = "0001_baseline"
# Bang co trong DB tao bang create_all truoc Alembic (= noi dung revision baseline)
# (cac bang cu cua tinh nang chat / MCP / agent da go khoi model: revision baseline van tao, app khong dung nua)
BASELINE_TABLES = ("users", "households", "revenue_entries", "expense_entries", "tax_forms", "legal_documents")
# Cac ALTER tung chay luc khoi dong (truoc Alembic): ap lai cho DB cu truoc khi stamp baseline
LEGACY_PATCHES = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS role varchar(10) NOT NULL DEFAULT 'user'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true",
)
_MIGRATION_LOCK = 7_210_001  # pg_advisory_xact_lock key


def create_engine(url: str) -> AsyncEngine:
    return create_async_engine(url, pool_pre_ping=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def alembic_config():
    from alembic.config import Config
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


def is_legacy_schema(tables: set[str]) -> bool:
    """DB do create_all tao (co bang nghiep vu) nhung chua tung chay Alembic."""
    return "alembic_version" not in tables and "users" in tables


def _upgrade(connection: Connection) -> None:
    from alembic import command
    connection.exec_driver_sql(f"SELECT pg_advisory_xact_lock({_MIGRATION_LOCK})")
    cfg = alembic_config()
    cfg.attributes["connection"] = connection  # env.py dung lai connection nay (khong tao engine moi)
    if is_legacy_schema(set(inspect(connection).get_table_names())):
        log.warning("DB tạo trước Alembic: bổ sung bảng/cột còn thiếu rồi stamp %s.", BASELINE_REVISION)
        Base.metadata.create_all(connection, tables=[Base.metadata.tables[t] for t in BASELINE_TABLES], checkfirst=True)
        for stmt in LEGACY_PATCHES:
            connection.exec_driver_sql(stmt)
        command.stamp(cfg, BASELINE_REVISION)
    command.upgrade(cfg, "head")
    # Luoi an toan khi dang phat trien: model moi chua co revision -> tao tam + canh bao (hay them migration!)
    existing = set(inspect(connection).get_table_names())
    missing = [t for t in Base.metadata.sorted_tables if t.name not in existing]
    if missing:
        log.warning("Bảng chưa có migration Alembic: %s. Tạo tạm bằng create_all; hãy thêm revision "
                    "(alembic revision --autogenerate).", [t.name for t in missing])
        Base.metadata.create_all(connection, tables=missing, checkfirst=True)


async def run_migrations(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(_upgrade)


async def create_tables(engine: AsyncEngine) -> None:
    """Giu ten cu cho container.build_container(): nay chay Alembic thay cho create_all + SCHEMA_PATCHES."""
    from app.core.config import get_settings
    if get_settings().db_migrate_on_startup:
        await run_migrations(engine)


@asynccontextmanager
async def unit_of_work(factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
