from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.services.runpod import RunPodClient
from app.services.storage import S3Storage
from app.services.webhooks import WebhookDispatcher
from app.services.workflows import WorkflowRegistry
from app.workers.reconcile import reconcile_tick

logger = logging.getLogger(__name__)


def build_scheduler(
    sessionmaker: async_sessionmaker,
    runpod: RunPodClient,
    storage: S3Storage,
    workflows: WorkflowRegistry,
    webhooks: WebhookDispatcher,
    settings: Settings,
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    interval = max(1, settings.reconcile_interval_seconds)
    timeout = interval * 5

    async def tick() -> None:
        try:
            await asyncio.wait_for(
                reconcile_tick(sessionmaker, runpod, storage, workflows, webhooks, settings),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            logger.warning("reconcile tick timed out after %ds", timeout)
        except Exception as exc:  # noqa: BLE001
            logger.exception("reconcile tick failed: %s", exc)

    scheduler.add_job(
        tick,
        trigger=IntervalTrigger(seconds=interval),
        id="reconcile",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    return scheduler
