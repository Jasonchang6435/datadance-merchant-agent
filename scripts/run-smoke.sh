#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-artifacts}"
mkdir -p "$out"
api_port="${API_PORT:-8000}"
web_port="${WEB_PORT:-3000}"
python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port "$api_port" >"$out/api.log" 2>&1 &
api_pid=$!
MERCHANT_API_ORIGIN="http://127.0.0.1:$api_port" NEXT_TELEMETRY_DISABLED=1 node web/node_modules/next/dist/bin/next start web --hostname 127.0.0.1 --port "$web_port" >"$out/web.log" 2>&1 &
web_pid=$!
trap 'kill "$api_pid" "$web_pid" 2>/dev/null || true; wait "$api_pid" "$web_pid" 2>/dev/null || true' EXIT
python scripts/smoke.py "http://127.0.0.1:$web_port" | tee "$out/workbench-smoke.json"
