"""Local RunPod stub for smoke and integration tests.

Run: python -m tests.runpod_stub  (listens on :7000)

Endpoints mimic RunPod Serverless paths:
  POST /v2/{endpoint}/run        -> {id, status: IN_QUEUE}
  GET  /v2/{endpoint}/status/{id}-> first call IN_PROGRESS, second COMPLETED
                                    with a fixture S3 key in output.images[0].url

Set RUNPOD_BASE_URL=http://localhost:7000/v2 to point the API at this stub.
"""
from __future__ import annotations

import os
import uuid
from collections import defaultdict

from aiohttp import web

PORT = int(os.environ.get("STUB_PORT", "7000"))
ENDPOINT_ID = os.environ.get("RUNPOD_ENDPOINT_ID", "stub")
FIXTURE_KEY = os.environ.get("STUB_FIXTURE_KEY", "fixtures/sample.png")
BUCKET = os.environ.get("S3_BUCKET", "images")
S3_BASE = os.environ.get("S3_PUBLIC_URL", "http://localhost:9000")

call_count: dict[str, int] = defaultdict(int)


async def run(request: web.Request) -> web.Response:
    rid = f"stub-{uuid.uuid4().hex[:8]}"
    return web.json_response({"id": rid, "status": "IN_QUEUE"})


async def status(request: web.Request) -> web.Response:
    rid = request.match_info["rid"]
    call_count[rid] += 1
    if call_count[rid] == 1:
        return web.json_response({"id": rid, "status": "IN_PROGRESS"})
    return web.json_response(
        {
            "id": rid,
            "status": "COMPLETED",
            "output": {"images": [{"url": f"{S3_BASE}/{BUCKET}/{FIXTURE_KEY}"}]},
        }
    )


async def cancel(request: web.Request) -> web.Response:
    return web.json_response({"status": "CANCELLED"})


async def health(request: web.Request) -> web.Response:
    return web.json_response({"workers": {"ready": 1}})


def build_app() -> web.Application:
    app = web.Application()
    app.router.add_post(f"/v2/{ENDPOINT_ID}/run", run)
    app.router.add_get(f"/v2/{ENDPOINT_ID}/status/{{rid}}", status)
    app.router.add_post(f"/v2/{ENDPOINT_ID}/cancel/{{rid}}", cancel)
    app.router.add_get(f"/v2/{ENDPOINT_ID}/health", health)
    return app


if __name__ == "__main__":
    web.run_app(build_app(), host="0.0.0.0", port=PORT)
