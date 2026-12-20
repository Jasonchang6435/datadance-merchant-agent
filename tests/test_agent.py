import unittest

from fastapi.testclient import TestClient

from merchant_mvp.agent import Inputs, ask, build_graph, BUDGET
from merchant_mvp.api import app
from merchant_mvp.fixtures import TX

class GraphTests(unittest.TestCase):
    def test_diagnosis_matches_deterministic_core(self):
        client = TestClient(app)
        for case in ("behind", "unknown", "mismatch", "visible", "rpc_unavailable"):
            inputs = {"chain_id": 31337, "tx_hash": TX, "scenario": case}
            with self.subTest(case=case):
                expected = client.post("/cases/diagnose", json=inputs).json()
                actual = client.post("/agent/query", json={"task": "diagnose", **inputs}).json()
                self.assertEqual(actual["result"], expected)
                self.assertEqual(actual["trace"], [{"tool":"diagnose","status":"ok"},{"tool":"analyze","status":"ok"}])

    def test_doc_version_does_not_fall_back(self):
        report = ask(Inputs(task="onboarding", version="unknown"))
        self.assertIsNone(report["result"]["source"])

    def test_unknown_or_write_tool_refused(self):
        for name in ("broadcast", "diagnose", ["onboarding"]):
            report = ask(Inputs(task="onboarding"), build_graph(lambda _: {"name": name, "args": {}}))
            self.assertEqual(report["error"], "tool_not_allowed")
            self.assertEqual(report["tool_calls"], 0)

    def test_planner_cannot_change_version(self):
        report = ask(Inputs(task="onboarding"), build_graph(lambda _: {"name":"onboarding","args":{"version":"fixture-v2"}}))
        self.assertEqual(report["error"], "scope_mismatch")
        self.assertIsNone(report["result"])

    def test_budget_declines_before_planning(self):
        graph = build_graph(lambda _: self.fail("planner must not run"))
        end = graph.invoke({"request": Inputs(task="onboarding"), "calls": BUDGET, "trace": []})
        self.assertEqual(end["error"], "budget_exhausted")

    def test_timeout_cannot_manufacture_result(self):
        class SlowTool:
            def invoke(self, _):
                raise TimeoutError
        report = ask(Inputs(task="onboarding"), build_graph(tools={"onboarding": SlowTool()}))
        self.assertEqual(report["error"], "tool_timeout")
        self.assertIsNone(report["result"])

    def test_request_rejects_extra_fields(self):
        resp = TestClient(app).post("/agent/query", json={"task":"onboarding", "tool":"sign"})
        self.assertEqual(resp.status_code, 422)
