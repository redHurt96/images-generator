from __future__ import annotations

import base64
import binascii
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import db_session, get_runpod, get_storage, get_workflows
from app.api.schemas import JobListResponse, JobResponse
from app.core.auth import require_api_key
from app.db.models import Job
from app.db.types import JobStatus
from app.services.jobs import JobService, to_response
from app.services.runpod import RunPodClient
from app.services.storage import S3Storage
from app.services.workflows import WorkflowRegistry

router = APIRouter(tags=["jobs"], dependencies=[Depends(require_api_key)])


def _service(
    session: AsyncSession, runpod: RunPodClient, storage: S3Storage, workflows: WorkflowRegistry
) -> JobService:
    return JobService(session, runpod, storage, workflows)


@router.get("/jobs/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: uuid.UUID,
    session: AsyncSession = Depends(db_session),
    runpod: RunPodClient = Depends(get_runpod),
    storage: S3Storage = Depends(get_storage),
    workflows: WorkflowRegistry = Depends(get_workflows),
) -> JobResponse:
    svc = _service(session, runpod, storage, workflows)
    job = await svc.get(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found")
    if svc.needs_refresh(job):
        await svc.refresh_from_runpod(job)
    image_urls = await svc.resign_urls(job)
    return to_response(job, image_urls=image_urls)


def _encode_cursor(created_at: datetime, job_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}|{job_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    pad = "=" * (-len(cursor) % 4)
    raw = base64.urlsafe_b64decode(cursor + pad).decode()
    ts, jid = raw.split("|", 1)
    return datetime.fromisoformat(ts), uuid.UUID(jid)


@router.get("/jobs", response_model=JobListResponse)
async def list_jobs(
    session: AsyncSession = Depends(db_session),
    runpod: RunPodClient = Depends(get_runpod),
    storage: S3Storage = Depends(get_storage),
    workflows: WorkflowRegistry = Depends(get_workflows),
    status_filter: JobStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = None,
) -> JobListResponse:
    svc = _service(session, runpod, storage, workflows)
    stmt = select(Job).order_by(Job.created_at.desc(), Job.id.desc()).limit(limit + 1)
    if status_filter is not None:
        stmt = stmt.where(Job.status == status_filter)
    if cursor:
        try:
            ts, jid = _decode_cursor(cursor)
        except (ValueError, binascii.Error) as exc:
            raise HTTPException(status_code=400, detail="invalid cursor") from exc
        stmt = stmt.where(tuple_(Job.created_at, Job.id) < tuple_(ts, jid))

    rows = (await session.scalars(stmt)).all()
    has_more = len(rows) > limit
    page = list(rows[:limit])

    items = [to_response(job, image_urls=await svc.resign_urls(job)) for job in page]
    next_cursor = None
    if has_more and page:
        last = page[-1]
        next_cursor = _encode_cursor(last.created_at, last.id)
    return JobListResponse(items=items, next_cursor=next_cursor)


@router.delete("/jobs/{job_id}", response_model=JobResponse)
async def cancel_job(
    job_id: uuid.UUID,
    session: AsyncSession = Depends(db_session),
    runpod: RunPodClient = Depends(get_runpod),
    storage: S3Storage = Depends(get_storage),
    workflows: WorkflowRegistry = Depends(get_workflows),
) -> JobResponse:
    svc = _service(session, runpod, storage, workflows)
    job = await svc.get(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found")
    if job.status in (JobStatus.succeeded, JobStatus.failed, JobStatus.cancelled):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"job is already in terminal status: {job.status.value}",
        )
    await svc.cancel(job)
    return to_response(job, image_urls=await svc.resign_urls(job))
