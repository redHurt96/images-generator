from __future__ import annotations

import base64
import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import GenerateRequest, JobResponse, WebhookView
from app.core.errors import IdempotencyConflict, RunPodError
from app.core.ids import new_job_id
from app.db.models import Job
from app.db.types import TERMINAL_STATUSES, JobStatus, WebhookStatus
from app.services.runpod import RunPodClient, RunPodResult, map_runpod_status
from app.services.storage import S3Storage
from app.services.workflows import WorkflowRegistry


@dataclass
class CreateJobOutcome:
    job: Job
    created: bool  # False -> existing job returned via idempotency


def canonical_request_hash(req: GenerateRequest) -> str:
    payload = req.model_dump(mode="json", exclude={"idempotency_key", "metadata", "webhook_url"})
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _build_params(req: GenerateRequest) -> dict[str, Any]:
    params: dict[str, Any] = {}
    for k in ("negative_prompt", "width", "height", "steps", "cfg", "seed", "num_images"):
        v = getattr(req, k)
        if v is not None:
            params[k] = v
    return params


def _build_webhook_view(job: Job) -> WebhookView | None:
    if job.webhook_url is None:
        return None
    return WebhookView(
        status=job.webhook_status,
        attempts=job.webhook_attempts,
        delivered_at=job.webhook_delivered_at,
    )


def to_response(job: Job, image_urls: list[str] | None = None) -> JobResponse:
    return JobResponse(
        job_id=job.id,
        status=job.status,
        workflow=job.workflow_name,
        prompt=job.prompt,
        params=job.params or {},
        image_urls=image_urls if image_urls is not None else job.image_urls,
        error=job.error,
        runpod_id=job.runpod_id,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
        webhook=_build_webhook_view(job),
    )


class JobService:
    def __init__(
        self,
        session: AsyncSession,
        runpod: RunPodClient,
        storage: S3Storage,
        workflows: WorkflowRegistry,
    ):
        self._session = session
        self._runpod = runpod
        self._storage = storage
        self._workflows = workflows

    async def create(self, req: GenerateRequest) -> CreateJobOutcome:
        # Validates the workflow exists and renders it once (raises WorkflowNotFound if missing).
        wf = self._workflows.get(req.workflow)

        if req.idempotency_key:
            existing = await self._session.scalar(
                select(Job).where(Job.idempotency_key == req.idempotency_key)
            )
            if existing is not None:
                if existing.request_hash == canonical_request_hash(req):
                    return CreateJobOutcome(job=existing, created=False)
                raise IdempotencyConflict("idempotency_key reused with different parameters")

        params = _build_params(req)
        seed = params.get("seed")
        if seed is None:
            seed = secrets.randbits(63)
            params["seed"] = seed

        # Render with the resolved seed so the JSON we hand to RunPod is final.
        render_params = {"prompt": req.prompt, **params}
        if "num_images" in render_params:
            render_params["batch_size"] = render_params["num_images"]
        rendered = self._workflows.render(req.workflow, render_params)

        job = Job(
            id=new_job_id(),
            status=JobStatus.queued,
            workflow_name=req.workflow,
            prompt=req.prompt,
            params=params,
            webhook_url=str(req.webhook_url) if req.webhook_url else None,
            webhook_status=(
                WebhookStatus.pending if req.webhook_url else WebhookStatus.not_requested
            ),
            idempotency_key=req.idempotency_key,
            request_hash=canonical_request_hash(req) if req.idempotency_key else None,
            request_metadata=req.metadata,
        )
        self._session.add(job)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            # Race: another caller inserted the same idempotency_key in parallel.
            existing = await self._session.scalar(
                select(Job).where(Job.idempotency_key == req.idempotency_key)
            )
            if existing is not None:
                if existing.request_hash == canonical_request_hash(req):
                    return CreateJobOutcome(job=existing, created=False)
                raise IdempotencyConflict("idempotency_key reused with different parameters") from exc
            raise

        runpod_input = self._build_runpod_input(rendered, job_id=job.id, save_node=wf.save_image_node)
        try:
            result = await self._runpod.run(runpod_input)
        except RunPodError:
            job.status = JobStatus.failed
            job.error = "runpod_submission_failed"
            await self._session.commit()
            raise

        job.runpod_id = result.runpod_id
        job.status = map_runpod_status(result.status)
        await self._session.commit()
        return CreateJobOutcome(job=job, created=True)

    def _build_runpod_input(
        self, workflow: dict[str, Any], job_id: uuid.UUID, save_node: str | None
    ) -> dict[str, Any]:
        s = self._storage.settings
        payload: dict[str, Any] = {"workflow": workflow, "save_image_node": save_node}
        if s.s3_use_direct_upload:
            payload["s3"] = {
                "bucket": s.s3_bucket,
                "endpoint_url": s.s3_endpoint_url,
                "access_key_id": s.s3_access_key_id,
                "secret_access_key": s.s3_secret_access_key,
                "region": s.s3_region,
                "prefix": f"generated/{job_id}/",
                "force_path_style": s.s3_force_path_style,
            }
        return payload

    async def get(self, job_id: uuid.UUID) -> Job | None:
        return await self._session.scalar(select(Job).where(Job.id == job_id))

    def needs_refresh(self, job: Job) -> bool:
        if job.status in TERMINAL_STATUSES:
            return False
        if job.runpod_id is None:
            return False
        if job.last_refreshed_at is None:
            return True
        delta = datetime.now(timezone.utc) - job.last_refreshed_at
        return delta.total_seconds() > 2.0

    async def refresh_from_runpod(self, job: Job) -> Job:
        assert job.runpod_id is not None
        result = await self._runpod.status(job.runpod_id)
        await self._apply_runpod_result(job, result)
        return job

    async def _apply_runpod_result(self, job: Job, result: RunPodResult) -> None:
        new_status = map_runpod_status(result.status)
        job.last_refreshed_at = datetime.now(timezone.utc)

        if new_status == JobStatus.succeeded:
            keys, urls = await self._handle_completion_output(job, result.output or {})
            job.status = JobStatus.succeeded
            job.image_keys = keys
            job.image_urls = urls
            job.completed_at = datetime.now(timezone.utc)
        elif new_status in (JobStatus.failed, JobStatus.cancelled):
            job.status = new_status
            job.error = result.error or result.status
            job.completed_at = datetime.now(timezone.utc)
        else:
            job.status = new_status

        if (
            job.webhook_url is not None
            and job.status in TERMINAL_STATUSES
            and job.webhook_status == WebhookStatus.pending
            and job.webhook_next_attempt_at is None
        ):
            job.webhook_next_attempt_at = datetime.now(timezone.utc)

        await self._session.commit()

    async def _handle_completion_output(
        self, job: Job, output: dict[str, Any]
    ) -> tuple[list[str], list[str]]:
        """Extract image keys+urls from RunPod output, uploading base64 fallback if needed."""
        images = output.get("images")
        if not isinstance(images, list) or not images:
            raise RunPodError(f"job {job.id}: RunPod returned no images")

        keys: list[str] = []
        for index, img in enumerate(images):
            if not isinstance(img, dict):
                continue

            url_or_key = img.get("url") or img.get("s3_url") or img.get("key")
            if isinstance(url_or_key, str) and url_or_key:
                key = self._storage.parse_key_from_url(url_or_key) or url_or_key.lstrip("/")
                keys.append(key)
                continue

            b64 = img.get("image") or img.get("base64") or img.get("data")
            if isinstance(b64, str) and b64:
                key = f"generated/{job.id}/{index}.png"
                await self._storage.put_bytes(key, base64.b64decode(b64), content_type="image/png")
                keys.append(key)

        if not keys:
            raise RunPodError(f"job {job.id}: could not extract images from RunPod output")

        urls = [self._storage.presign_get(k) for k in keys]
        return keys, urls

    async def resign_urls(self, job: Job) -> list[str] | None:
        if not job.image_keys:
            return job.image_urls
        return [self._storage.presign_get(k) for k in job.image_keys]

    async def cancel(self, job: Job) -> Job:
        if job.status in TERMINAL_STATUSES:
            return job
        if job.runpod_id:
            confirmed = await self._runpod.cancel(job.runpod_id)
            if confirmed:
                job.status = JobStatus.cancelled
                job.completed_at = datetime.now(timezone.utc)
                await self._session.commit()
        return job
