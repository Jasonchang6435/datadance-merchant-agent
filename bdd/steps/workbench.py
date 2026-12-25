import hashlib

from behave import when, then


@when("商户在源码库查询 {question}")
def lookup_source(ctx, question):
    config = ctx.client.get("/agent/fixtures").raise_for_status().json()
    payload = {"task": "knowledge", "version": config["sdk_version"], "question": question}
    ctx.requests_seen.append(payload)
    report = ctx.client.post("/agent/query", json=payload).raise_for_status().json()
    assert report["mode"] == "sdk_source" and report["tool_calls"] == 1
    assert report["trace"] == [{"tool": name, "status": "ok"} for name in ("knowledge", "analyze")]
    ctx.source = report


@then("第一条引用是固定版本的 {chunk}")
def verify_source(ctx, chunk):
    citation = ctx.source["result"]["citations"][0]
    assert citation["version"] == "0.4.0" and citation["chunk_id"] == chunk
    assert citation["sha256"] == hashlib.sha256(citation["excerpt"].encode()).hexdigest()
    assert chunk in ctx.source["conclusion"]["key_findings"]


@then("当前版本没有引用且结论提示证据不足")
def no_source(ctx):
    assert ctx.source["result"]["citations"] == []
    assert "证据不足" in ctx.source["conclusion"]["summary"]


@when("商户在离线工作台选择 {sample}")
def request_network(ctx, sample):
    ddc = ctx.client.get("/agent/fixtures").raise_for_status().json()["ddc"]
    assert not ddc["enabled"] and sample in ddc["hashes"]
    payload = {"task": "reconcile", "chain_id": ddc["chain_id"], "sample": sample}
    ctx.requests_seen.append(payload)
    ctx.rejection = ctx.client.post("/agent/query", json=payload)


@then("请求在调用工具前被拒绝")
def rejected(ctx):
    assert ctx.rejection.status_code == 422 and "ddc_sample_unavailable" in ctx.rejection.text
