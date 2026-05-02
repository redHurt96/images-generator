# Operations Guide

## Local development

```sh
cp .env.example .env
# generate a strong API_KEY and WEBHOOK_SECRET, fill RUNPOD_* if you want real generation
make up
curl -fsS http://localhost:8000/healthz
```

For end-to-end smoke without spending RunPod credit, point `RUNPOD_BASE_URL` at the local stub:

```sh
# in another terminal:
uv run python -m tests.runpod_stub
# in .env:
RUNPOD_BASE_URL=http://host.docker.internal:7000/v2
RUNPOD_ENDPOINT_ID=stub

# upload a fixture PNG to MinIO so the stub can return a real signed URL
mc alias set local http://localhost:9000 minioadmin minioadmin
mc cp some-image.png local/images/fixtures/sample.png

./scripts/smoke.sh
```

## Production deploy

```sh
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

In prod, set:

- `S3_ENDPOINT_URL=` (empty) and `S3_FORCE_PATH_STYLE=false` for AWS S3
- `RUNPOD_API_KEY`, `RUNPOD_ENDPOINT_ID` for your real serverless endpoint
- `DATABASE_URL` to a managed Postgres
- `API_KEY` and `WEBHOOK_SECRET` to long random strings

Migrations run automatically at container start (`alembic upgrade head` in `entrypoint.sh`). To skip them and run by hand: `RUN_MIGRATIONS=false`.

## Adding a workflow

1. In ComfyUI, build the workflow you want, then `Save (API Format)` — this exports the dict-of-nodes JSON we need.
2. Drop the file at `workflows/<name>.json`.
3. Create `workflows/<name>.meta.json` next to it. Map every parameter you want callers to set to the corresponding `(node_id, field)` in the workflow:
   ```json
   {
     "param_map": {
       "prompt":     {"node": "6", "field": "text"},
       "seed":       {"node": "25", "field": "noise_seed"}
     },
     "save_image_node": "9",
     "defaults": {"steps": 20, "cfg": 3.5, "width": 1024, "height": 1024}
   }
   ```
4. Restart the API container. On startup the registry validates that every `param_map` node id exists in the template — if not, the service fails fast with the offending workflow name.
5. Verify with `curl -H "Authorization: Bearer $API_KEY" http://localhost:8000/workflows`.

## Rotating `API_KEY`

The single-key model means rotation is a redeploy. To do it without downtime, accept multiple keys temporarily by using a comma-separated value in `API_KEY` (requires a small change in `app/core/auth.py` — listed as v2 work). Until then:

1. Generate the new key.
2. Roll callers over to it (or send them both for a window).
3. Update `API_KEY` in `.env` / secrets manager.
4. `docker compose up -d` to restart the API.

## Rotating `WEBHOOK_SECRET`

Rotate atomically: a webhook receiver should accept either the old or the new secret for a transition window. The HMAC is in `X-Signature: sha256=<hex>`. After all callers verify the new secret, drop the old one.

## Re-fetching expired image URLs

Signed URLs default to 15 minutes (`S3_SIGNED_URL_TTL_SECONDS`). Repeating `GET /jobs/{id}` always returns freshly-signed URLs derived from `image_keys` in the DB — no need to regenerate jobs.

## Risks and runbook notes

- **RunPod cold starts:** a Flux dev request after idle can take 60-90 seconds. Set `min_workers=1` on the endpoint config if latency matters; this costs idle GPU but eliminates cold start.
- **Submission lost:** if the API crashes between INSERT and `runpod.run()` returning, the row sits as `queued` with `runpod_id IS NULL`. The reconciler marks it `failed` with `error="submission_lost"` after 60 seconds. Callers must retry.
- **Webhook receiver hostile/slow:** 10s timeout, exponential backoff capped at 5 minutes between attempts, 6 attempts total before the job is marked `webhook_status='exhausted'`. The job state itself is not affected by webhook outcome.
- **Sweeper hung:** each tick is wrapped in `asyncio.wait_for(timeout=interval*5)`. A timed-out tick releases the advisory lock so a healthy replica picks up.

## Non-goals (v2 candidates)

- Per-caller API keys with quotas.
- SSE/WebSocket progress streaming.
- img2img / ControlNet / runtime LoRA selection.
- Admin endpoints (rerun failed jobs, bulk re-sign URLs).
- Prometheus + OpenTelemetry instrumentation.
