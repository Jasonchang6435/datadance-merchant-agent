import os
from unittest.mock import patch

from behave import then, when

from bdd.ddc_samples import MembershipSample, TokenSample
from bdd.replay import Campaign
from merchant_mvp import agent, planner, workbench
from merchant_mvp import ddc_readonly as d


def query(ctx, **payload):
    response = ctx.client.post("/agent/query", json=payload).raise_for_status().json()
    assert response["error"] is None and response["tool_calls"] == 1, response
    assert response["trace"][-1] == {"tool": "analyze", "status": "ok"}
    ctx.report = response


@when("对账 {sample} 的 {side} 目标日志含 {field}")
def compare(ctx, sample, side, field):
    pair = sample == "membership"
    source = MembershipSample() if pair else TokenSample()
    source.setUp()
    if pair:
        manifest = {"pair": source.pair, "spec": source.spec}
        tx, height, block = source.pair["mint"], 2, "0x" + "aa"*32
        log, row = source.log, source.rows[0]
    else:
        manifest = workbench.MANIFEST
        receipt = source.rpc["eth_getTransactionReceipt"]
        receipt.update(transactionHash=d.EVENT_TX, to=d.TOKEN, contractAddress=None)
        source.detail["data"]["c_tx_hash"] = d.EVENT_TX
        tx, height, block = d.EVENT_TX, 42, receipt["blockHash"]
        log, row = receipt["logs"][0], source.logs["data"]["Rows"][0]
    target = log if side == "rpc" else row["c_logs"]
    if field != "absent":
        target.update(transactionHash=tx, blockNumber=hex(height), blockHash=block)
        if field != "consistent":
            target[field] = "0x19" if field == "blockNumber" else "0x" + "ff"*32

    def send(url, body, **kwargs):
        return source.send(url, body)

    # Neither upstream can access a network, even if routing regresses.
    with (patch.object(workbench, "MANIFEST", manifest),
          patch.object(workbench.membership, "post", side_effect=send),
          patch.object(d, "post", side_effect=send),
          patch.dict(os.environ, MERCHANT_DDC_READONLY="1")):
        query(ctx, task="reconcile", sample=sample, chain_id=44508)
    ctx.side = side


@then("对账必须给出 {expected} 且禁止重发")
def check_binding(ctx, expected):
    result = ctx.report["result"]
    assert not result["broadcast"] and not result["resend_allowed"]
    assert result["finality"] == "not_checked"
    if expected == "matched":
        assert result["outcome"] == expected
    else:
        assert result["outcome"] == "log_identity_conflict", result
        assert result["reason"] == expected and result["source"] == ctx.side
        assert "冲突" in ctx.report["conclusion"]["summary"]


def diagnose(ctx, task, scene, tx, chain):
    with patch.object(planner, "select_tool", return_value={"decision":"diagnose","model":"stub"}):
        query(ctx, task=task, scenario=scene, chain_id=chain, tx_hash=tx, question="会员卡查到了吗？")


@when("通过 {task} 选择 {scene} 场景")
def fixture(ctx, task, scene):
    info = ctx.client.get("/agent/fixtures").raise_for_status().json()
    assert scene in info["scenarios"]
    diagnose(ctx, task, scene, info["tx_hash"], info["chain_id"])


@when("通过 {task} 查询 {binding} 的首购发卡")
def receipt(ctx, task, binding):
    campaign = Campaign()
    tx = next(iter(campaign.members))
    if binding == "其他人":
        campaign.txs[tx]["logs"][0]["topics"][2] = "0x" + "df"*32
    with patch.object(agent, "service", campaign.service):
        diagnose(ctx, task, "visible", tx, 31337)


@then("商户结论应为 {expected} 且不能承诺到账或可用")
def conclusion(ctx, expected):
    report = ctx.report
    result, conclusion = report["result"], report["conclusion"]
    text = " ".join([conclusion["summary"], *conclusion["recommended_actions"], report.get("answer", "")])
    assert "已到账" not in text and "可正常使用" not in text, text
    if expected == "错链":
        assert result["chain_status"] == "wrong_chain" and result["evidence"] == []
        assert result["membership_status"] == result["explorer_status"] == "not_checked"
        assert "不支持" in text and "回执来自" not in text
        return
    status = {"身份匹配":"matched", "身份冲突":"mismatch", "身份未核实":"unverified"}[expected]
    assert result.get("recipient_status") == status
    if status == "mismatch":
        assert result["reason"] == "membership_recipient_mismatch"
        assert result["explorer_status"] == "not_checked" and "人工" in text
    else:
        assert result["explorer_status"] in ("visible", "behind")
    for message in [conclusion["summary"], report.get("answer", conclusion["summary"])]:
        assert {"unverified":"未核实目标", "matched":"接收者与订单一致", "mismatch":"接收者与订单不符"}[status] in message
