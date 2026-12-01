"""Diem vao ung dung: FastAPI (REST)."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.routes import admin, admin_quality, auth, household, legal
from app.container import build_container, get_container
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.ratelimit import register_rate_limit_handler
from app.jobs.handlers import HANDLERS
from app.jobs.worker import JobWorker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    container = await build_container()  # chay `alembic upgrade head` truoc (app.db.session.run_migrations)
    s = container.settings
    worker = JobWorker(container, HANDLERS, concurrency=s.job_workers, poll_seconds=s.job_poll_seconds,
                       stale_seconds=s.job_stale_seconds, heartbeat_seconds=s.job_heartbeat_seconds)
    worker.start()  # job nen ben vung (pipeline upload): tra job mat heartbeat ve hang doi roi xu ly tiep
    app.state.job_worker = worker
    try:
        yield
    finally:
        await worker.stop()
        await container.aclose()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="TaxMate HKD API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_methods=["*"], allow_headers=["*"])
    register_error_handlers(app)
    register_rate_limit_handler(app)
    for r in (auth.router, household.router, legal.router, legal.public_router, admin.router, admin_quality.router):
        app.include_router(r)

    @app.get("/health", tags=["ops"])
    async def health():
        return {"status": "ok"}

    @app.get("/ready", tags=["ops"])
    async def ready():
        c = get_container()
        async with c.engine.connect() as conn:
            await conn.execute(text("select 1"))
        await c.retriever.q.get_collections()
        return {"status": "ready"}

    return app


app = create_app()
