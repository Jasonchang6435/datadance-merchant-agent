"""Bounded, fixture-only tool calling. Conclusions are rendered from tool output."""
from collections.abc import Callable
from typing import Any, Literal, TypedDict

from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import planner as local_planner
from . import telemetry
from .checkout import SCENES, inspect_checkout
from .core import Query, onboarding
from .fixtures import SCENARIOS, FixturePorts, service
from .retrieval import Retrieval, StaticSearch, corpus
from functools import lru_cache

BUDGET = 6

class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    task: Literal["onboarding", "diagnose", "knowledge", "checkout", "chat"]
    checkout_scenario: str = Field(default="paid", max_length=40)
    order_id: str = Field(default="", max_length=64)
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

class CheckoutArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    chain_id: int
    order_id: str = Field(min_length=1, max_length=64)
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
    return fixture_retriever().find(question,"demo",version)

def diagnose(chain_id: int, tx_hash: str, scenario: str) -> dict:
    return service(scenario).diagnose(Query(chain_id, tx_hash)).to_dict()

def checklist(version: str) -> dict:
    return onboarding(version, FixturePorts("behind"))

TOOLS = {
    "checkout": StructuredTool.from_function(inspect_checkout, name="checkout", description="Inspect local payment and redemption receipts without retrying.", args_schema=CheckoutArgs),
    "knowledge": StructuredTool.from_function(knowledge, name="knowledge", description="Find citeable versioned fixture SDK evidence.", args_schema=KnowledgeArgs),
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

def bound_plan(req: Inputs) -> dict:
    """Only trusted request fields can reach a tool, regardless of who selected it."""
    keys = {"checkout": ("chain_id", "order_id", "scenario"),
            "onboarding": ("version",), "knowledge": ("question", "version"),
            "diagnose": ("chain_id", "tx_hash", "scenario")}[req.task]
    return {"name": req.task, "args": {key: getattr(req, key) for key in keys}}


class FakeModel:
    """Deterministic planner for the original explicit task mode."""
    def __call__(self, req: Inputs) -> dict:
        return bound_plan(req)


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
        if not isinstance(args, dict) or args != bound_plan(request)["args"]:
            return {"error": "scope_mismatch"}
        trace = [*s["trace"], {"tool": name, "status": "attempted"}]
        update: State = {"calls": s["calls"] + 1, "trace": trace}
        try:
            with telemetry.observation("merchant." + name, "tool") as span:
                update["result"] = tools[name].invoke(args)
                span["output"] = {"completed": True}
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
READ_GRAPH = build_graph(bound_plan)


def chat(request: Inputs) -> dict:
    choice = local_planner.decide(request.question)
    with telemetry.observation("merchant.routing", "guardrail") as span:
        span["output"] = {"decision": choice["decision"], "overridden": "model_decision" in choice}
    tool = choice["decision"]
    report = {"mode": "fixture", "planner": "local_llm" if "model" in choice else "local_guard",
              **choice, "trace": [], "tool_calls": 0, "result": None, "error": None}
    if tool in local_planner.READS:
        if (tool == "checkout" and not request.order_id) or (tool == "diagnose" and not request.tx_hash):
            report["decision"] = "missing_context"
        else:
            scenario = request.checkout_scenario if tool == "checkout" else request.scenario
            scoped = request.model_copy(update={"task": tool, "scenario": scenario})
            state = READ_GRAPH.invoke({"request": scoped, "calls": 0, "trace": []},
                                      {"recursion_limit": 2 * BUDGET + 4})
            report.update(trace=state["trace"], tool_calls=state["calls"],
                          result=state.get("result"), error=state.get("error"))
            if report["result"] is not None:
                report["answer"] = local_planner.answer(tool, report["result"])
                return report
    reason = report["error"] or report["decision"]
    report["answer"] = local_planner.MESSAGES.get(reason, "无法核实，未生成业务结论。")
    return report


def ask(request: Inputs, graph=GRAPH) -> dict[str, Any]:
    with telemetry.request_trace(request.task) as trace:
        report = chat(request) if request.task == "chat" else _explicit(request, graph)
        trace["report"] = report
    return report


def _explicit(request, graph):
    state = graph.invoke({"request": request, "calls": 0, "trace": []}, {"recursion_limit": 2 * BUDGET + 4})
    return {"mode": "fixture", "planner": "fake_model", "trace": state["trace"],
            "tool_calls": state["calls"], "result": state.get("result"), "error": state.get("error")}

def demo_cases() -> dict:
    from .fixtures import QUERY
    return {"local_planner": local_planner.enabled(), "chain_id": QUERY.chain_id, "tx_hash": QUERY.tx_hash, "scenarios": list(SCENARIOS),
            "checkout": {"order_id": "local-checkout-1", "scenarios": SCENES}}
