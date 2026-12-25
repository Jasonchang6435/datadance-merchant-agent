import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from merchant_mvp import agent, workbench
from merchant_mvp.api import app


class Workbench(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.dict(os.environ, MERCHANT_DDC_READONLY="1"))
        self.payload = {"task": "reconcile", "sample": "event", "chain_id": 44508}

    @patch("merchant_mvp.workbench.token.post")
    def test_explicit_samples_only(self, post):
        for update in ({"sample": "custom"}, {"chain_id": 31337}, {"tx_hash": workbench.token.TX},
                       {"task": "chat"}, {"sample": None}, {"url": "https://example.org"}):
            response = self.client.post("/agent/query", json=self.payload | update)
            self.assertEqual(response.status_code, 422)
        post.assert_not_called()

    @patch("merchant_mvp.workbench.token.post")
    def test_cannot_swap_sample(self, post):
        graph = agent.build_graph(lambda _: {"name": "reconcile", "args": {"sample": "deployment"}})
        report = agent.ask(agent.Inputs(**self.payload), graph)
        self.assertEqual(report["error"], "scope_mismatch")
        post.assert_not_called()

    @patch("merchant_mvp.workbench.token.post")
    def test_failure_does_not_require_block_or_explore(self, post):
        token = workbench.token
        post.side_effect = [dict(jsonrpc="2.0", id=1, result=value) for value in (
            token.CHAIN_ID, {"number": "0x0", "hash": token.GENESIS},
            {"transactionHash": token.EVENT_TX, "status": "0x0"})]
        report = self.client.post("/agent/query", json=self.payload).json()
        self.assertEqual(report["mode"], "ddc_testnet_readonly")
        self.assertEqual(report["result"]["outcome"], "receipt_execution_failed")
        self.assertFalse(report["result"]["resend_allowed"])
        self.assertIn("执行失败", report["conclusion"]["summary"])
        self.assertEqual(post.call_count, 3)

    @patch("merchant_mvp.workbench.membership.post")
    def test_pair_network_mismatch_stops_before_receipts(self, post):
        post.return_value = dict(jsonrpc="2.0", id=1, result="0x1")
        report = self.client.post("/agent/query", json=self.payload | {"sample": "membership"}).json()
        self.assertEqual(report["result"]["reason"], "wrong_chain")
        self.assertFalse(report["result"]["broadcast"])
        self.assertEqual(post.call_count, 1)

    @patch("merchant_mvp.planner.decide", return_value={"decision": "knowledge"})
    @patch("merchant_mvp.model_evidence.select", side_effect=lambda question, result: result)
    def test_chat_preserves_sdk_version_and_conclusion(self, select, decide):
        report = agent.ask(agent.Inputs(task="chat", version="0.4.0", question="mintMembership 参数"))
        self.assertEqual(report["mode"], "sdk_source")
        self.assertEqual(report["answer"], report["result"]["citations"][0]["excerpt"])
        self.assertIn("sdk-mint", report["conclusion"]["key_findings"])
        self.assertEqual(report["tool_calls"], 1)
