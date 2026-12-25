import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx

from merchant_mvp.api import app
from merchant_mvp import telemetry


def before_all(context):
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    port = context.config.userdata.get("web_port")
    context.scoring = context.config.userdata.get("langfuse_scores") == "true"
    if context.scoring and (port or telemetry.client() is None):
        raise RuntimeError("Scoring requires an in-process run with Langfuse enabled")
    context.client = (httpx.Client(base_url=f"http://127.0.0.1:{int(port)}/api", trust_env=False, timeout=55)
                      if port else TestClient(app))
    context.add_cleanup(context.client.close)
    context.fixture = context.client.get("/agent/fixtures").raise_for_status().json()
    if not context.fixture["local_planner"]:
        raise RuntimeError("Enable the local model in config/planner.local.toml before running this suite")
    context.seed = context.config.userdata.get("seed", "merchant-17")
    context.results = []


def after_all(context):
    if not hasattr(context, "results"):
        return
    rows = context.results
    summary = {"seed": context.seed, "questions": len(rows), "passed": sum(r["passed"] for r in rows),
               "model_calls": sum(bool(r["model"]) for r in rows),
               "raw_decisions_correct": sum(r["raw"] == r["expected"] for r in rows),
               "tool_calls": sum(r["calls"] for r in rows)}
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/chat-report.json").write_text(json.dumps(
        {"summary": summary, "cases": rows}, ensure_ascii=False, indent=2) + "\n")
    print(summary)
    if context.scoring:
        try:
            for row in rows:
                if not row.get("trace_id"):
                    raise RuntimeError("No Langfuse trace id for a scored case")
                telemetry.score(row["trace_id"], row["passed"], row["raw"] == row["expected"])
        finally:
            telemetry.flush()
