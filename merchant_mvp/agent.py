"""Bounded, fixture-only tool calling. Conclusions are rendered from tool output."""
from collections.abc import Callable
from typing import Any, Literal, TypedDict

from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .core import Query, onboarding
from .sdk import VERSION, sdk_retriever
from .fixtures import SCENARIOS, FixturePorts, service
from .retrieval import Retrieval, StaticSearch, corpus
from functools import lru_cache

BUDGET = 6

class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    task: Literal["onboarding", "diagnose", "knowledge"]
    version: str = Field(default="fixture-v1", max_length=80)
    question: str = Field(default="", max_length=320)
    chain_id: int = Field(default=31337, gt=0, le=2**53-1)
    tx_hash: str = Field(default="", max_length=66)
    scenario: str = Field(default="behind", max_length=40)

class DiagnoseArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    chain_id: int = Field(gt=0, le=2**53-1)
    tx_hash: str = Field(pattern=r"^0x[0-9a-fA-F]{64}$")
    scenario: str

class OnboardArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: str = Field(min_length=1, max_length=80)

class KnowledgeArgs(OnboardArgs):
    question: str = Field(min_length=1, max_length=320)

@lru_cache(maxsize=1)
def fixture_retriever() -> Retrieval:
    docs=corpus()
    return Retrieval(docs,StaticSearch(docs),StaticSearch(docs,dense=True))

def knowledge(question: str, version: str) -> dict:
    retriever = sdk_retriever() if version == VERSION else fixture_retriever()
    evidence = retriever.find(question, "demo", version)
    if version == VERSION:
        from .model_evidence import select
        return select(question, evidence)
    return evidence

def diagnose(chain_id: int, tx_hash: str, scenario: str) -> dict:
    return service(scenario).diagnose(Query(chain_id, tx_hash)).to_dict()

def checklist(version: str) -> dict:
    return onboarding(version, FixturePorts("behind"))

TOOLS = {
    "knowledge": StructuredTool.from_function(knowledge, name="knowledge", description="Find citeable versioned SDK evidence.", args_schema=KnowledgeArgs),
    "diagnose": StructuredTool.from_function(diagnose, name="diagnose", description="Read fixture chain receipt and Explorer evidence.", args_schema=DiagnoseArgs),
    "onboarding": StructuredTool.from_function(checklist, name="onboarding", description="Read version-specific synthetic onboarding checklist.", args_schema=OnboardArgs),
}

class State(TypedDict, total=False):
    request: Inputs
    calls: int
    trace: list[dict]
    plan: dict
    result: dict
    error: str

class FakeModel:
    """Deterministic planner; no credentials, remote model, or chat history."""
    def __call__(self, req: Inputs) -> dict:
        keys = {"onboarding": ("version",), "knowledge": ("question","version"),
                "diagnose": ("chain_id","tx_hash","scenario")}[req.task]
        return {"name": req.task, "args": {key: getattr(req, key) for key in keys}}

def build_graph(planner: Callable[[Inputs], dict] | None = None, tools=None):
    planner = FakeModel() if planner is None else planner
    tools = TOOLS if tools is None else tools

    def plan(s: State):
        if s["calls"] >= BUDGET:
            return {"error": "budget_exhausted"}
        try:
            proposal = planner(s["request"])
        except TimeoutError:
            return {"error": "planner_timeout"}
        return {"plan": proposal} if isinstance(proposal, dict) else {"error": "invalid_plan"}

    def run_tool(s: State) -> State:
        request = s["request"]
        proposal = s["plan"]
        name, args = proposal.get("name"), proposal.get("args")
        # Planner cannot change operation, tenant scope (P02 has none), or input identifiers.
        if not isinstance(name, str) or name != request.task or name not in tools:
            return {"error": "tool_not_allowed"}
        if not isinstance(args, dict) or args != FakeModel()(request)["args"]:
            return {"error": "scope_mismatch"}
        trace = [*s["trace"], {"tool": name, "status": "attempted"}]
        update: State = {"calls": s["calls"] + 1, "trace": trace}
        try:
            update["result"] = tools[name].invoke(args)
            trace[-1]["status"] = "ok"
        except (ValueError, ValidationError):
            update["error"] = "invalid_tool_input"
            trace[-1]["status"] = "invalid_input"
        except TimeoutError:
            update["error"] = "tool_timeout"
            trace[-1]["status"] = "timeout"
        return update

    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("read_tool", run_tool)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", lambda s: END if s.get("error") else "read_tool", [END, "read_tool"])
    graph.add_edge("read_tool", END)
    return graph.compile()

GRAPH = build_graph()

def ask(request: Inputs, graph=GRAPH) -> dict[str, Any]:
    state = graph.invoke({"request": request, "calls": 0, "trace": []}, {"recursion_limit": 2 * BUDGET + 4})
    source = "sdk_source" if request.task == "knowledge" and request.version == VERSION else "fixture"
    return {"mode": source, "planner": "fake_model", "trace": state["trace"],
            "tool_calls": state["calls"], "result": state.get("result"), "error": state.get("error")}

def demo_cases() -> dict:
    from .fixtures import QUERY
    return {"chain_id": QUERY.chain_id, "tx_hash": QUERY.tx_hash, "scenarios": list(SCENARIOS)}
