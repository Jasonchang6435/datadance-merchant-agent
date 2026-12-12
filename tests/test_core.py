import json
import subprocess
import sys
import unittest
from unittest.mock import Mock
from dataclasses import replace
from merchant_mvp.core import MembershipService, Query, onboarding
from merchant_mvp.fixtures import NETWORK, QUERY, FixturePorts, fixture_query, service

CASES = {
    "behind": ("confirmed", "mint_observed", "behind"),
    "unknown": ("confirmed", "mint_observed", "unknown"),
    "mismatch": ("confirmed", "mint_observed", "mismatch"),
    "visible": ("confirmed", "mint_observed", "visible"),
    "reverted": ("reverted", "not_checked", "not_checked"),
    "pending": ("pending", "not_checked", "not_checked"),
    "not_found": ("not_found", "not_checked", "not_checked"),
    "wrong_chain": ("wrong_chain", "not_checked", "not_checked"),
    "undecodable": ("confirmed", "unknown", "not_checked"),
    "other_contract": ("confirmed", "not_observed", "not_checked"),
    "abi_unknown": ("confirmed", "unknown", "not_checked"),
    "confirming": ("confirming", "not_checked", "not_checked"),
    "explorer_unavailable": ("confirmed", "mint_observed", "unknown"),
    "index_fork": ("confirmed", "mint_observed", "unknown"),
    "rpc_unavailable": ("unavailable", "not_checked", "not_checked"),
    "unmatched_receipt": ("unknown", "not_checked", "not_checked"),
    "burn": ("confirmed", "not_observed", "not_checked"),
    "not_canonical": ("unknown", "not_checked", "not_checked"),
    "wrong_stream": ("confirmed", "mint_observed", "unknown"),
}


class CaseTests(unittest.TestCase):
    def test_wrong_chain_never_calls_ports(self):
        port = Mock()
        result = MembershipService(NETWORK, port, port).diagnose(replace(QUERY, chain_id=1))
        self.assertEqual(result.reason, "unsupported_chain")
        self.assertEqual(port.mock_calls, [])

    def test_no_index_check_without_matching_mint(self):
        port = Mock()
        MembershipService(NETWORK, FixturePorts("other_contract"), port).diagnose(QUERY)
        self.assertEqual(port.mock_calls, [])

    def test_hash_cannot_leak_fixture_transaction(self):
        result = service("behind").diagnose(Query(31337, "0x" + "99" * 32))
        self.assertEqual(result.chain_status, "not_found")
        self.assertEqual(len(result.evidence), 1)
        self.assertNotIn("logs", result.evidence[0].detail)

    def test_zero_token_cannot_prove_membership(self):
        receipt = FixturePorts("visible").read(QUERY)
        receipt.detail["logs"][0]["token_id"] = 0
        chain, index = Mock(), Mock()
        chain.read.return_value = receipt
        result = MembershipService(NETWORK, chain, index).diagnose(QUERY)
        self.assertEqual((result.membership_status, result.explorer_status), ("unknown", "not_checked"))
        index.snapshot.assert_not_called()

    def test_existing_record_requires_membership_stream(self):
        for stream in (None, "token_transfers"):
            snapshot = FixturePorts("visible").snapshot(QUERY)
            snapshot.detail["stream"] = stream
            index = Mock()
            index.snapshot.return_value = snapshot
            result = MembershipService(NETWORK, FixturePorts("visible"), index).diagnose(QUERY)
            self.assertEqual((result.membership_status, result.explorer_status), ("mint_observed", "unknown"))
            self.assertEqual(result.reason, "unverified_membership_stream")

    def test_chain_validation(self):
        for value in (0, -1, True, "31337"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Query(value, QUERY.tx_hash)

    def test_versions_do_not_silently_fallback(self):
        p = FixturePorts("behind")
        self.assertNotEqual(onboarding("fixture-v1", p)["checklist"],
                            onboarding("fixture-v2", p)["checklist"])
        unknown = onboarding("production-v9", p)
        self.assertEqual(unknown["status"], "unknown_version")
        self.assertEqual(unknown["checklist"], [])

    def test_cli_real_entrypoint(self):
        proc = subprocess.run([sys.executable, "-m", "merchant_mvp.cli", "demo"],
                              check=True, capture_output=True, text=True)
        out = json.loads(proc.stdout)
        self.assertEqual([out[s]["explorer_status"] for s in out], ["behind", "unknown", "mismatch"])
        self.assertTrue(all(row["mode"] == "fixture" for row in out.values()))

    def test_mismatch_requires_matching_canonical_hash(self):
        result = service("index_fork").diagnose(QUERY)
        self.assertEqual(result.reason, "canonical_block_match_unverified")

    def test_behind_keeps_evidence_separate(self):
        result = service("behind").diagnose(QUERY)
        self.assertEqual([e.id for e in result.evidence],
                         ["fixture.chain", "rule.membership-mint", "fixture.explorer"])
        self.assertEqual(result.evidence[1].detail["token_ids"], [7])


def scenario_test(name, expected):
    def check(self):
        result = service(name).diagnose(fixture_query(name))
        self.assertEqual((result.chain_status, result.membership_status, result.explorer_status),
                         expected)
        self.assertEqual(result.mode, "fixture")
    return check


for name, expected in CASES.items():
    setattr(CaseTests, f"test_scenario_{name}", scenario_test(name, expected))

