from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.db.models import Job
from app.db.types import JobStatus, WebhookStatus
from app.services.jobs import JobService
from app.services.runpod import RunPodClient
from app.services.storage import S3Storage
from app.services.webhooks import WebhookDispatcher
from app.services.workflows import WorkflowRegistry

logger = logging.getLogger(__name__)

ADVISORY_LOCK_KEY = 0x49475F52454341  # ASCII "IG_RECA"
SUBMISSION_LOSS_TIMEOUT_SECONDS = 60
PER_TICK_CONCURRENCY = 20


async def reconcile_tick(
    sessionmaker: async_sessionmaker,
    runpod: RunPodClient,
    storage: S3Storage,
    workflows: WorkflowRegistry,
    webhooks: WebhookDispatcher,
    settings: Settings,
) -> None:
    async with sessionmaker() as session:
        got = (
            await session.execute(
                text("SELECT pg_try_advisory_lock(:k)"), {"k": ADVISORY_LOCK_KEY}
            )
        ).scalar()
        if not got:
            return

        try:
            await _sweep_submission_lost(session)
            await _sweep_in_flight(session, runpod, storage, workflows, settings)
            await _sweep_pending_webhooks(session, webhooks, settings)
        finally:
            await session.execute(
                text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_LOCK_KEY}
            )


async def _sweep_submission_lost(session) -> None:  # type: ignore[no-untyped-def]
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=SUBMISSION_LOSS_TIMEOUT_SECONDS)
    rows = (
        await session.scalars(
            select(Job).where(
                Job.status == JobStatus.queued,
                Job.runpod_id.is_(None),
                Job.created_at < cutoff,
            )
        )
    ).all()
    for job in rows:
        job.status = JobStatus.failed
        job.error = "submission_lost"
        job.completed_at = datetime.now(timezone.utc)
    if rows:
        await session.commit()


async def _sweep_in_flight(
    session,  # type: ignore[no-untyped-def]
    runpod: RunPodClient,
    storage: S3Storage,
    workflows: WorkflowRegistry,
    settings: Settings,
) -> None:
    lookback = datetime.now(timezone.utc) - timedelta(hours=settings.reconcile_lookback_hours)
    rows = (
        await session.scalars(
            select(Job)
            .where(
                Job.status.in_([JobStatus.queued, JobStatus.running]),
                Job.runpod_id.is_not(None),
                Job.created_at > lookback,
            )
            .limit(200)
        )
    ).all()

    if not rows:
        return

    sem = asyncio.Semaphore(PER_TICK_CONCURRENCY)
    svc = JobService(session, runpod, storage, workflows)

    async def refresh_one(job: Job) -> None:
        async with sem:
            try:
                await svc.refresh_from_runpod(job)
            except Exception as exc:  # noqa: BLE001
                logger.warning("reconcile refresh failed for job %s: %s", job.id, exc)

    await asyncio.gather(*(refresh_one(j) for j in rows), return_exceptions=True)


async def _sweep_pending_webhooks(
    session,  # type: ignore[no-untyped-def]
    webhooks: WebhookDispatcher,
    settings: Settings,
) -> None:
    now = datetime.now(timezone.utc)
    rows = (
        await session.scalars(
            select(Job)
            .where(
                Job.webhook_status == WebhookStatus.pending,
                Job.webhook_next_attempt_at.is_not(None),
                Job.webhook_next_attempt_at <= now,
                Job.status.in_([JobStatus.succeeded, JobStatus.failed, JobStatus.cancelled]),
            )
            .limit(100)
        )
    ).all()
    if not rows:
        return
    for job in rows:
        try:
            await webhooks.deliver(session, job)
        except Exception as exc:  # noqa: BLE001
            logger.warning("webhook delivery error for job %s: %s", job.id, exc)
    await session.commit()
