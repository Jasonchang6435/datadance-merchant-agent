import unittest
from unittest.mock import Mock, patch

from bdd.ddc_samples import MembershipSample, TokenSample
from merchant_mvp import ddc_readonly as token
from merchant_mvp.analysis_subagent import render_conclusion
from merchant_mvp.core import MembershipService
from merchant_mvp.fixtures import FixturePorts, NETWORK, QUERY, HOLDER_HASH, service
from scripts.membership import reconcile as membership
from scripts.membership.log_identity import LogConflict, LogIdentity


class BindingTests(unittest.TestCase):
    def test_wrapper_conflict_overrides_correct_inner_metadata(self):
        for factory in (TokenSample, MembershipSample):
            case = factory()
            case.setUp()
            if factory is TokenSample:
                row = case.logs["data"]["Rows"][0]
                tx = token.TX
                run = lambda: token.reconcile(case.send)
            else:
                row = case.rows[0]
                tx = case.pair["mint"]
                run = lambda: membership.reconcile(case.pair, case.spec, case.send)
            row["c_logs"]["transactionHash"] = tx
            for key, bad in (("c_block", True), ("c_tx_hash", None), ("c_block_hash", "0x" + "cc"*32)):
                with self.subTest(adapter=factory.__name__, field=key):
                    row[key] = bad
                    result = run()
                    self.assertEqual(result["outcome"], "log_identity_conflict")
                    self.assertEqual(result["source"], "explore")
                    del row[key]

    def test_numeric_formats_and_partial_metadata(self):
        ref = LogIdentity("0x" + "aa"*32, "0x" + "bb"*32, 42)
        for height in (42, "42", "0x2a"):
            ref.check({"c_tx_hash": ref.tx.upper(), "c_block":height}, {"blockHash":ref.block_hash})
        for value in (None, True, 42.0, " 42", "42.0", "0x", "0x2b", -1):
            with self.assertRaisesRegex(LogConflict, "log_block_number_mismatch"):
                ref.check({}, {"blockNumber":value})

    def test_deployment_log_cannot_reuse_mint_hash(self):
        case = MembershipSample()
        case.setUp()

        def send(url, body):
            result = case.send(url, body)
            if body.get("method") == "eth_getTransactionReceipt" and body["params"] == [case.pair["deploy"]]:
                result["result"]["logs"] = [dict(case.log, transactionHash=case.pair["mint"])]
            return result

        report = membership.reconcile(case.pair, case.spec, send)
        self.assertEqual((report["stage"], report["reason"]), ("deploy_receipt", "log_transaction_mismatch"))

    def test_wrong_chain_scenario_does_not_read_ports(self):
        with patch.object(FixturePorts, "read") as read, patch.object(FixturePorts, "snapshot") as index:
            result = service("wrong_chain").diagnose(QUERY)
            self.assertEqual(result.chain_status, "wrong_chain")
            read.assert_not_called()
            index.assert_not_called()

    def test_only_matching_failure_can_skip_block_validation(self):
        for status, expected in [(0, "reverted"), (False, "unknown"), (1, "unknown")]:
            chain, index = Mock(), Mock()
            evidence = FixturePorts("visible").read(QUERY)
            del evidence.detail["block_number"]
            evidence.detail["receipt_status"] = status
            chain.read.return_value = evidence
            result = MembershipService(NETWORK, chain, index).diagnose(QUERY)
            self.assertEqual(result.chain_status, expected)
            index.snapshot.assert_not_called()

    def test_ambiguous_orders_are_not_recipient_claims(self):
        for case in ("extra", "undecodable", "wrong_token"):
            chain, index = Mock(), Mock()
            evidence = FixturePorts("visible").read(QUERY)
            logs = evidence.detail["logs"]
            if case == "wrong_token":
                logs[0]["token_id"] += 1
            else:
                logs.append(dict(logs[0], decode_status="decoded" if case == "extra" else "error"))
            chain.read.return_value = evidence
            result = MembershipService(NETWORK, chain, index,
                                       order_mints={QUERY.tx_hash: (7, HOLDER_HASH)}).diagnose(QUERY)
            self.assertEqual(result.recipient_status, "unverified")
            self.assertEqual(result.reason, "membership_order_ambiguous")
            self.assertIn("人工", render_conclusion("diagnose", result.to_dict()).recommended_actions[0])
            index.snapshot.assert_not_called()
