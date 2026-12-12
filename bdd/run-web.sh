#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
replay="${1:-bdd/data/spring.json}"
api="${API_PORT:-19181}"
web="${WEB_PORT:-19182}"
mkdir -p artifacts
out="$(mktemp -d artifacts/web-bdd-XXXXXXXX)"
echo "Logs and JUnit: $out"
python -m bdd.web "$api" "$replay" "${2:-data/checkout.json}" >"$out/api.log" 2>&1 &
api_pid=$!
MERCHANT_API_ORIGIN="http://127.0.0.1:$api" NEXT_TELEMETRY_DISABLED=1 \
  node web/node_modules/next/dist/bin/next start web --hostname 127.0.0.1 --port "$web" >"$out/web.log" 2>&1 &
web_pid=$!
trap 'kill "$api_pid" "$web_pid" 2>/dev/null || true; wait "$api_pid" "$web_pid" 2>/dev/null || true' EXIT
for i in {1..45}; do
  kill -0 "$api_pid" "$web_pid"
  if curl -fs --noproxy '*' "http://127.0.0.1:$web/api/agent/fixtures" >/dev/null; then
    python -m behave bdd -D "web_port=$web" -D "replay=$replay" --no-capture --junit --junit-directory "$out"
    exit 0
  fi
  sleep 1
done
exit 1
