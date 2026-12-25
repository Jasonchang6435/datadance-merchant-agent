"""Check the production Next.js entry point, its proxy, and FastAPI graph."""
import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:3000"

def read(path, body=None):
    req = Request(base + path, data=json.dumps(body).encode() if body else None,
                  headers={"Content-Type":"application/json"})
    with urlopen(req, timeout=8) as resp:
        return resp.read()

for i in range(45):
    try:
        fixtures = json.loads(read("/api/agent/fixtures"))
        break
    except (HTTPError, URLError, TimeoutError):
        if i == 44:
            raise
        time.sleep(1)

assert "商户工作台" in read("/").decode()
cases = {}
for name in ("behind", "unknown", "mismatch", "visible"):
    result = json.loads(read("/api/agent/query", {
        "task":"diagnose", "chain_id":fixtures["chain_id"], "tx_hash":fixtures["tx_hash"], "scenario": name,
    }))
    assert result["mode"] == "fixture"
    assert result["trace"] == [{"tool":"diagnose","status":"ok"},{"tool":"analyze","status":"ok"}]
    state = result["result"]["explorer_status"]
    assert state == {"behind":"behind","unknown":"unknown","mismatch":"mismatch","visible":"visible"}[name], (name,state)
    assert {"fixture.chain", "fixture.explorer"} <= {e["id"] for e in result["result"]["evidence"]}
    if name in ("visible", "behind"):
        assert result["result"]["recipient_status"] == "unverified"
        assert "未核实目标" in result["conclusion"]["summary"]
    cases[name] = state

wrong = json.loads(read("/api/agent/query", {
    "task": "diagnose", "chain_id": fixtures["chain_id"],
    "tx_hash": fixtures["tx_hash"], "scenario": "wrong_chain",
}))
assert wrong["result"]["chain_status"] == "wrong_chain" and not wrong["result"]["evidence"]
assert "不支持" in wrong["conclusion"]["summary"]

checkout = fixtures["checkout"]
for scene, expected in (("paid", "paid_pending_redeem"), ("duplicate", "completed")):
    report = json.loads(read("/api/agent/query", {
        "task": "checkout", "chain_id": fixtures["chain_id"],
        "order_id": checkout["order_id"], "scenario": scene,
    }))
    assert report["trace"] == [{"tool": "checkout", "status": "ok"}, {"tool": "analyze", "status": "ok"}]
    assert report["result"]["status"] == expected
    assert report["result"]["resend_allowed"] is False

onboard = json.loads(read("/api/agent/query", {"task":"onboarding","version":"fixture-v1"}))
assert onboard["result"]["source"] == "fixture://sdk/fixture-v1"
knowledge = json.loads(read("/api/agent/query", {"task":"knowledge","version":"fixture-v1","question":"JsonRpcProvider"}))
assert knowledge["result"]["citations"][0]["chunk_id"]=="v1-rpc"
assert fixtures["ddc"]["chain_id"] == 44508
assert set(fixtures["ddc"]["hashes"]) == {"membership", "event", "deployment"}
no_hit = json.loads(read("/api/agent/query", {
    "task":"knowledge", "version":fixtures["sdk_version"], "question":"xyz123",
}))
assert no_hit["mode"] == "sdk_source" and no_hit["result"]["citations"] == []
assert no_hit["conclusion"]["source"] == "rule"

try:
    read("/api/agent/query", {"task":"broadcast"})
except HTTPError as exc:
    assert exc.code == 422
else:
    raise AssertionError("write request was not rejected")
print(json.dumps({"mode":"fixture","explorer_cases":cases,"sdk_source":onboard["result"]["source"],"write_request_http":422},indent=2))
