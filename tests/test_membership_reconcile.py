import unittest

from bdd.ddc_samples import MembershipSample
from scripts.membership import reconcile as m


class DoubleCheck(MembershipSample, unittest.TestCase):
    def verify(self):
        return m.reconcile(self.pair, self.spec, self.send)

    def test_matched_does_not_claim_finality(self):
        r = self.verify()
        self.assertEqual((r["outcome"],r["mint_logs"],r["finality"]), ("matched",1,"not_checked"))
        self.assertFalse(r["broadcast"])

    def test_compact_workbench_spec_checks_bytecode(self):
        import hashlib
        pinned = dict(self.spec)
        for key in ("creation", "runtime"):
            value = bytes.fromhex(pinned.pop(key)[2:])
            pinned[key + "_sha256"] = hashlib.sha256(value).hexdigest()
        self.assertEqual(m.reconcile(self.pair, pinned, self.send)["outcome"], "matched")
        self.runtime = "0x0000"
        self.assertEqual(m.reconcile(self.pair, pinned, self.send)["reason"], "wrong_runtime")
        pinned["creation_sha256"] = "0" * 64
        self.assertEqual(m.reconcile(self.pair, pinned, self.send)["reason"], "unexpected_transaction")

    def test_rejects_invalid_inputs_before_network(self):
        self.pair["mint"] = self.pair["deploy"]
        self.assertEqual(self.verify()["reason"],"same_transaction")
        self.pair["mint"] = "../"
        self.assertEqual(self.verify()["reason"],"invalid_hex")
        self.assertEqual(self.calls,[])

    def test_network_and_receipt_stop_early(self):
        self.genesis = "0x"+"33"*32
        self.assertEqual(self.verify()["reason"],"wrong_genesis")
        self.assertEqual(len(self.calls),2)
        self.genesis = m.GENESIS
        self.status = "0x0"
        self.assertEqual(self.verify()["reason"],"execution_failed")
        self.assertEqual(len(self.calls),5)

    def test_wrong_sender_and_code(self):
        self.caller = self.a
        self.assertEqual(self.verify()["reason"],"wrong_target_or_caller")
        self.caller = self.owner
        self.runtime = "0x"
        self.assertEqual(self.verify()["reason"],"wrong_runtime")
        self.assertTrue(all(url==m.RPC for url in self.calls))

    def test_missing_duplicate_and_denied(self):
        self.rows *= 2
        self.assertEqual(self.verify()["reason"],"logs_differ")
        self.rows.clear()
        self.assertEqual(self.verify()["reason"],"target_logs_missing")
        self.code = 403
        self.assertEqual(self.verify()["reason"],"explore_unavailable")
