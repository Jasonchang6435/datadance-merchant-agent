import hashlib
import unittest
from unittest.mock import patch
from merchant_mvp.agent import Inputs, ask


class SDKTests(unittest.TestCase):
    @patch("merchant_mvp.model_evidence.select", side_effect=lambda q, result: result)
    def test_real_sdk_paths(self, _select):
        for query, uid in [("mintMembership 参数", "sdk-mint"), ("会员总量", "sdk-supply"),
                           ("部署会员合约", "sdk-deploy"), ("创建快照", "sdk-snapshot"),
                           ("交易哈希", "sdk-receipt"), ("JsonRpcProvider", "sdk-init")]:
            with self.subTest(query=query):
                out = ask(Inputs(task="knowledge", version="0.4.0", question=query))
                self.assertEqual(out["mode"], "sdk_source")
                top = out["result"]["citations"][0]
                self.assertEqual(top["chunk_id"], uid)
                self.assertIn("/38cc6ac5ee841f02b1825021f93c8d4ea7ae8f53/", top["source"])
                self.assertEqual(top["sha256"], hashlib.sha256(top["excerpt"].encode()).hexdigest())

    def test_no_evidence_or_wrong_version(self):
        for question, version in [("xyz123", "0.4.0"), ("mintMembership", "0.4.1")]:
            out = ask(Inputs(task="knowledge", version=version, question=question))
            self.assertEqual(out["result"]["citations"], [])
