from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import Job
from app.db.types import WebhookStatus

logger = logging.getLogger(__name__)


def _backoff_seconds(attempts: int) -> int:
    return min(300, max(2, 2**attempts))


def _payload(job: Job, image_urls: list[str] | None) -> dict[str, Any]:
    return {
        "job_id": str(job.id),
        "status": job.status.value,
        "workflow": job.workflow_name,
        "prompt": job.prompt,
        "params": job.params or {},
        "image_urls": image_urls,
        "error": job.error,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


def sign(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


class WebhookDispatcher:
    def __init__(self, settings: Settings, http: httpx.AsyncClient):
        self._settings = settings
        self._http = http

    async def deliver(self, session: AsyncSession, job: Job, image_urls: list[str] | None = None) -> None:
        if job.webhook_url is None:
            return
        if job.webhook_status in (WebhookStatus.delivered, WebhookStatus.exhausted):
            return

        body = json.dumps(
            _payload(job, image_urls if image_urls is not None else job.image_urls),
            separators=(",", ":"),
        ).encode()
        headers = {
            "Content-Type": "application/json",
            "X-Job-Id": str(job.id),
            "X-Signature": sign(self._settings.webhook_secret, body),
        }

        ok = False
        try:
            r = await self._http.post(job.webhook_url, content=body, headers=headers, timeout=10.0)
            ok = 200 <= r.status_code < 300
        except httpx.HTTPError as exc:
            logger.warning("webhook delivery to %s failed: %s", job.webhook_url, exc)

        job.webhook_attempts = (job.webhook_attempts or 0) + 1
        if ok:
            job.webhook_status = WebhookStatus.delivered
            job.webhook_delivered_at = datetime.now(timezone.utc)
            job.webhook_next_attempt_at = None
        elif job.webhook_attempts >= self._settings.webhook_max_attempts:
            job.webhook_status = WebhookStatus.exhausted
            job.webhook_next_attempt_at = None
        else:
            job.webhook_next_attempt_at = datetime.now(timezone.utc) + timedelta(
                seconds=_backoff_seconds(job.webhook_attempts)
            )
        await session.commit()
