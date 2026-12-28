"""Optional, content-free Langfuse traces. Never instrument the raw LangGraph state."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from io import StringIO
import logging
import re
import os
from pathlib import Path
from threading import Lock

logger = logging.getLogger(__name__)
_root = ContextVar("merchant_trace", default=None)
_init_lock = Lock()
HOST = "http://127.0.0.1:19300"
TOOLS = frozenset({"reconcile", "checkout", "diagnose", "knowledge", "onboarding"})
DECISIONS = TOOLS | {"profile", "refuse", "clarify", "identifier_in_text", "missing_context", "disabled",
                     "invalid_plan", "timeout", "unavailable"}
ERRORS = {"tool_not_allowed", "invalid_plan", "budget_exhausted", "invalid_tool_input",
          "planner_timeout", "tool_timeout", "scope_mismatch"}


@lru_cache(maxsize=1)
def _configured_client():
    try:
        import httpx
        from dotenv import dotenv_values
        from langfuse import Langfuse
        from opentelemetry.sdk.trace import TracerProvider

        path = os.environ.get("MERCHANT_LANGFUSE_ENV_FILE")
        if path:
            # Do not load the demo's LLM, search or other unrelated credentials.
            with Path(path).open() as demo:
                lines = [line for line in demo if line.startswith(
                    ("LANGFUSE_BASE_URL=", "LANGFUSE_PUBLIC_KEY=", "LANGFUSE_SECRET_KEY="))]
            cfg = dotenv_values(stream=StringIO("".join(lines)), interpolate=False)
        else:
            cfg = os.environ
        if cfg.get("LANGFUSE_BASE_URL", "").rstrip("/") != HOST:
            raise ValueError("unapproved host")
        public, secret = cfg["LANGFUSE_PUBLIC_KEY"], cfg["LANGFUSE_SECRET_KEY"]
        if not public or not secret:
            raise ValueError("empty credentials")
        return Langfuse(public_key=public, secret_key=secret, base_url=HOST,
                        environment="merchant-local", timeout=5, flush_interval=1,
                        httpx_client=httpx.Client(timeout=5, trust_env=False),
                        tracer_provider=TracerProvider(), debug=False)
    except Exception:
        logger.warning("Langfuse unavailable. Check the optional SDK and local settings.")
        return None


def client():
    if os.environ.get("MERCHANT_LANGFUSE_ENABLED") != "1":
        return None
    with _init_lock:
        return _configured_client()


def _safe(call, **kwargs):
    try:
        return call(**kwargs)
    except Exception:
        logger.warning("Langfuse operation failed. Continuing without this observation.")
        return None


def flush():
    lf = client()
    if lf is not None:
        _safe(lf.flush)


def summary(report):
    """Construct a new record from bounded fields, never serialize the report itself."""
    decision = report.get("decision")
    error = report.get("error")
    result = report.get("result") or {}
    values = {"tool_calls": report["tool_calls"], "has_result": report.get("result") is not None}
    if decision in DECISIONS:
        values["decision"] = decision
    if error:
        values["error"] = error if error in ERRORS else "other"
    for key in ("status", "chain_status", "membership_status", "explorer_status"):
        if result.get(key) in {
            "completed", "payment_pending", "payment_failed", "redeem_pending", "paid_pending_redeem",
            "review_required", "cited", "insufficient_evidence", "checklist_available", "unknown_version",
            "confirmed", "unknown", "pending", "confirming", "reverted", "not_found", "unavailable",
            "wrong_chain", "not_checked", "mint_observed", "recipient_mismatch", "not_observed", "visible", "behind", "mismatch",
        }:
            values[key] = result[key]
    return values


def trace_url(trace_id):
    project = os.environ.get("MERCHANT_LANGFUSE_PROJECT_ID", "datadance-merchant-agent")
    if re.fullmatch("[a-zA-Z0-9_-]{1,64}", project):
        return f"{HOST}/project/{project}/traces/{trace_id}"


@contextmanager
def request_trace(task):
    lf = client()
    root = None
    if lf is not None:
        root = _safe(lf.start_observation, name="merchant.query", as_type="agent",
                     input={"task": task if task in TOOLS | {"chat"} else "unknown"})
    token = _root.set(root)
    data = {}
    try:
        yield data
    finally:
        _root.reset(token)
        if root is not None:
            report = data.get("report")
            if report is not None:
                trace_id = _safe(lambda: root.trace_id)
                if isinstance(trace_id, str) and re.fullmatch("[0-9a-f]{32}", trace_id):
                    report["langfuse_trace_id"] = trace_id
                    if url := trace_url(trace_id):
                        report["langfuse_url"] = url
                _safe(lambda: root.update(output=summary(report), level="ERROR" if report.get("error")
                                          or report.get("decision") in {"timeout", "invalid_plan", "unavailable"}
                                          else "DEFAULT"))
            else:
                _safe(root.update, level="ERROR")
            _safe(root.end)


@contextmanager
def observation(name, kind, **attributes):
    parent = _root.get()
    span = None
    if parent is not None:
        span = _safe(parent.start_observation, name=name, as_type=kind, **attributes)
    updates = {}
    try:
        yield updates
    except Exception:
        updates = {"level": "ERROR"}
        raise
    finally:
        if span is not None:
            if updates:
                _safe(span.update, **updates)
            _safe(span.end)


def score(trace_id, passed, routing_correct):
    lf = client()
    if lf is None:
        raise RuntimeError("Langfuse scoring requested but tracing is unavailable")
    for name, value in (("merchant.bdd_pass", passed), ("merchant.intent_match", routing_correct)):
        lf.create_score(trace_id=trace_id, name=name, value=int(value), data_type="BOOLEAN")


@contextmanager
def conversation(session):
    """A random correlation ID, distinct from the browser credential and thread key."""
    from contextlib import ExitStack
    with ExitStack() as stack:
        if client() is not None:
            def attach():
                from langfuse import propagate_attributes
                stack.enter_context(propagate_attributes(session_id=session))
            _safe(attach)
        yield
