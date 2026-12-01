"""Alembic env (async, psycopg 3). URL lay tu Settings; target_metadata = Base.metadata.

Hai che do:
  * CLI (`alembic upgrade head`): tu tao async engine tu settings.sqlalchemy_url.
  * Trong app (app.db.session.run_migrations): dung lai connection truyen qua config.attributes["connection"].
"""
import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.db.models import Base

config = context.config
target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    return not (type_ == "table" and reflected and compare_to is None)


def _configure(**kw) -> None:
    context.configure(target_metadata=target_metadata, include_object=include_object, compare_type=True, **kw)


def run_offline() -> None:
    _configure(url=get_settings().sqlalchemy_url, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_async() -> None:
    engine = create_async_engine(get_settings().sqlalchemy_url, poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
        await connection.commit()
    await engine.dispose()


if context.is_offline_mode():
    run_offline()
elif (conn := config.attributes.get("connection")) is not None:
    do_run_migrations(conn)
else:
    if config.config_file_name:
        fileConfig(config.config_file_name)
    asyncio.run(run_async())
