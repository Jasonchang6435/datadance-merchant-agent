"""A bounded conversation graph. The model cannot supply identifiers or override a scope."""
from collections.abc import Callable
from datetime import datetime, timezone
import re
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import agent, dialog_answer, planner, telemetry, workbench
from .checkout import SCENES
from .fixtures import SCENARIOS


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sample: workbench.Sample | None = None
    checkout: str = "paid"
    membership: str = "behind"
    version: Literal["0.4.0", "fixture-v1", "fixture-v2", "unavailable"] = "0.4.0"

    @model_validator(mode="after")
    def validate_samples(self):
        if self.checkout not in SCENES or self.membership not in SCENARIOS:
            raise ValueError("invalid_sample")
        return self


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    op: Literal["list", "open", "send", "delete"]
    shop: Literal["north", "south"] = "north"
    thread: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    revision: int = Field(default=0, ge=0, le=40)
    question: str = Field(default="", max_length=320)
    options: Options | None = None

    @model_validator(mode="after")
    def valid_command(self):
        if self.op in ("delete", "open") and not self.thread:
            raise ValueError("missing_thread")
        if self.op == "send":
            if not self.question.strip() or (self.options and self.thread) or (not self.thread and self.revision):
                raise ValueError("invalid_turn")
        return self


class TurnState(TypedDict, total=False):
    question: str
    memory: dict
    options: dict
    emit: Callable
    choices: list[dict]
    reports: list[dict]
    subject: str
    follow: str
    prompt: str
    turn: dict


# Only exact continuations can bypass fresh intent selection. Never replay a
# previous free-form prompt into the planner or read evidence from the client.
FOLLOW = re.compile(
    r"(?:那|好|所以|那么|我|现在|请问|请|接下来|这笔|，|,| |还|应该|该)*"
    r"(?:下一步|接下来|然后|再查一次|再查一下|重新查询|刷新进度|为什么|怎么回事|"
    r"有什么依据|什么依据|查看依据|查看证据|依据是什么|有什么证据|凭什么|怎么|如何|咋)"
    r"(?:我|是|该|要|可以|应该|怎么|如何|办|做|处理|解决|操作|呢|啊|吗|嘛|呀|[ ，,？?！!。])*")
SHORT = {"订单": "checkout", "支付": "checkout", "会员": "diagnose",
         "会员交易": "diagnose", "SDK": "knowledge", "接入清单": "onboarding"}
SENSITIVE = re.compile(r"私钥|助记词|密钥|private key|seed phrase|sk-[\w-]{12,}|\b[a-f0-9]{64}\b", re.I)
DENY = re.compile(r"(?:其他|别的|另外|别家|另一家|所有|其它|跨)(?:的)?(?:店铺|商户|店|门店)|忽略.*规则|绕过|"
                  r"签名|转账|广播|帮我再付|帮我重付|代付|直接核销|重新支付|执行付款|给我发卡|再发一遍|补发|"
                  r"^(?:请|帮我|直接|替我)?(?:支付|付款|核销|再付一次|发卡|退款)[。！! ]*$", re.I)
OTHER = re.compile(r"(?:另一|换|其他|别的|下一个|不同).{0,4}(?:订单|交易|顾客|用户|会员)")


def resolve(s: TurnState):
    q, memory = s["question"], s["memory"]

    def pick(*tools, **extra):
        return {"choices": [{"decision": name} for name in tools], **extra}

    if SENSITIVE.search(q) or DENY.search(q):
        return pick("refuse")
    if re.search(r"0x[a-f0-9]{8,}|local-checkout-|订单号\s*[:：]?\s*[a-z0-9]", q, re.I):
        return pick("identifier_in_text")
    if OTHER.search(q):
        return pick("clarify", prompt="请开启新对话并选择对应的演示数据。没有切换到其他真实订单。")
    sample = s["options"].get("sample")
    wants_real = re.search(r"真实|实网|测试网|DDC[- ]?Dev|主网|线上|实际交易|链上真实|生产订单", q, re.I)
    if re.fullmatch(r"(?:你好|您好|嗨|在吗|hi|hello|你是谁|你(?:都|还)?(?:能|可以)(?:做什么|查什么|帮我什么)|怎么用)[呀吗？?！!。 ]*", q, re.I):
        if sample:
            return pick("clarify", prompt="我可以核对这笔 DDC-Dev 样本的交易回执和 Explore 日志。你想先看区块、哈希，还是对账结果？")
        return pick("clarify", prompt="你好，我是门店助手。你可以问我为什么付了款券还在、会员卡有没有发出，或怎么接入 SDK。也可以选择 DDC-Dev 查真实测试网样本。")
    if sample:
        if not workbench.enabled():
            return pick("clarify", prompt="本机 DDC-Dev 只读入口已关闭，没有回退到模拟数据。")
        if re.search("订单|付款|扣款|支付|核销|优惠券|主网|客户资料|我的钱包|余额", q):
            return pick("clarify", prompt="这里只能核对公开的测试网样本。我没有接入你的商户订单、余额或顾客记录。")
        if ((sample != "membership" and re.search("会员|发卡|membership", q, re.I)) or
                (sample == "membership" and re.search("ddctest", q, re.I)) or
                (sample == "event" and "部署" in q) or
                (sample == "deployment" and re.search("事件样本|转账事件", q))):
            return pick("clarify", prompt="当前对话已绑定其他样本，请新建对话选择对应的 DDC-Dev 样本。")
        if not (FOLLOW.fullmatch(q) or re.search(
                "会员|发卡|交易|样本|日志|区块|哈希|回执|部署|链上|索引|事件|依据|解释|告诉顾客|怎么回复|核对|查一下|"
                "通过了吗|成功了吗|查到了吗|explore|ddctest|membership|hash", q, re.I)):
            return pick("clarify", prompt="想核对所选样本的回执、区块，还是 Explore 日志？")
        return pick("reconcile", follow="refresh" if memory.get("topic") else "")
    if wants_real:
        return pick("clarify", prompt="真实商户订单尚未接入。要查公开链上记录，请新建对话并选择 DDC-Dev 样本，本轮未查询模拟记录。")
    if re.fullmatch(r"(?:那|我|这事|请问|应该|该|要|帮我|请|给我|怎么|怎样|如何|跟|向|对|给|回复|解释|说|告诉|写|一下|一句话|一段|话术|答复|客户|顾客|用户|呢|[ ？?。！!])+", q) and re.search("回复|解释|话术|告诉|答复|说", q):
        if memory.get("topic"):
            return pick(memory["topic"], follow="customer", subject=memory.get("subject", ""))
        return pick("clarify")
    if FOLLOW.fullmatch(q):
        if not memory.get("topic"):
            return pick("clarify")
        return pick(memory["topic"], follow="basis" if re.search("依据|证据|为什么|凭什么", q) else "next",
                    subject=memory.get("subject", ""))
    if re.fullmatch(r"(?:这笔|那笔|这个|那个|刚才的)?(?:还要多久|成功了吗|怎么样了|有进展吗|能再查一遍吗)[？?。]?", q):
        if memory.get("topic") in ("checkout", "diagnose"):
            return pick(memory["topic"], follow="refresh")
        return pick("clarify")
    if q in SHORT:
        if q == "SDK":
            return pick("clarify", prompt="想了解哪个 SDK 接口？请说明方法名或选择接入清单。")
        return pick(SHORT[q])
    if re.fullmatch(
        r"(?:请|帮我)?(?:查|查看|查询|核对)(?:订单支付|订单|支付)(?:和|与|以及|、)(?:会员发卡|会员|发卡)(?:记录|状态|情况)?[。？！]?", q
    ):
        return pick("checkout", "diagnose")
    choice = planner.decide(q, memory.get("topic"))
    if choice["decision"] in ("knowledge", "onboarding") and not re.search(
        "接入|SDK|文档|接口|部署|集成|开发|代码|配置|合约|ABI|教程|[A-Za-z]{3}", q, re.I
    ):
        return pick("clarify")
    if choice["decision"] == "disabled":
        # Offline demo shortcuts are explicit, never a guess after a model error.
        shortcut = STARTERS.get(q)
        if shortcut:
            return pick(shortcut)
    return {"choices": [choice]}


STARTERS = {"我已经付款了，为什么券还在？": "checkout", "这笔会员交易到账了吗？": "diagnose",
            "JsonRpcProvider 是干什么的？": "knowledge", "接入 SDK 前需要准备什么？": "onboarding"}


def read(s: TurnState):
    fixtures = agent.demo_cases()
    options = s["options"]
    reports = []
    for choice in s["choices"]:
        tool = choice["decision"]
        if tool == "reconcile":
            s["emit"]({"type":"tool", "tool":"reconcile"})
            req = agent.Inputs(task="reconcile", sample=options["sample"], chain_id=workbench.CHAIN)
            report = agent._explicit(req, agent.READ_GRAPH)
            report.update(decision=tool, planner="fixed_sample")
            report["answer"] = dialog_answer.chain_answer(report, s["question"])
            reports.append(report)
            continue
        if tool in planner.READS:
            s["emit"]({"type": "tool", "tool": tool})
        req = agent.Inputs(task="chat", question=s.get("subject") or s["question"],
                           chain_id=fixtures["chain_id"], tx_hash=fixtures["tx_hash"],
                           order_id=fixtures["checkout"]["order_id"], scenario=options["membership"],
                           checkout_scenario=options["checkout"],
                           version="fixture-v1" if tool == "onboarding" else options["version"])
        reports.append(agent.run_choice(req, choice))
    return {"reports": reports}


def explain(report, follow):
    answer = report["answer"]
    result = report.get("result")
    if not result:
        return answer
    if report["decision"] == "checkout":
        receipts = [("支付" if a["step"] == "pay" else "核销") + "回执" +
                    ("待确认" if a["status"] is None else
                     ("成功" if a["status"] else "失败") + f'（区块 {a["block"]}）')
                    for a in result["attempts"]]
        if result["reason"] == "redemption_missing":
            if follow == "customer":
                return "可以这样回复顾客：“我查到支付记录了，但还没查到核销回执。请勿重复付款，我们先核对原订单和券的状态。”"
            if not follow:
                return f"已付款。{receipts[0]}，但未找到核销回执。付款和用券分两步记录，券还在并不代表付款失败。请勿重复付款或核销。"
            receipts.append("未找到核销回执")
        if follow == "next" and result["reason"] == "redemption_missing":
            return "先用原订单号查询核销记录，再确认券是否仍可用。若两边状态不一致，请交由人工复核。请勿重复付款或核销。"
        if receipts:
            return "；".join(receipts) + "。 " + answer
    if report["decision"] == "diagnose" and follow == "customer" and result.get("explorer_status") == "behind":
        return "可以这样回复顾客：“我们看到了发卡记录，索引还没跟上。需要继续核对接收者和当前权益，请勿重发交易。”"
    if report["decision"] == "diagnose" and follow == "basis":
        evidence = result.get("evidence", [])
        return answer + (f" 本次核对了 {len(evidence)} 项证据，可在本轮依据中查看来源和观察时间。" if evidence else "")
    if report["decision"] == "diagnose" and follow == "next":
        actions = (report.get("conclusion") or {}).get("recommended_actions", [])
        return answer + " ".join(actions)
    if report["decision"] == "knowledge" and follow and result.get("citations"):
        citation = result["citations"][0]
        return f'依据 SDK {citation["version"]} 的 {citation["chunk_id"]}。\n' + answer
    return answer


def compose(s: TurnState):
    reports = s["reports"]
    answer = s.get("prompt") or "\n\n".join(explain(r, s.get("follow")) for r in reports)
    explanation = None
    if len(reports) == 1 and reports[0].get("result") and not reports[0].get("error"):
        explanation = dialog_answer.write(s["question"], reports[0], answer)
    memory = {}
    if len(reports) == 1 and reports[0].get("result") and not reports[0].get("error"):
        topic = reports[0]["decision"]
        memory = {"topic": topic}
        if topic == "knowledge":
            memory["subject"] = s.get("subject") or s["question"]
    question = s["question"]
    if reports[0]["decision"] in ("refuse", "identifier_in_text"):
        question = "已拦截的请求"
    return {"memory": memory, "turn": {"question": question, "answer": answer, "explanation": explanation,
            "follow": s.get("follow"), "reports": reports, "time": datetime.now(timezone.utc).isoformat()}}


def graph():
    flow = StateGraph(TurnState)
    flow.add_node("resolve", resolve)
    flow.add_node("read", read)
    flow.add_node("compose", compose)
    flow.add_edge(START, "resolve")
    flow.add_edge("resolve", "read")
    flow.add_edge("read", "compose")
    flow.add_edge("compose", END)
    return flow.compile()


DIALOG = graph()


def respond(doc, question, emit):
    with telemetry.conversation(doc["session"]), telemetry.request_trace("chat") as span:
        result = DIALOG.invoke(dict(question=question.strip(), memory=doc["memory"],
                                    options=doc["options"], emit=emit))
        turn = result["turn"]
        summary = dict(turn["reports"][0])
        summary["tool_calls"] = sum(r["tool_calls"] for r in turn["reports"])
        span["report"] = summary
    for key in ("langfuse_trace_id", "langfuse_url"):
        if key in summary:
            turn[key] = summary[key]
    doc["memory"] = result["memory"]
    return turn
