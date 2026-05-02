#!/usr/bin/env bash
# End-to-end smoke against the local stack with a stubbed RunPod endpoint.
# Requires: docker compose stack up, jq, curl. Bucket already created by minio-init.
set -euo pipefail

API="${API:-http://localhost:8000}"
API_KEY="${API_KEY:-$(grep '^API_KEY=' .env | cut -d= -f2-)}"

if [[ -z "${API_KEY}" || "${API_KEY}" == "change-me-to-a-long-random-string" ]]; then
  echo "set API_KEY in .env first" >&2
  exit 2
fi

echo "==> healthz"
curl -fsS "${API}/healthz" | jq .

echo "==> readyz"
curl -fsS "${API}/readyz" | jq .

echo "==> POST /generate"
JOB_ID=$(curl -fsS -X POST "${API}/generate" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"workflow":"flux_dev","prompt":"a red apple on a table","width":512,"height":512,"steps":4,"seed":42}' \
  | jq -r '.job_id')

echo "job_id: ${JOB_ID}"

echo "==> polling /jobs/${JOB_ID}"
for i in 1 2 3 4 5 6 7 8 9 10; do
  RESP=$(curl -fsS "${API}/jobs/${JOB_ID}" -H "Authorization: Bearer ${API_KEY}")
  STATUS=$(echo "$RESP" | jq -r '.status')
  echo "[$i] status=${STATUS}"
  if [[ "${STATUS}" == "succeeded" ]]; then
    URL=$(echo "$RESP" | jq -r '.image_urls[0]')
    echo "image: ${URL}"
    OUT=/tmp/smoke_out.png
    curl -fsS -o "${OUT}" "${URL}"
    file "${OUT}"
    exit 0
  fi
  if [[ "${STATUS}" == "failed" || "${STATUS}" == "cancelled" ]]; then
    echo "$RESP" | jq .
    exit 1
  fi
  sleep 3
done

echo "timed out waiting for completion" >&2
exit 1
