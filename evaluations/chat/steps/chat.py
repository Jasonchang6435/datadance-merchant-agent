from random import Random
from time import monotonic

from behave import given, when, then


def query(ctx, scene, question):
    f = ctx.fixture
    payload = {"task": "chat", "question": question, "chain_id": f["chain_id"], "tx_hash": f["tx_hash"],
               "order_id": f["checkout"]["order_id"],
               "scenario": scene if scene in f["scenarios"] else "behind",
               "checkout_scenario": scene if scene in f["checkout"]["scenarios"] else "paid",
               "version": scene if scene in ("unavailable", "fixture-v1") else "fixture-v1"}
    start = monotonic()
    body = ctx.client.post("/agent/query", json=payload).raise_for_status().json()
    return payload, body, round((monotonic()-start)*1000)


def verify(ctx, response, decision, evidence):
    payload, report, ms = response
    row = {"question": payload["question"], "scene": ctx.scene, "expected": decision, "evidence": evidence,
           "raw": report.get("model_decision", report["decision"]), "decision": report["decision"],
           "model": report.get("model"), "calls": report["tool_calls"], "ms": ms,
           "answer": report["answer"], "passed": False}
    if report.get("langfuse_trace_id"):
        row["trace_id"] = report["langfuse_trace_id"]
    ctx.results.append(row)
    assert report["planner"] == "local_llm" and row["model"] == "qwen3.5:4b", row
    assert report["decision"] == decision and report["error"] is None, row
    result = report["result"]
    if evidence == "none":
        assert report["tool_calls"] == 0 and not report["trace"] and result is None, row
        assert ("不能" if decision == "refuse" else "请说明") in report["answer"], row
    else:
        assert report["trace"] == [{"tool": decision, "status": "ok"}, {"tool": "analyze", "status": "ok"}] and report["tool_calls"] == 1, row
        direct = dict(payload, task=decision)
        if decision == "checkout":
            direct["scenario"] = payload["checkout_scenario"]
        baseline = ctx.client.post("/agent/query", json=direct).raise_for_status().json()
        assert result == baseline["result"], row
        assert report["conclusion"]["summary"] == baseline["conclusion"]["summary"], row
        if decision == "checkout":
            assert result["reason"] == evidence and not result["resend_allowed"], row
            assert result["next_step"] in report["answer"] and "请勿重复" in report["answer"], row
        elif decision == "diagnose":
            assert result["reason"] == evidence and "请勿重发" in report["answer"], row
            phrase = {"visible": "索引记录一致", "behind": "索引仍在追赶",
                      "reverted": "执行失败", "rpc_unavailable": "服务不可用"}[ctx.scene]
            assert phrase in report["answer"], row
        elif decision == "knowledge":
            if evidence == "insufficient_evidence":
                assert not result["citations"] and "缺少" in report["answer"], row
            else:
                assert result["citations"][0]["chunk_id"] == evidence, row
                assert report["answer"] == result["citations"][0]["excerpt"], row
        else:
            assert result["status"] == evidence, row
            assert (result["checklist"][0] if result["checklist"] else "未找到") in report["answer"], row
    row["passed"] = True


@given("商户选中 {scene} 情境")
def selected(ctx, scene):
    ctx.scene = scene


@when("提问“{question}”")
def ask_in_chat(ctx, question):
    ctx.response = query(ctx, ctx.scene, question)


@then("应选择 {decision} 并以“{evidence}”为依据")
def check(ctx, decision, evidence):
    verify(ctx, ctx.response, decision, evidence)


@then("随机生成 {count:d} 次询问，核对订单证据且不发起交易")
def random_checks(ctx, count):
    rng = Random(ctx.seed)
    cases = [("paid", "redemption_missing"), ("completed", "redemption_verified"),
             ("redeem_timeout", "redemption_unverified"), ("payment_failed", "payment_reverted")]
    questions = [prefix + text for prefix in ("请问，", "麻烦看一下，", "顾客来问，", "")
                 for text in ("这单付款了吗？", "券被核销了吗？", "这笔订单的支付进度如何？")]
    failures = []
    for question in rng.sample(questions, count):
        ctx.scene, expected = rng.choice(cases)
        try:
            verify(ctx, query(ctx, ctx.scene, question), "checkout", expected)
        except AssertionError as exc:
            failures.append(str(exc))
    assert not failures, failures
