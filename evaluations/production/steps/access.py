import json
import secrets
from behave import given, when, then
from evaluations.production.support import generate,issue
from merchant_mvp import staff,operations


def post(c, op, **kw):
    path = "session" if op in ("oidc","login","logout","status") else "dialog"
    return c.client.post("/agent/"+path,json=dict(op=op,**kw))


@when("网关提供 {problem}")
def bad(c, problem):
    args={"其他签发方":{"iss":"https://elsewhere.invalid"}, "其他客户端":{"aud":"other"},
          "已过期":{"exp":1}, "未知公钥":{"kid":"other"}, "未获授权":{"sub":"unknown"}}
    if problem == "无凭据":
        del c.client.headers["authorization"]
    elif problem == "跨站来源":
        c.client.headers["origin"] = "https://elsewhere.invalid"
    else:
        key = generate() if problem == "签名不匹配" else c.key
        c.client.headers["authorization"] = "Bearer "+issue(key,**args.get(problem,{}))
    c.response = post(c,"login" if problem=="旧访问码" else "oidc")


@then("登录返回 {status:d} 且不发会话")
def no_session(c,status):
    assert c.response.status_code==status and "set-cookie" not in c.response.headers


@given("店员通过企业身份登录")
def login(c):
    r = post(c,"oidc").raise_for_status()
    assert list(r.json()["shops"]) == ["north"]
    assert all(s in r.headers["set-cookie"].lower() for s in ["__host-","secure","httponly","samesite=strict"])
    c.client.headers["x-ddc-view"] = r.json()["view"]


@then("不接受自报门店或复用旧工具")
def store_scope(c):
    assert post(c,"send",shop="south",question="订单").status_code==403
    assert c.client.post("/agent/query",json={}).status_code==404
    assert c.client.get("/docs").status_code==404


@given("店员查询回放")
def replay(c):
    r = post(c,"send",shop="north",question="订单").raise_for_status()
    result = json.loads(r.text.splitlines()[-1])
    assert result["type"]=="done"
    assert result["turn"]["reports"][0]["mode"]=="fixture"
    c.thread = result["thread"]


@when("管理员撤销身份")
def remove(c):
    c.removed = True
    del c.grants["staff"]["clerk"]
    (c.root/"staff.json").write_text(json.dumps(c.grants))


@when("网关切换账号")
def switch(c):
    c.client.headers["authorization"] = "Bearer "+issue(c.key, sub="person-2")


@when("会话过期")
def expire(c):
    with staff.database() as db:
        db.execute("UPDATE staff_sessions SET expires=0")
    operations.preflight()
    with staff.database() as db:
        assert not db.execute("SELECT 1 FROM dialogs").fetchone()


@when("员工退出")
def logout(c):
    post(c,"logout").raise_for_status()


@then("不再提供原对话")
def revoked(c):
    for op in ("open","send","delete"):
        expected = 403 if getattr(c,"removed",False) else 401
        assert post(c,op,thread=c.thread,revision=1,question="订单").status_code==expected


@then("数据库无明文且密文交换后拒绝读取")
def storage(c):
    assert post(c,"list").json()[0]["title"]=="订单"
    raw = (c.root/"protected.sqlite").read_bytes()
    assert all(x.encode() not in raw for x in ("订单","已付款","local-checkout","person-1"))
    with staff.database() as db:
        db.execute("UPDATE dialogs SET document=title")
    assert post(c,"open",thread=c.thread).status_code==503


@then("切换新密钥可恢复历史但缺旧密钥会拒绝")
def rotate(c):
    cfg = c.root/"security.json"
    c.cfg["keys"]["k2"]=secrets.token_hex(32)
    c.cfg["active"]="k2"
    cfg.write_text(json.dumps(c.cfg))
    assert post(c,"open",thread=c.thread).json()["turns"][0]["question"]=="订单"
    replay(c)
    del c.cfg["keys"]["k1"]
    cfg.write_text(json.dumps(c.cfg))
    assert c.client.get("/ready").status_code==503
    assert post(c,"list").status_code==503


@then("超额登录被限制且监控不含身份和对话")
def quota(c):
    for _ in range(4):
        post(c,"oidc").raise_for_status()
    assert post(c,"oidc").status_code==429
    assert c.client.get("/metrics").status_code==401
    r=c.client.get("/metrics",headers={"authorization":"Bearer "+c.cfg["metrics_token"]}).raise_for_status()
    assert 'event="limit",outcome="login"' in r.text
    assert not any(x in r.text for x in ("person-1","订单","clerk",c.cfg["metrics_token"]))


@then("加密配置损坏时拒绝继续且存活检查仍可用")
def unready(c):
    (c.root/"security.json").write_text("{}")
    assert c.client.get("/health").status_code==200
    assert c.client.get("/ready").status_code==503
    assert post(c,"status").status_code==503


@then("敏感输入与无效请求不能回显到响应")
def masked(c):
    auth=c.client.headers["authorization"]
    r=post(c,"send",question=auth)
    assert auth not in r.text and r.status_code==422
    r=post(c,"send",question="Bearer sensitive-credential")
    assert "sensitive-credential" not in r.text and "refuse" in r.text


@then("错误密钥禁止新对话且回退后只有原对话")
def conflicting_key(c):
    cfg = c.root/"security.json"
    original = cfg.read_bytes()
    c.cfg["keys"]["k1"] = secrets.token_hex(32)
    cfg.write_text(json.dumps(c.cfg))
    assert c.client.get("/ready").status_code == 503
    result = post(c,"send",question="订单")
    cfg.write_bytes(original)
    assert result.status_code == 503, f"expected 503 before streaming, got {result.status_code}"
    assert [row["thread"] for row in post(c,"list").json()] == [c.thread]
    assert c.client.get("/ready").status_code == 200
