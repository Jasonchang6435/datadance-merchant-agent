"""Analysis subagent: evidence in, structured conclusion out.

Why a subagent here (design notes):
- Context isolation: the evidence package (receipts, logs, index snapshots)
  is large and noisy. It stays inside this module; the main agent graph only
  carries the compact conclusion forward.
- Contract first: input is the tool result dict, output is a validated
  Conclusion. The boundary is testable without any model.
- Deterministic by default: in fixture mode the conclusion is rendered from
  the diagnosis status by rules, so the demo needs no credentials and the
  conclusion can never contradict the evidence. An LLM callable can be
  injected later (e.g. the local model from the planner branch); its output
  must pass the same schema validation or we fall back to the rule renderer.
- Failure degrades, never propagates: bad model output, timeouts and
  unexpected shapes all return a low-confidence fallback conclusion.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

# (system_prompt, user_prompt) -> raw text. Injected; None means rule renderer.
LLMCallable = Callable[[str, str], str]


class Conclusion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary: str = Field(min_length=1, max_length=320)
    key_findings: list[str] = Field(max_length=6)
    recommended_actions: list[str] = Field(max_length=6)
    confidence: float = Field(ge=0.0, le=1.0)
    source: str = Field(pattern=r"^(rule|llm|fallback)$")


# Diagnosis status -> (summary, actions, confidence). Wording stays within
# what the evidence proves; unknown states get low confidence on purpose.
_DIAGNOSIS_PLAYBOOK: dict[str, tuple[str, list[str], float]] = {
    "behind": (
        "链上已确认且会员铸造已观测到，但 Explorer 索引水位落后于事件区块，会员暂时查不到是索引延迟，不是未到账。",
        ["等待索引水位追平后复查", "不要重复发起铸造或退款"],
        0.9,
    ),
    "visible": (
        "链上确认、铸造已观测、Explorer 已可见，会员状态正常。",
        ["告知商户会员已到账，可正常使用"],
        0.95,
    ),
    "reverted": (
        "交易在链上回滚，会员没有铸造成功。",
        ["检查回滚原因，请勿重发", "不要按已到账处理"],
        0.9,
    ),
    "pending": (
        "交易尚未被链确认，结果未定。",
        ["等待确认数达标后复查"],
        0.6,
    ),
    "wrong_chain": (
        "回执来自错误的链，与商户接入的网络不一致。",
        ["核对商户接入的 chain_id 配置"],
        0.85,
    ),
    "mismatch": (
        "链回执与 Explorer 索引证据不一致，需要人工核对。",
        ["保留证据包，升级人工处理"],
        0.4,
    ),
    "unknown": (
        "证据不足，无法判定会员状态。",
        ["补充回执或等待索引更新后复查", "不要给出确定结论"],
        0.2,
    ),
}

_SYSTEM_PROMPT = (
    "你是商户对账分析子代理，只做分析不与用户对话。根据证据包输出严格 JSON："
    '{"summary":"一句话结论","key_findings":["发现"],"recommended_actions":["建议"],'
    '"confidence":0.0到1.0}。只基于证据下结论，证据不足时降低 confidence。'
)


def _render_diagnosis(result: dict) -> Conclusion:
    chain = result.get("chain_status")
    status = chain if chain in ("reverted", "pending", "wrong_chain") else result.get("explorer_status")
    if chain == "unavailable":
        return Conclusion(summary="回执服务不可用，无法核验交易。", key_findings=["chain_status=unavailable"],
                          recommended_actions=["稍后复查，请勿重发"], confidence=0.2, source="rule")
    summary, actions, confidence = _DIAGNOSIS_PLAYBOOK.get(
        status, _DIAGNOSIS_PLAYBOOK["unknown"]
    )
    findings = [
        f"chain_status={result.get('chain_status')}",
        f"membership_status={result.get('membership_status')}",
        f"explorer_status={result.get('explorer_status')}",
        f"reason={result.get('reason')}",
    ]
    return Conclusion(
        summary=summary,
        key_findings=findings,
        recommended_actions=actions,
        confidence=confidence,
        source="rule",
    )


def _render_generic(task: str, result: dict) -> Conclusion:
    status = str(result.get("status", "ok"))
    return Conclusion(
        summary=f"{task} 工具返回状态 {status}，结论由证据直接渲染。",
        key_findings=[f"status={status}"],
        recommended_actions=["按工具返回的清单或引用继续处理"],
        confidence=0.7,
        source="rule",
    )


def _render_reconciliation(result: dict) -> Conclusion:
    outcome = result["outcome"]
    descriptions = {
        "matched": "回执与 Explore 的目标事件一致。",
        "deployment_consistent_no_logs": "部署信息一致，双方均无目标日志，无法核验事件。",
        "receipt_execution_failed": "交易回执显示执行失败。",
        "execution_failed": "交易回执显示执行失败。",
        "deployment_address_mismatch": "部署地址与样本不符。",
        "event_target_mismatch": "交易目标与事件样本不符。",
        "network_identity_unverified": "无法核实网络身份。",
        "rpc_receipt_not_found": "RPC 未查到回执，执行状态未知。",
        "rpc_unavailable": "RPC 不可用或返回了无效证据。",
        "explore_unavailable": "Explore 无法提供有效证据。",
        "explore_not_found_index_state_unknown": "Explore 未查到记录，索引进度未知。",
        "observations_differ_cause_unknown": "回执与 Explore 交易详情不符，原因未知。",
        "token_logs_missing": "缺少目标日志，索引进度未知。",
        "token_logs_differ": "目标日志内容或数量不符，索引进度未知。",
        "target_logs_missing": "Explore 缺少目标日志，索引进度未知。",
        "logs_differ": "目标日志内容或数量不符，索引进度未知。",
    }
    key = result.get("reason", outcome)
    return Conclusion(
        summary=descriptions.get(key, descriptions.get(outcome, "未能核验该样本，请检查失败步骤和原因。")),
        key_findings=[f"{k}={result[k]}" for k in ("outcome", "stage", "reason") if k in result],
        recommended_actions=["本次只读检查未核验最终性。请勿重发交易。"],
        confidence=0.9 if outcome == "matched" else 0.3, source="rule")


def render_conclusion(task: str, result: dict) -> Conclusion:
    """Deterministic renderer; the fixture-mode default and the fallback."""
    if task == "diagnose":
        return _render_diagnosis(result)
    if task == "reconcile":
        return _render_reconciliation(result)
    if task == "checkout":
        return Conclusion(summary=result["next_step"], key_findings=[result["reason"]],
                          recommended_actions=["请勿重复付款或核销。"],
                          confidence=0.9 if result["status"] == "completed" else 0.5, source="rule")
    if task == "knowledge":
        citations = result["citations"]
        return Conclusion(summary=f"找到 {len(citations)} 条可引用资料。" if citations else "当前版本证据不足。",
                          key_findings=[c["chunk_id"] for c in citations[:6]],
                          recommended_actions=["核对引用版本与项目依赖。"],
                          confidence=0.7 if citations else 0.2, source="rule")
    return _render_generic(task, result)


class AnalysisSubagent:
    """Wraps the renderer with an optional injected LLM.

    The LLM only ever sees the evidence package; the main agent only ever
    sees the Conclusion. Any LLM-side failure falls back to the renderer.
    """

    def __init__(
        self,
        llm: LLMCallable | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
    ) -> None:
        self._llm = llm
        self._timeout = timeout_seconds
        self._max_retries = max_retries

    def run(self, task: str, result: dict) -> dict[str, Any]:
        started = time.perf_counter()
        conclusion = self._run(task, result)
        payload = conclusion.model_dump()
        payload["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return payload

    def _run(self, task: str, result: dict) -> Conclusion:
        if self._llm is None:
            return render_conclusion(task, result)
        for _ in range(self._max_retries + 1):
            try:
                raw = self._call_with_timeout(task, result)
                data = json.loads(raw)
                data["source"] = "llm"
                return Conclusion.model_validate(data)
            except (TimeoutError, ValueError, ValidationError, RuntimeError):
                continue
        fallback = render_conclusion(task, result)
        return fallback.model_copy(update={"source": "fallback"})

    def _call_with_timeout(self, task: str, result: dict) -> str:
        user_prompt = json.dumps(
            {"task": task, "evidence": result}, ensure_ascii=False
        )
        assert self._llm is not None
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self._llm, _SYSTEM_PROMPT, user_prompt)
            try:
                return future.result(timeout=self._timeout)
            except FutureTimeout as exc:
                raise TimeoutError("analysis subagent timed out") from exc
