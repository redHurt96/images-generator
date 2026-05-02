from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings
from app.core.errors import RunPodError
from app.db.types import JobStatus


@dataclass
class RunPodResult:
    runpod_id: str
    status: str
    output: dict[str, Any] | None
    error: str | None
    raw: dict[str, Any]


# RunPod statuses: IN_QUEUE, IN_PROGRESS, COMPLETED, FAILED, CANCELLED, TIMED_OUT
_RUNPOD_TO_JOB: dict[str, JobStatus] = {
    "IN_QUEUE": JobStatus.queued,
    "IN_PROGRESS": JobStatus.running,
    "COMPLETED": JobStatus.succeeded,
    "FAILED": JobStatus.failed,
    "CANCELLED": JobStatus.cancelled,
    "TIMED_OUT": JobStatus.failed,
}


def map_runpod_status(s: str) -> JobStatus:
    return _RUNPOD_TO_JOB.get(s.upper(), JobStatus.running)


class RunPodClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None):
        self._settings = settings
        self._http = http or httpx.AsyncClient(timeout=30.0)
        self._owned_http = http is None

    async def aclose(self) -> None:
        if self._owned_http:
            await self._http.aclose()

    @property
    def _base(self) -> str:
        return f"{self._settings.runpod_base_url}/{self._settings.runpod_endpoint_id}"

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._settings.runpod_api_key}",
            "Content-Type": "application/json",
        }

    async def run(self, input_payload: dict[str, Any]) -> RunPodResult:
        url = f"{self._base}/run"
        try:
            r = await self._http.post(url, json={"input": input_payload}, headers=self._headers)
        except httpx.HTTPError as exc:
            raise RunPodError(f"RunPod /run network error: {exc}") from exc
        if r.status_code >= 400:
            raise RunPodError(f"RunPod /run failed: {r.status_code} {r.text[:500]}")
        data = r.json()
        return RunPodResult(
            runpod_id=str(data.get("id") or ""),
            status=str(data.get("status") or "IN_QUEUE"),
            output=data.get("output") if isinstance(data.get("output"), dict) else None,
            error=None,
            raw=data,
        )

    async def status(self, runpod_id: str) -> RunPodResult:
        url = f"{self._base}/status/{runpod_id}"
        try:
            r = await self._http.get(url, headers=self._headers)
        except httpx.HTTPError as exc:
            raise RunPodError(f"RunPod /status network error: {exc}") from exc
        if r.status_code >= 400:
            raise RunPodError(f"RunPod /status failed: {r.status_code} {r.text[:500]}")
        data = r.json()
        return RunPodResult(
            runpod_id=runpod_id,
            status=str(data.get("status") or "IN_PROGRESS"),
            output=data.get("output") if isinstance(data.get("output"), dict) else None,
            error=str(data["error"]) if data.get("error") else None,
            raw=data,
        )

    async def cancel(self, runpod_id: str) -> bool:
        url = f"{self._base}/cancel/{runpod_id}"
        try:
            r = await self._http.post(url, headers=self._headers)
        except httpx.HTTPError as exc:
            raise RunPodError(f"RunPod /cancel network error: {exc}") from exc
        return 200 <= r.status_code < 300

    async def health(self) -> dict[str, Any]:
        url = f"{self._base}/health"
        try:
            r = await self._http.get(url, headers=self._headers)
        except httpx.HTTPError as exc:
            raise RunPodError(f"RunPod /health network error: {exc}") from exc
        if r.status_code >= 400:
            raise RunPodError(f"RunPod /health failed: {r.status_code}")
        data = r.json()
        return data if isinstance(data, dict) else {"raw": data}
