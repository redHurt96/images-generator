# images-generator

Internal HTTP API for image generation. Calls into a ComfyUI worker on RunPod
Serverless, persists job state in Postgres, stores outputs in S3 / MinIO, and
returns signed URLs.

The whole point of running our own service is to skip the prompt-content
restrictions that public APIs impose (trademarks, NSFW). Generation is async:
`POST /generate` returns a `job_id`, callers poll `GET /jobs/{id}` (or receive
an HMAC-signed webhook).

## Quickstart

```sh
cp .env.example .env       # set API_KEY, RUNPOD_*, etc.
make up                    # api + postgres + minio
curl -fsS http://localhost:8000/healthz
```

Submit a job:

```sh
curl -X POST http://localhost:8000/generate \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"workflow":"flux_dev","prompt":"a red apple","width":512,"height":512,"steps":4}'
```

## API summary

| Method | Path                | Purpose                                                |
|--------|---------------------|--------------------------------------------------------|
| POST   | `/generate`         | submit a job; returns `job_id` (202)                   |
| GET    | `/jobs/{id}`        | poll status; lazy-refreshes from RunPod                |
| GET    | `/jobs`             | list with cursor pagination, optional `?status=`       |
| DELETE | `/jobs/{id}`        | best-effort cancel via RunPod                          |
| GET    | `/workflows`        | list registered workflow templates and their params    |
| GET    | `/healthz`          | liveness, no auth                                      |
| GET    | `/readyz`           | readiness: DB + S3 checks                              |

All non-health endpoints require `Authorization: Bearer $API_KEY`.

OpenAPI: `http://localhost:8000/docs`.

## Tests

```sh
uv sync
uv run pytest -q
```

## More

- [`docs/operations.md`](docs/operations.md) — deploy, add a workflow, rotate keys, runbook notes.
