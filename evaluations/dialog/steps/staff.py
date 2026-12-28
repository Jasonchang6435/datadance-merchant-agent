import json
import os
from pathlib import Path
from unittest.mock import patch

from behave import given, when, then
import httpx

from merchant_mvp import staff, merchant_profile
from scripts.init_staff import provision


def call(c, op, **kw):
    return c.client.post("/agent/dialog", json={"op":op, **kw})


def login(c, employee):
    r = c.client.post("/agent/session", json={"op":"login","code":c.codes[employee]})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    info = r.json()
    assert "digest" not in r.text and "app_" not in r.text
    c.client.headers["x-ddc-view"] = info["view"]
    return info


@given("本机开启员工模式")
def staff_mode(c):
    c.thread, c.version = None, 0
    folder = Path(os.environ["MERCHANT_DIALOG_DIR"])/"test"
    provision(folder)
    c.codes = dict(x.split() for x in (folder/"login.txt").read_text().splitlines())
    c.path = folder/"staff.local.json"
    c.cfg = json.loads(c.path.read_text())
    c.row = {"appId":"app_north", "siteId":"0x"+"a"*64, "name":"测试门店", "private":"DO_NOT_SHOW"}
    c.cfg["shops"]["north"]["profile"] = {"app":c.row["appId"], "site":c.row["siteId"]}
    c.path.write_text(json.dumps(c.cfg))
    os.environ["MERCHANT_STAFF_FILE"] = str(c.path)
    fake = patch.object(merchant_profile.httpx, "get", return_value=httpx.Response(200,json={"code":0,"data":c.row}))
    c.remote = fake.start()
    c.add_cleanup(fake.stop)


@given("北岸员工已登录")
def clerk(c):
    assert list(login(c, "north-clerk")["shops"]) == ["north"]


@given("主管已登录")
def manager(c):
    assert set(login(c, "manager")["shops"]) == {"north","south"}


@then("未登录和错误访问码都被拒绝")
def denied(c):
    assert call(c,"list").status_code == 401
    assert c.client.get("/agent/fixtures").status_code == 401
    assert c.client.post("/agent/query",json={"task":"chat"}).status_code == 403
    assert c.client.post("/agent/session",json={"op":"login","code":"ddc_"+"z"*43}).status_code == 401
    assert call(c,"send",question="订单").status_code == 401


@then("请求南山店的 {op} 被拒绝")
def foreign(c, op):
    assert call(c,op,shop="south",thread=c.thread,revision=1,question="商户资料").status_code == 403
    assert not c.remote.called
    assert call(c,"open",thread=c.thread).is_success


@then("无法替换回放或指定其他应用")
def override(c):
    for opts, code in [({"checkout":"completed"},403), ({"app":"app_other"},422)]:
        assert call(c,"send",question="订单",options=opts).status_code == code
    assert not c.remote.called


@then("北岸未核销而南山已核销且历史分开")
def compare(c):
    def read(shop):
        return json.loads(call(c,"send",shop=shop,question="订单").text.splitlines()[-1])
    first = read("north")
    assert call(c,"list",shop="south").json() == []
    assert call(c,"open",shop="south",thread=first["thread"]).status_code == 404
    a,b = (e["turn"]["reports"][0]["result"] for e in [first,read("south")])
    assert a["order_id"] == b["order_id"] and a["status"] == "paid_pending_redeem" and b["status"] == "completed"


@then("两次都重新查询北岸绑定并且不展示多余字段")
def matched(c):
    assert c.remote.call_count == 2
    for args in c.remote.call_args_list:
        assert args.args == (merchant_profile.URL,) and args.kwargs["params"] == {"appId":"app_north"}
    assert "测试门店" in c.turn["answer"] and "DO_NOT_SHOW" not in str(c.turn)
    assert c.turn["reports"][0]["mode"] == "ddc_profile"


@then("南山商户资料不调用远端")
def unbound(c):
    r = call(c,"send",shop="south",question="商户资料")
    assert "没有绑定" in r.text and not c.remote.called


@when("商户服务返回 {failure}")
def failure(c,failure):
    if failure == "timeout":
        c.remote.side_effect = httpx.ReadTimeout("offline")
        return
    row = c.row.copy()
    if failure == "different_app":
        row["appId"] = "app_wrong"
    if failure == "different_site":
        row["siteId"] = "0x"+"b"*64
    if failure == "malformed":
        row["name"] = None
    c.remote.return_value = httpx.Response(200,json={"code":{"missing":404,"denied":403}.get(failure,0),"data":row})


@then("只报告资料问题 {reason}")
def verify_profile(c, reason):
    r, = c.turn["reports"]
    assert r["decision"] == "profile" and r["error"] == reason and r["tool_calls"] == 1
    assert not any(k in str(c.turn) for k in ("测试门店","DO_NOT_SHOW","已付款","local-checkout"))
    assert c.turn["explanation"] is None


@then("回答更短且保留支付和核销的区别")
def shorter(c):
    _, before, after = call(c,"open",thread=c.thread).json()["turns"]
    assert len(after["answer"]) < len(before["answer"])
    assert all(x in after["answer"] for x in ("付款","核销","请勿"))


@then("{action} 后不能继续读取旧会话")
def ended(c, action):
    old = c.client.cookies.get(staff.COOKIE)
    if action == "退出":
        assert c.client.post("/agent/session",json={"op":"logout"}).is_success
        c.client.cookies.clear()
        c.client.cookies.set(staff.COOKIE,old)
    if action == "切换员工":
        previous = c.client.headers["x-ddc-view"]
        login(c,"manager")
        assert call(c,"open",thread=c.thread).status_code == 404
        c.client.headers["x-ddc-view"] = previous
    if action == "撤销授权":
        del c.cfg["staff"]["north-clerk"]
        c.path.write_text(json.dumps(c.cfg))
    if action == "登录过期":
        with staff.database() as db:
            db.execute("UPDATE staff_sessions SET expires=0")
    assert call(c,"open",thread=c.thread).status_code == 401
    assert call(c,"send",thread=c.thread,revision=1,question="订单").status_code == 401
