#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
stack=secrets/langfuse/stack.env
compose=(docker compose --env-file "$stack" -f compose.langfuse.yaml)
export MERCHANT_LANGFUSE_ENV_FILE="$PWD/secrets/langfuse/agent.env"
export MERCHANT_LANGFUSE_ENABLED=1 MERCHANT_LANGFUSE_PROJECT_ID=datadance-merchant-agent
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false LANGCHAIN_TRACING=false
export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
case "${1:-}" in
  up)
    if [[ ! -e "$stack" ]]; then
      volumes="$(docker volume ls -q --filter label=com.docker.compose.project=merchant-langfuse-oss)"
      if [[ -n "$volumes" ]]; then
        echo "Existing data. Restore secrets/langfuse before starting." >&2
        exit 1
      fi
      python scripts/init_langfuse.py
    fi
    [[ -s "$MERCHANT_LANGFUSE_ENV_FILE" && -s secrets/langfuse/login.txt ]] || {
      echo "Incomplete secrets/langfuse. Restore your files." >&2
      exit 1
    }
    "${compose[@]}" up -d
    for i in {1..60}; do
      if curl -fs --max-time 3 http://127.0.0.1:19300/api/public/health; then
        echo
        echo "Open http://127.0.0.1:19300 with secrets/langfuse/login.txt"
        exit 0
      fi
      sleep 2
    done
    echo "Langfuse not ready. Check local container health." >&2
    exit 1 ;;
  stop) exec "${compose[@]}" stop ;;
  api) exec python -m uvicorn merchant_mvp.api:app --host 127.0.0.1 --port 19281 ;;
  evaluate) python -m behave evaluations/chat -D langfuse_scores=true --format progress --no-capture
            exec python -m merchant_mvp.verify_langfuse ;;
  verify) exec python -m merchant_mvp.verify_langfuse ;;
  *) echo "Usage: bash scripts/langfuse-local.sh up|stop|api|evaluate|verify" >&2; exit 2 ;;
esac
