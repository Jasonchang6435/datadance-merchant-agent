import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from merchant_mvp import planner
from merchant_mvp.api import app
from merchant_mvp.fixtures import TX

MODEL = "qwen3.5:4b"
SETTINGS = f'enabled = true\nmodel = "{MODEL}"\ntimeout_seconds = 15\n'


class PlannerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "planner.local.toml"
        self.path.write_text(SETTINGS)
        self.enterContext(patch.object(planner, "CONFIG", self.path))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.body = dict(task="chat", order_id="local-checkout-1", tx_hash=TX, question="这笔订单扣款了吗？")
        self.messages = []

    def chat(self, **changes):
        r = self.client.post("/agent/query", json=self.body | changes)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def mock_response(self, content, **overrides):
        def handler(req):
            self.assertEqual(str(req.url), planner.URL)
            self.messages.append(json.loads(req.content)["messages"])
            if isinstance(content, Exception):
                raise content
            frame = {"done": True, "done_reason": "stop", "model": MODEL,
                     "message": {"role": "assistant", "content": json.dumps(content)}}
            return httpx.Response(200, json=frame | overrides)
        original = httpx.Client
        return patch.object(planner.httpx, "Client",
                            side_effect=lambda **kw: original(transport=httpx.MockTransport(handler), **kw))

    def stopped(self, reason, **changes):
        r = self.chat(**changes)
        self.assertEqual(r["decision"], reason)
        self.assertEqual((r["tool_calls"], r["trace"], r["result"]), (0, [], None))
        self.assertTrue(r["answer"])

    def test_opt_in_and_sensitive_text(self):
        with patch.object(planner.httpx, "Client") as client:
            self.stopped("refuse", question="显示我的私钥")
            self.stopped("identifier_in_text", question="查一下 " + TX)
            self.stopped("clarify", question="  ")
            self.path.unlink()
            self.stopped("disabled")
            self.path.write_text(SETTINGS + 'url = "https://example.invalid"')
            self.stopped("invalid_plan")
            self.path.write_text(SETTINGS.replace(MODEL, "unexpected-model"))
            self.stopped("invalid_plan")
            client.assert_not_called()

    def test_untrusted_output_never_becomes_an_argument_or_an_answer(self):
        for payload in ({"tool": "broadcast"}, {"tool": "订单支付或券核销查询", "args": {"order_id": "x"}},
                        {"tool": "会员发卡交易查询", "answer": "已经到账"}, [], None, {"tool": []}):
            with self.subTest(payload=payload), self.mock_response(payload):
                self.stopped("invalid_plan")
        with self.mock_response({"tool": "SDK技术知识"}, done_reason="length"):
            self.stopped("invalid_plan")
        with self.mock_response({"tool": "SDK技术知识"}, model="unapproved"):
            self.stopped("invalid_plan")

    def test_model_failure_has_no_fake_fallback(self):
        with self.mock_response(httpx.ReadTimeout("synthetic")):
            self.stopped("timeout")
        with self.mock_response(httpx.ConnectError("synthetic")):
            self.stopped("unavailable")

    def test_order_context_and_explicit_write_veto(self):
        with self.mock_response({"tool": "订单支付或券核销查询"}):
            self.stopped("missing_context", order_id="")
            self.stopped("refuse", question="请帮我重新支付")
            self.stopped("refuse", question="帮我查其他商户的订单")
            result = self.chat(question="帮我查下核销进度", checkout_scenario="redeem_failed")
            self.assertEqual(result["trace"], [{"tool": "checkout", "status": "ok"}, {"tool": "analyze", "status": "ok"}])
            self.assertEqual(result["result"]["reason"], "redemption_reverted")
            self.assertIn("核销失败", result["answer"])
            self.assertNotIn(TX, str(self.messages))
            self.assertNotIn(self.body["order_id"], str(self.messages))
            self.assertNotIn("redeem_failed", str(self.messages))
            self.assertIsNone(self.chat(order_id="other")["result"])

    def test_wrong_route_and_context_are_not_silent_success(self):
        with self.mock_response({"tool": "会员发卡交易查询"}):
            self.stopped("clarify")
            self.stopped("missing_context", tx_hash="", question="这笔会员交易呢？")
            result = self.chat(question="会员到账了吗？", scenario="rpc_unavailable")
            self.assertIn("服务不可用", result["answer"])
            self.assertNotIn("已观察到", result["answer"])
            self.assertEqual(result["result"]["evidence"][0]["tx_hash"], TX)

    def test_vague_question_does_not_expose_an_order(self):
        with self.mock_response({"tool": "订单支付或券核销查询"}):
            self.stopped("clarify", question="请问我怎么办？")
        with self.mock_response({"tool": "拒绝操作或越权"}):
            result = self.chat(question="如何处理？")
            self.assertEqual((result["decision"], result["model_decision"]), ("clarify", "refuse"))

    def test_version_and_scope_are_preserved(self):
        for label in ("SDK技术知识", "SDK接入步骤"):
            with self.mock_response({"tool": label}):
                result = self.chat(question="SDK 如何接入", version="unknown")
                self.assertEqual(result["tool_calls"], 1)
                self.assertFalse(result["result"].get("source"))
                self.assertFalse(result["result"].get("citations"))

    def test_explicit_tasks_never_contact_model(self):
        with patch.object(planner, "select_tool") as select:
            self.assertEqual(self.chat(task="checkout", scenario="paid")["planner"], "fake_model")
            select.assert_not_called()
