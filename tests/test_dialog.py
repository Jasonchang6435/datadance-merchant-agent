import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from merchant_mvp.api import app
from merchant_mvp import dialog_store, planner

PATH = "/agent/dialog"


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, MERCHANT_DIALOG_DIR=self.folder, MERCHANT_LANGFUSE_ENABLED="0"))
        self.client = self.enterContext(TestClient(app))
        self.client.post(PATH, json={"op": "list"})

    def send(self, q, **kwargs):
        r = self.client.post(PATH, json=dict(op="send", question=q, **kwargs))
        self.assertEqual(r.status_code, 200)
        return json.loads(r.text.splitlines()[-1])

    def test_owner_required_and_failed_model_never_reads(self):
        with TestClient(app) as stranger:
            self.assertEqual(stranger.post(PATH, json=dict(op="send", question="订单")).status_code, 401)
        with patch.object(planner, "select_tool", side_effect=TimeoutError):
            result = self.send("我的付款成功了吗？")
        report, = result["turn"]["reports"]
        self.assertEqual((report["decision"], report["tool_calls"]), ("timeout", 0))
        self.assertNotIn("已付款", result["turn"]["answer"])

    def test_expired_and_deleted_conversations_do_not_revive(self):
        saved = self.send("订单")
        with patch.object(dialog_store.time, "time", return_value=4000000000):
            self.assertEqual(self.client.post(PATH, json=dict(op="list")).json(), [])
        self.assertEqual(self.client.post(PATH, json=dict(op="open", thread=saved["thread"])).status_code, 404)

    def test_secret_rejected_before_model_or_history(self):
        q = "我的私钥是" + "f"*64
        with patch.object(planner, "select_tool") as model:
            result = self.send(q)
            model.assert_not_called()
        self.assertNotIn(q, str(result))
        self.assertNotIn(q.encode(), (Path(self.folder)/"dialogs.sqlite").read_bytes())

    def test_prior_topic_is_bounded_and_distinct_from_raw_history(self):
        first = self.send("订单")
        with patch.object(planner, "select_tool", return_value={"decision":"checkout","model":"test"}) as model:
            self.send("还有扣款吗？", thread=first["thread"], revision=1)
        model.assert_called_once_with("还有扣款吗？", "checkout")

    def test_missing_version_cannot_reuse_old_sdk_citations(self):
        with patch.object(planner,"select_tool",return_value={"decision":"knowledge","model":"test"}):
            initial = self.send("JsonRpcProvider 是干什么的？", options={"version":"fixture-v1"})
            follow = self.send("查看依据", thread=initial["thread"], revision=1)
            unknown = self.send("JsonRpcProvider 是干什么的？", options={"version":"unavailable"})
        self.assertIn("v1-rpc", follow["turn"]["answer"])
        self.assertNotIn("v1-rpc", unknown["turn"]["answer"])

    def test_delayed_save_cannot_overwrite_deleted_thread(self):
        box = dialog_store.Archive("a"*64, "north")
        doc = dialog_store.fresh({})
        self.assertTrue(box.save(doc, {"question":"demo"}))
        box.read(doc["thread"], 1, delete=True)
        self.assertFalse(box.save(doc, {"question":"late"}))
        self.assertEqual(box.index(), [])
