from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

import httpx
from fastapi import FastAPI

from app.api.routes import generate, health, jobs, workflows
from app.core.config import get_settings
from app.core.errors import install_exception_handlers
from app.core.logging import configure_logging
from app.db.session import dispose_engine, get_sessionmaker
from app.services.runpod import RunPodClient
from app.services.storage import S3Storage
from app.services.webhooks import WebhookDispatcher
from app.services.workflows import WorkflowRegistry
from app.workers.scheduler import build_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)

    app.state.settings = settings
    app.state.storage = S3Storage(settings)
    app.state.workflows = WorkflowRegistry(Path(settings.workflows_dir))
    app.state.http_client = httpx.AsyncClient(timeout=30.0)
    app.state.runpod = RunPodClient(settings, http=app.state.http_client)
    app.state.webhooks = WebhookDispatcher(settings, http=app.state.http_client)
    app.state.sessionmaker = get_sessionmaker()

    scheduler = build_scheduler(
        sessionmaker=app.state.sessionmaker,
        runpod=app.state.runpod,
        storage=app.state.storage,
        workflows=app.state.workflows,
        webhooks=app.state.webhooks,
        settings=settings,
    )
    scheduler.start()
    app.state.scheduler = scheduler

    try:
        yield
    finally:
        scheduler.shutdown(wait=False)
        await app.state.http_client.aclose()
        await dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(
        title="images-generator",
        description="Internal HTTP API for image generation via ComfyUI on RunPod Serverless.",
        version="0.1.0",
        lifespan=lifespan,
    )
    install_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(workflows.router)
    app.include_router(generate.router)
    app.include_router(jobs.router)
    return app


app = create_app()
