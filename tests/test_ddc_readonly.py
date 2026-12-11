import unittest
from copy import deepcopy

from merchant_mvp import ddc_readonly as d


class ReconciliationTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        log = {"address": d.TOKEN, "topics": ["0x" + "ab" * 32], "data": "0x02"}
        self.rpc = {
            "eth_chainId": d.CHAIN_ID,
            "eth_getBlockByNumber": {"number": "0x0", "hash": d.GENESIS},
            "eth_getTransactionReceipt": {
                "transactionHash": d.TX, "blockNumber": "0x2a", "blockHash": "0x" + "1a" * 32,
                "status": "0x1", "contractAddress": d.TOKEN, "logs": [log],
            },
        }
        self.detail = {"code": 0, "data": {"c_tx_hash": d.TX, "c_block": "42", "c_status": 1}}
        self.logs = {"code": 0, "data": {"Rows": [{"c_logs": deepcopy(log)}], "Total": 1, "Page": 0, "PageSize": 20}}

    def send(self, url, body):
        self.calls.append((url, body))
        if url == d.RPC:
            return {"jsonrpc": "2.0", "id": 1, "result": self.rpc[body["method"]]}
        if url == d.EXPLORE + "/transaction/of/hash/" + d.TX and body == {}:
            return self.detail
        if url == d.EXPLORE + "/logs/in/transaction/" + d.TX and body == {"page": 0}:
            return self.logs
        raise AssertionError("unexpected request")

    def test_match_is_not_finality(self):
        report = d.reconcile(self.send)
        self.assertEqual((report["outcome"], report["token_log_count"], report["finality"]), ("matched", 1, "not_checked"))
        self.assertFalse(report["broadcast"])
        self.assertEqual(len(self.calls), 5)

    def test_wrong_chain_stops_before_receipt(self):
        self.rpc["eth_chainId"] = "0xad9c"
        self.assertEqual(d.reconcile(self.send)["outcome"], "network_identity_unverified")
        self.assertEqual(len(self.calls), 1)

    def test_wrong_genesis_stops_before_receipt(self):
        self.rpc["eth_getBlockByNumber"]["hash"] = "0x" + "11" * 32
        self.assertEqual(d.reconcile(self.send)["outcome"], "network_identity_unverified")
        self.assertEqual(len(self.calls), 2)

    def test_empty_rpc_and_empty_index_are_distinct(self):
        self.detail["data"] = None
        self.assertEqual(d.reconcile(self.send)["outcome"], "explore_not_found_index_state_unknown")
        self.rpc["eth_getTransactionReceipt"] = None
        self.assertEqual(d.reconcile(self.send)["outcome"], "rpc_receipt_not_found")

    def test_business_401_is_not_missing(self):
        self.detail = {"code": 401, "data": None}
        result = d.reconcile(self.send)
        self.assertEqual((result["outcome"], result["reason"]), ("explore_unavailable", "explore_auth_required"))

    def test_empty_logs_are_not_index_lag(self):
        self.logs["data"].update(Rows=[], Total=0)
        self.assertEqual(d.reconcile(self.send)["outcome"], "log_evidence_incomplete_or_different_index_state_unknown")

    def test_duplicate_logs_cannot_pass_as_set(self):
        self.logs["data"]["Rows"] *= 2
        self.logs["data"]["Total"] = 2
        self.assertEqual(d.reconcile(self.send)["outcome"], "log_evidence_incomplete_or_different_index_state_unknown")

    def test_disagreeing_block_is_not_index_mismatch(self):
        self.detail["data"]["c_block"] = 43
        self.assertEqual(d.reconcile(self.send)["outcome"], "observations_differ_cause_unknown")

    def test_malformed_pagination_does_not_match(self):
        self.logs["data"]["Total"] = 2
        self.assertEqual(d.reconcile(self.send)["reason"], "incomplete_explore_pagination")

    def test_http_error_is_not_missing(self):
        def blocked(url, body):
            raise d.Unavailable("http_403")
        result = d.reconcile(blocked)
        self.assertEqual((result["outcome"], result["reason"]), ("rpc_unavailable", "http_403"))
