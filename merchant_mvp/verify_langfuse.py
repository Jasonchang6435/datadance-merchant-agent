"""Read back only trace IDs associated with the current local BDD report."""
import json
from pathlib import Path
import re
import time

from . import telemetry


def check_case(client, row):
    trace_id = row.get("trace_id", "")
    if not re.fullmatch("[a-f0-9]{32}", trace_id):
        raise ValueError("Run the scored local chat evaluation first")
    # The pinned self-hosted release exposes observations and scores on trace detail.
    try:
        trace = client.api.trace.get(trace_id)
    except Exception as error:
        if getattr(error, "status_code", None) == 404:
            return False  # Worker ingestion may still be pending.
        raise
    if trace.id != trace_id:
        return False
    spans = trace.observations
    by_name = {s.name: s for s in spans}
    required = {"merchant.query", "merchant.routing", "ollama.intent"}
    if row["calls"]:
        required.update({"merchant." + row["decision"], "merchant.analyze"})
    if set(by_name) != required or len(spans) != len(required):
        return False
    root = by_name["merchant.query"]
    if root.parent_observation_id or any(
        s.trace_id != trace_id or (s.id != root.id and s.parent_observation_id != root.id)
        for s in spans
    ):
        return False
    generation = by_name["ollama.intent"]
    if (generation.model != row["model"] or not generation.usage_details
            or generation.output["decision"] != row["raw"]
            or root.output["decision"] != row["decision"]
            or root.output["tool_calls"] != row["calls"]):
        return False
    for span in spans:
        text = str(span.input) + str(span.output)
        if any(value and value in text for value in (row["question"], row["answer"], "local-checkout-1", "0x" + "aa"*32)):
            raise RuntimeError("Unexpected raw content in observation")
    scores = trace.scores
    if len(scores) != 2:
        return False
    values = {s.name: s.value for s in scores}
    return (values.get("merchant.bdd_pass") == row["passed"]
            and values.get("merchant.intent_match") == (row["raw"] == row["expected"]))


def main():
    client = telemetry.client()
    if client is None:
        raise SystemExit("Enable Langfuse first")
    rows = json.loads(Path("artifacts/chat-report.json").read_text())["cases"]
    if not rows or len({r.get("trace_id") for r in rows}) != len(rows):
        raise SystemExit("Missing or duplicate trace IDs")
    pending = list(rows)
    for delay in (0, 3, 8):
        time.sleep(delay)
        pending = [r for r in pending if not check_case(client, r)]
        if not pending:
            break
    print(f"Verified {len(rows)-len(pending)}/{len(rows)} traces and their scores")
    if pending:
        raise SystemExit("Incomplete readback, check ingestion and scores")
    print(telemetry.trace_url(rows[0]["trace_id"]))


if __name__ == "__main__":
    main()
