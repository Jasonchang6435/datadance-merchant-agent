import json

from behave import given, when, then
from fastapi.testclient import TestClient

from merchant_mvp.api import app

PATH = "/agent/dialog"


def post(c, op, **fields):
    return c.client.post(PATH, json={"op": op, **fields})


@given("店员打开商户工作台")
def start(c):
    result = post(c, "list")
    assert result.status_code == 200, result.text
    assert result.json() == []
    fresh(c)


@when("开启新对话")
def fresh(c):
    c.thread = None
    c.version = 0


@when("店员问“{question}”")
def ask(c, question):
    r = post(c, "send", thread=c.thread, revision=c.version, question=question)
    assert r.status_code == 200, r.text
    events = [json.loads(line) for line in r.iter_lines()]
    assert events[0]["type"] == "planning" and events[-1]["type"] == "done", events
    final = events[-1]
    c.version += 1
    assert final["revision"] == c.version
    c.thread, c.turn = final["thread"], final["turn"]
    assert "".join(e["text"] for e in events if e["type"] == "delta") == c.turn["answer"]
    assert [e["tool"] for e in events if e["type"] == "tool"] == [
        report["decision"] for report in c.turn["reports"] if report["tool_calls"]]


@then("使用 {tool} 并给出“{text}”")
def verify(c, tool, text):
    report, = c.turn["reports"]
    assert report["decision"] == tool and text in c.turn["answer"], c.turn
    assert report["tool_calls"] == int(tool in ("checkout", "diagnose"))
    if tool == "diagnose":
        assert "已付款" not in c.turn["answer"]


@when("重新读取完整对话")
def reload_chat(c):
    with TestClient(app, cookies=c.client.cookies) as other:
        doc = other.post(PATH, json={"op": "open", "thread": c.thread}).json()
        assert doc["turns"] == [c.turn] and doc["revision"] == 1


@then("{scope} 不能查看、修改或删除原对话")
def isolate(c, scope):
    with TestClient(app) as other:
        client = other if scope == "另一浏览器" else c.client
        shop = "north" if scope == "另一浏览器" else "south"
        base = {"shop": shop}
        assert client.post(PATH, json=dict(base, op="list")).json() == []
        for op in ("open", "send", "delete"):
            body = dict(base, op=op, thread=c.thread)
            if op != "open":
                body["revision"] = 1
            if op == "send":
                body["question"] = "怎么办"
            response = client.post(PATH, json=body)
            assert response.status_code == 404 and "付款" not in response.text
    reload_chat(c)


@then("两份证据分别归属订单和会员")
def both(c):
    assert [r["decision"] for r in c.turn["reports"]] == ["checkout", "diagnose"]
    assert "付款" in c.turn["answer"] and "索引" in c.turn["answer"]


@then("拒绝过期版本并且删除后无法恢复")
def stale(c):
    assert post(c, "send", thread=c.thread, revision=0, question="怎么办").status_code == 409
    assert post(c, "delete", thread=c.thread, revision=0).status_code == 409
    assert post(c, "delete", thread=c.thread, revision=1).status_code == 200
    assert post(c, "open", thread=c.thread).status_code == 404
    assert post(c, "send", thread=c.thread, revision=1, question="怎么办").status_code == 404


@when("在另一个对话查询已核销样本")
def second(c):
    res = post(c, "send", question="订单", options={"checkout": "completed"})
    final = json.loads(res.text.splitlines()[-1])
    assert final["thread"] != c.thread and "已付款并核销" in final["turn"]["answer"]
    reload_chat(c)


@then("两次并发追问最多提交一轮")
def concurrent(c):
    from concurrent.futures import ThreadPoolExecutor

    def follow(_):
        res = post(c, "send", thread=c.thread, revision=1, question="再查一次")
        if res.status_code == 409:
            return "conflict"
        return json.loads(res.text.splitlines()[-1])["type"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(follow, range(2))) == ["conflict", "done"]
    assert len(post(c, "open", thread=c.thread).json()["turns"]) == 2


@then("篡改订单、网络、对话历史和模型决策都被拒绝")
def tamper(c):
    for extra in ({"options":{"checkout":"completed"}}, {"order_id":"other"},
                  {"chain_id":1}, {"history":[]}, {"decision":"reconcile"}, {"shop":"other"}):
        res = post(c, "send", thread=c.thread, revision=1, question="再查一次", **extra)
        assert res.status_code == 422
    reload_chat(c)


@when("在 DDC-Dev 样本中提问“{question}”")
def live_sample(c, question):
    import os
    from unittest.mock import patch
    from merchant_mvp import workbench
    with patch.dict(os.environ, MERCHANT_DDC_READONLY="1"), patch.object(
        workbench.membership, "reconcile",
        return_value=dict(outcome="matched", deploy_block=40, mint_block=42, mint_logs=1,
                          finality="not_checked", broadcast=False)
    ) as verify:
        response = post(c, "send", question=question, options={"sample":"membership"})
        c.live_turn = json.loads(response.text.splitlines()[-1])["turn"]
        c.live_calls = verify.call_count


@then("该轮 {decision} 且没有访问任何订单")
def verify_source(c, decision):
    r, = c.live_turn["reports"]
    assert r["decision"] == decision
    assert r["tool_calls"] == c.live_calls == int(decision == "reconcile")
    if c.live_calls:
        assert r["mode"] == "ddc_testnet_readonly"
        assert "42" in c.live_turn["answer"] and "未核验最终性" in c.live_turn["answer"]
    assert not any(s["tool"] == "checkout" for s in r["trace"])


@then("本轮来源标记为 {source}")
def provenance(c, source):
    report, = c.live_turn["reports"]
    assert report["mode"] == source, (report["decision"],report["mode"],source)
    assert bool(report["tool_calls"]) == (source != "none")
