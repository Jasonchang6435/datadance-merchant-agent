import json
from copy import deepcopy
import unittest

from fastapi.testclient import TestClient

from merchant_mvp.agent import Inputs, ask, build_graph
from merchant_mvp.api import app
from merchant_mvp.checkout import FIXTURE, reconcile
from merchant_mvp.core import ZERO


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        data = json.loads(FIXTURE.read_text())
        self.order, self.a = data["order"], data["attempts"]
        self.pay, self.burn = self.a["pay"], self.a["redeem"]

    def review(self, *attempts):
        result = reconcile(self.order, attempts)
        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["resend_allowed"])

    def test_unbound_or_empty_journal_is_never_treated_as_unpaid(self):
        self.review()
        self.review(self.burn)
        self.review(dict(self.pay, orderId="elsewhere"))
        self.review(dict(self.pay, hash="0x" + "12" * 32))
        self.review(dict(self.pay, receipt={}))
        self.review(dict(self.pay, step="send"))
        self.order["chain"] = 1
        self.review(self.pay)

    def test_receipt_binding_and_exact_execution_status(self):
        for key, value in (("status", False), ("status", 2), ("chain", 1), ("chain", 31337.0),
                           ("sender", self.order["buyer"]),
                           ("target", self.order["currency"]), ("block", self.pay["receipt"]["block"]),
                           ("blockHash", ZERO), ("hash", self.pay["hash"])):
            with self.subTest(field=key, value=value):
                self.review(self.pay, dict(self.burn, receipt=dict(self.burn["receipt"], **{key: value})))

    def test_two_independent_signals_required_for_burn(self):
        logs = self.burn["receipt"]["logs"]
        for mutated in (logs[1:], logs[:1], logs + logs, [], [dict(logs[0], address=self.order["currency"]), logs[1]]):
            self.review(self.pay, dict(self.burn, receipt=dict(self.burn["receipt"], logs=mutated)))
        for index, log in enumerate(logs):
            for offset in range(len(log["topics"])):
                bad = deepcopy(self.burn)
                bad["receipt"]["logs"][index]["topics"][offset] = "0x" + "12" * 32
                self.review(self.pay, bad)

    def test_wrong_amount_buyer_or_merchant(self):
        for key, value in (("buyer", self.order["coupon"]), ("merchant", self.order["currency"]),
                           ("amount", "1"), ("token", "99"), ("holder", ZERO)):
            with self.subTest(key=key):
                order = dict(self.order, **{key: value})
                self.assertEqual(reconcile(order, [self.pay, self.burn])["status"], "review_required")

    def test_distinct_successes_are_not_duplicate_notifications(self):
        for original in (self.pay, self.burn):
            other = deepcopy(original)
            other["hash"] = other["receipt"]["hash"] = "0x" + "ab" * 32
            self.review(self.pay, self.burn, other)
            self.review(self.pay, self.burn, dict(other, receipt=None))
        conflicting = deepcopy(self.burn)
        conflicting["receipt"]["block"] += 1
        self.review(self.pay, self.burn, conflicting)

    def test_recovery_after_late_receipt_and_duplicate_revert(self):
        journal = [self.a["payFailed"], self.pay, self.a["redeemFailed"]]
        self.assertEqual(reconcile(self.order, journal)["status"], "paid_pending_redeem")
        journal.append(dict(self.burn, receipt=None))
        self.assertEqual(reconcile(self.order, journal)["status"], "redeem_pending")
        journal += [self.burn, self.a["duplicate"], self.pay]
        result = reconcile(self.order, journal)
        self.assertEqual((result["status"], result["reason"]), ("completed", "duplicate_reverted"))
        self.assertEqual([a["block"] for a in result["attempts"]], [6, 8, 9, 10, 11])
        self.assertEqual(result, reconcile(self.order, list(reversed(journal))))

    def test_untrusted_arguments_do_not_select_other_orders_or_supply_receipts(self):
        client = TestClient(app)
        body = dict(task="checkout", order_id=self.order["id"], scenario="paid")
        for change in ({"chain_id": 1}, {"order_id": "another"}, {"scenario": "send"}):
            response = client.post("/agent/query", json=body | change).json()
            self.assertEqual(response["error"], "invalid_tool_input")
            self.assertIsNone(response["result"])
        for change in ({"receipt": self.pay}, {"resend": True}, {"task": "redeem"}, {"task": "pay"}):
            self.assertEqual(client.post("/agent/query", json=body | change).status_code, 422)
        planner = lambda _: {"name": "checkout", "args": dict(chain_id=31337, order_id="another", scenario="paid")}
        response = ask(Inputs(**body), build_graph(planner))
        self.assertEqual(response["error"], "scope_mismatch")
        self.assertEqual(response["tool_calls"], 0)
