#!/usr/bin/env bash
# Render start command: update the database tables, refresh the demo account,
# then run the background worker and the API side by side. If either one stops,
# the script exits so that Render restarts both.
set -euo pipefail
cd "$(dirname "$0")"

alembic upgrade head
python -m scripts.seed_demo || echo "Demo account could not be refreshed; starting without it." >&2

python -m scripts.run_worker &
WORKER_PID=$!

uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" &
WEB_PID=$!

trap 'kill -TERM "$WORKER_PID" "$WEB_PID" 2>/dev/null || true; wait' TERM INT

wait -n "$WORKER_PID" "$WEB_PID" || true
echo "A process stopped; exiting so Render restarts the service." >&2
kill -TERM "$WORKER_PID" "$WEB_PID" 2>/dev/null || true
wait || true
exit 1
