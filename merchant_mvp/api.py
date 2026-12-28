"""Read-only HTTP surface. Demo, local staff and dedicated production entry points."""
import asyncio
import json
import re
import secrets
import time

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse, StreamingResponse
from . import operations, runtime, staff
from .dialog import Command, Options, respond
from .dialog_store import Archive, COOKIE, LIFETIME, fresh
from pydantic import BaseModel, StrictInt, StrictStr
from .agent import Inputs, ask, demo_cases
from .core import Query, onboarding
from .fixtures import FixturePorts, service

app = FastAPI(title="DataDance Merchant Agent Workbench", version="0.1.0", lifespan=operations.lifespan)
app.middleware("http")(operations.guard)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    if runtime.production():
        return JSONResponse({"detail":"invalid_request"}, status_code=422)
    return await request_validation_exception_handler(request,exc)


@app.post("/agent/session")
async def session(request: Request):
    return await staff.endpoint(request)


def _wire_evidence(value, field=None):
    """Preserve large uint256 token identifiers through JSON.parse in the workbench."""
    if isinstance(value, dict):
        return {key: _wire_evidence(item, key) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_wire_evidence(item, field) for item in value]
    if field in ("token_id", "token_ids") and type(value) is int and value >= 2**53:
        return str(value)
    return value


class DiagnosisRequest(BaseModel):
    chain_id: StrictInt
    tx_hash: StrictStr
    scenario: StrictStr = "behind"


class OnboardingRequest(BaseModel):
    version: StrictStr


@app.get("/health")
def health():
    return {"status": "ok", "mode": "fixture"}


@app.post("/onboarding/checks", dependencies=[Depends(staff.demo_only)])
def checks(req: OnboardingRequest):
    return onboarding(req.version, FixturePorts("behind"))


@app.post("/cases/diagnose", dependencies=[Depends(staff.demo_only)])
def diagnose(req: DiagnosisRequest):
    try:
        query = Query(req.chain_id, req.tx_hash)
        return _wire_evidence(service(req.scenario).diagnose(query).to_dict())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc



@app.get("/agent/fixtures")
def agent_fixtures(request: Request):
    if staff.enabled():
        with staff.database() as db:
            staff.identity(db, staff.digest("staff:" + staff.token(request)))
    return demo_cases()




@app.post("/agent/query", dependencies=[Depends(staff.demo_only)])
def agent_query(req: Inputs):
    report = ask(req)
    return _wire_evidence(report) if req.task in ("chat", "diagnose") else report


@app.post("/agent/dialog")
async def dialog_endpoint(cmd: Command, request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415)
    cookie = request.cookies.get(COOKIE, "")
    shop = None
    if staff.enabled():
        cookie, shop = await asyncio.to_thread(staff.scope, request, cmd.shop)
    elif not re.fullmatch("[a-f0-9]{64}", cookie):
        if cmd.op != "list":
            raise HTTPException(401, "initialize_browser")
        cookie = secrets.token_hex(32)
    archive = Archive(cookie, cmd.shop, guarded=shop is not None)
    operations.record(cmd.op, "authorized", cmd.shop)
    headers = {"Cache-Control": "private, no-store"}
    if cmd.op == "list":
        response = JSONResponse(await asyncio.to_thread(archive.index), headers=headers)
        if shop is None:
            response.set_cookie(COOKIE, cookie, max_age=LIFETIME, httponly=True, samesite="strict")
        return response
    if cmd.thread:
        doc = await asyncio.to_thread(archive.read, cmd.thread, None if cmd.op == "open" else cmd.revision,
                                      cmd.op == "delete")
        if cmd.op == "delete":
            return JSONResponse(doc, headers=headers)
        if cmd.op == "open":
            return JSONResponse({k: doc[k] for k in ("thread", "options", "turns", "revision")}, headers=headers)
    else:
        options = cmd.options or Options()
        if shop:
            if "checkout" in options.model_fields_set or "membership" in options.model_fields_set:
                raise HTTPException(403, "server_replay_only")
            options.checkout = shop.replay
        doc = fresh(options.model_dump())
    if cmd.revision >= 40:
        raise HTTPException(409, "dialog_full")

    if runtime.production():
        await asyncio.to_thread(archive.check_writable)

    async def stream():
        def line(event):
            return json.dumps(event, ensure_ascii=False) + "\n"

        queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def publish(event):
            loop.call_soon_threadsafe(queue.put_nowait, event)

        def run():
            started = time.monotonic()
            outcome = "error"
            try:
                turn = _wire_evidence(respond(doc, cmd.question, publish, shop))
                if not archive.save(doc, turn):
                    outcome = "conflict"
                    publish({"type": "conflict"})
                    return
                outcome = "tool_error" if any(r.get("error") for r in turn["reports"]) else "done"
                publish({"type": "done", "thread": doc["thread"], "revision": doc["revision"], "turn": turn})
            except Exception:
                publish({"type": "error"})
            finally:
                if runtime.production():
                    operations.record("send", outcome, cmd.shop)
                    operations.count("turn", outcome)
                    elapsed = time.monotonic() - started
                    operations.count("turn_latency", "lt1s" if elapsed < 1 else "lt10s" if elapsed < 10 else "gte10s")

        yield line({"type": "planning"})
        job = asyncio.create_task(asyncio.to_thread(run))
        try:
            while True:
                event = await queue.get()
                if event["type"] == "done":
                    if event["turn"].get("explanation"):
                        yield line({"type":"explanation", "text":event["turn"]["explanation"]})
                    # Only stream verified text after the optimistic write succeeds.
                    for part in re.findall(r".{1,12}", event["turn"]["answer"], re.S):
                        yield line({"type": "delta", "text": part})
                yield line(event)
                if event["type"] != "tool":
                    break
        finally:
            await job

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers=headers)
