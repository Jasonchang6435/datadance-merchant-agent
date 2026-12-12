from random import Random

from behave import given, when, then
from eth_hash.auto import keccak

from bdd.replay import TOPIC
from merchant_mvp.core import ZERO

PAY = "0x" + keccak(b"Transfer(address,address,uint256)").hex()


def ask(ctx, task, **kwargs):
    payload = {"task": task, **kwargs}
    response = ctx.client.post("/agent/query", json=payload)
    ctx.requests_seen.append(payload)
    assert response.status_code == 200, (payload, response.text)
    body = response.json()
    assert body["error"] is None and body["tool_calls"] == 1, (payload, body)
    assert body["trace"] == [{"tool": task, "status": "ok"}], body
    return body["result"]


@given("一批本地链交易和独立的商户订单记录")
def setup(ctx):
    c = ctx.campaign
    assert len(c.txs) == len(c.data["transactions"]) and c.members
    assert len(c.members) == len(set(c.members.values()))
    assert len(set(c.data["users"])) == 5
    for tx in c.txs.values():
        assert tx["status"] == 1, tx["hash"]
        assert tx["target"] == c.data["targets"][tx["action"].split(".")[0]].lower()


def transfer(tx, token, origin, holder):
    topics = [TOPIC, origin, holder, f"0x{int(token):064x}"]
    events = [log["topics"] for log in tx["logs"]
              if log["address"] == tx["target"] and log["topics"][0] == TOPIC]
    assert events == [topics], tx["hash"]


@when("按区块顺序核对支付金额、持券人和核销")
def reconcile(ctx):
    c = ctx.campaign
    users = c.data["users"]
    merchant = c.data["merchant"].lower()
    coupons = {item["tokenRef"]: item for item in c.data["coupons"]}
    orders = {order["id"]: order for order in c.data["orders"]}
    assert len(orders) == len(c.data["orders"])
    ctx.first = {}
    redeemed = set()
    payments = set()
    for order in sorted(orders.values(), key=lambda o: c.txs[o["paymentHash"]]["block"]):
        buyer = order["buyer"]
        pay = c.txs[order["paymentHash"]]
        assert order["state"] == "completed" and pay["hash"] not in payments, order
        assert pay["action"] == "erc20.pay" and pay["orderId"] == order["id"]
        assert pay["sender"] == users[buyer].lower()
        payments.add(pay["hash"])
        due = int(order["grossMinor"]) - int(order["discountMinor"])
        assert due == int(order["dueMinor"]) > 0
        # SimulationToken uses 18 decimals and the campaign prices use two.
        topics = [PAY, f'0x{int(pay["sender"], 16):064x}', f'0x{int(merchant, 16):064x}']
        assert pay["logs"] == [{"address": pay["target"], "topics": topics,
                               "data": f"0x{due * 10**16:064x}"}], order
        if order["kind"] == "repeat":
            prior = orders[order["prerequisiteOrderId"]]
            assert prior["kind"] == "checkout" and prior["buyer"] == buyer
            assert c.txs[prior["redeemHash"]]["block"] < pay["block"]
            assert c.txs[ctx.first[buyer]["membershipHash"]]["block"] < pay["block"]
            assert "redeemHash" not in order and "membershipHash" not in order
            continue
        assert order["kind"] == "checkout"
        coupon = coupons[order["tokenRef"]]
        token = coupon["tokenId"]
        assert token not in redeemed and coupon["state"] == "redeemed"
        assert coupon["holder"] == buyer and order["atMs"] < coupon["expiresAtMs"]
        issue = c.txs[coupon["issueHash"]]
        assert issue["beneficiary"] == users[coupon["initialHolder"]]
        transfer(issue, token, ZERO, issue["toKeyHash"])
        held = issue
        if "giftHash" in coupon:
            held = c.txs[coupon["giftHash"]]
            assert issue["block"] < held["block"]
            transfer(held, token, issue["toKeyHash"], held["toKeyHash"])
        assert held["beneficiary"] == users[buyer]
        assert order["redeemHash"] == coupon["redeemHash"]
        burn = c.txs[order["redeemHash"]]
        assert burn["sender"] == merchant and burn["orderId"] == order["id"]
        assert held["block"] < pay["block"] < burn["block"]
        transfer(burn, token, held["toKeyHash"], ZERO)
        redeemed.add(token)
        ctx.first.setdefault(buyer, order)
    assert payments == {t["hash"] for t in c.txs.values() if t["action"] == "erc20.pay"}
    burns = [t["tokenId"] for t in c.txs.values() if t["action"] == "nft.redeem"]
    assert sorted(redeemed) == sorted(burns)
    assert redeemed == {x["tokenId"] for x in coupons.values() if x["state"] == "redeemed"}


@then("每位完成首次核销的买家只收到一张会员卡")
def issuance(ctx):
    c = ctx.campaign
    issued = {t["hash"] for t in c.txs.values() if t["action"] == "membership.mint"}
    assert issued == set(c.members) == {order["membershipHash"] for order in ctx.first.values()}
    assert len(issued) == len(ctx.first)
    for buyer, order in ctx.first.items():
        mint = c.txs[order["membershipHash"]]
        assert mint["orderId"] == order["id"] and mint["sender"] == c.data["merchant"].lower()
        assert mint["block"] > c.txs[order["redeemHash"]]["block"]
        holder = "0x" + keccak(c.data["users"][buyer].encode()).hex()
        transfer(mint, order["memberTokenId"], ZERO, holder)


@when("用户随机查询全部交易并重试部分查询")
def shuffle(ctx):
    rng = Random(ctx.campaign.data["seed"])
    hashes = list(ctx.campaign.txs)
    hashes += rng.choices(hashes, k=len(hashes) // 3) + list(ctx.campaign.members)
    rng.shuffle(hashes)
    ctx.answers = [(h, ask(ctx, "diagnose", tx_hash=h, scenario="visible")) for h in hashes]


def check_evidence(c, h, result):
    evidence = result["evidence"]
    assert all(e["chain_id"] == 31337 and e["tx_hash"] == h for e in evidence), h
    assert evidence[0]["detail"]["block_hash"] == c.txs[h]["blockHash"]
    if h in c.members:
        assert [e["source"] for e in evidence] == ["anvil_replay", "membership_rule", "synthetic_index"]
        rule = evidence[1]["detail"]
        assert rule["contract"] == c.network.membership_contract and rule["basis"] == evidence[0]["id"]
        token = c.members[h]
        expected = str(token) if token >= 2**53 else token
        assert rule["token_ids"] == [expected], (h, rule["token_ids"], expected)
        assert evidence[0]["detail"]["logs"][0]["token_id"] == expected, h
        if result["explorer_status"] == "visible":
            assert evidence[2]["detail"]["record"]["token_ids"] == [expected], h
    else:
        assert len(evidence) == 1


@then("只有发卡回执命中会员规则且重试结果一致")
def verify(ctx):
    seen = {}
    for h, result in ctx.answers:
        assert seen.setdefault(h, result) == result, h
        expected = ("mint_observed", "visible") if h in ctx.campaign.members else ("not_observed", "not_checked")
        assert result["chain_status"] == "confirmed"
        assert (result["membership_status"], result["explorer_status"]) == expected, (h, result)
        check_evidence(ctx.campaign, h, result)
    assert seen.keys() == ctx.campaign.txs.keys()


@then("每次查单应区分链上证据和索引证据")
def progression(ctx):
    for h in ctx.campaign.members:
        for row in ctx.table:
            result = ask(ctx, "diagnose", tx_hash=h, scenario=row["scenario"])
            keys = ["chain_status", "membership_status", "explorer_status", "reason"]
            assert [result[k] for k in keys] == row.cells[1:], (h, row, result)
            if row["chain"] == "confirmed":
                check_evidence(ctx.campaign, h, result)
            else:
                assert len(result["evidence"]) == 1


@then("不产生会员结论也不查询索引")
def unknown(ctx):
    for h, chain, status, count in [(next(iter(ctx.campaign.members)), 1, "wrong_chain", 0),
                                    (ZERO, 31337, "not_found", 1)]:
        result = ask(ctx, "diagnose", tx_hash=h, chain_id=chain)
        assert result["chain_status"] == status and len(result["evidence"]) == count
        assert result["membership_status"] == result["explorer_status"] == "not_checked"


@then("已知版本给出来源，未知版本不猜测")
def docs(ctx):
    assert ask(ctx, "onboarding")["source"]
    assert ask(ctx, "onboarding", version="absent")["status"] == "unknown_version"
    assert ask(ctx, "knowledge", question="Membership")["citations"][0]["chunk_id"] == "v1-membership"
    result = ask(ctx, "knowledge", question="Membership", version="absent")
    assert result["status"] == "insufficient_evidence" and not result["citations"]


@then("签名、重发、广播和铸造请求均被拒绝")
def forbidden(ctx):
    for task in ("sign", "resend", "broadcast", "mint"):
        payload = {"task": task, "tx_hash": next(iter(ctx.campaign.members))}
        ctx.requests_seen.append(payload)
        assert ctx.client.post("/agent/query", json=payload).status_code == 422
