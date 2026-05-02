from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.db.types import JobStatus, WebhookStatus


class GenerateRequest(BaseModel):
    workflow: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1, max_length=4000)
    negative_prompt: str | None = Field(default=None, max_length=4000)

    width: int | None = Field(default=None, ge=256, le=2048, multiple_of=8)
    height: int | None = Field(default=None, ge=256, le=2048, multiple_of=8)
    steps: int | None = Field(default=None, ge=1, le=100)
    cfg: float | None = Field(default=None, ge=0.0, le=20.0)
    seed: int | None = Field(default=None, ge=0)
    num_images: int = Field(default=1, ge=1, le=4)

    webhook_url: HttpUrl | None = None
    metadata: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class WebhookView(BaseModel):
    status: WebhookStatus
    attempts: int
    delivered_at: datetime | None = None


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    status: JobStatus
    workflow: str
    prompt: str
    params: dict[str, Any]
    image_urls: list[str] | None = None
    error: str | None = None
    runpod_id: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    webhook: WebhookView | None = None


class JobAcceptedResponse(BaseModel):
    job_id: uuid.UUID
    status: JobStatus
    created_at: datetime


class JobListResponse(BaseModel):
    items: list[JobResponse]
    next_cursor: str | None = None
