"""Fixture-only HTTP surface. Intended for localhost, not a tenant-aware service."""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, StrictInt, StrictStr
from .agent import Inputs, ask, demo_cases
from .core import Query, onboarding
from .fixtures import FixturePorts, service

app = FastAPI(title="DataDance Merchant Agent Offline MVP", version="0.1.0")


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


@app.post("/onboarding/checks")
def checks(req: OnboardingRequest):
    return onboarding(req.version, FixturePorts("behind"))


@app.post("/cases/diagnose")
def diagnose(req: DiagnosisRequest):
    try:
        query = Query(req.chain_id, req.tx_hash)
        return _wire_evidence(service(req.scenario).diagnose(query).to_dict())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc



@app.get("/agent/fixtures")
def agent_fixtures():
    return demo_cases()




@app.post("/agent/query")
def agent_query(req: Inputs):
    report = ask(req)
    return _wire_evidence(report) if req.task in ("chat", "diagnose") else report
