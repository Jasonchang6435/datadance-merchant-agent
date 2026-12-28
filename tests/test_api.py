import unittest
from fastapi.testclient import TestClient
from merchant_mvp.api import app, _wire_evidence
from merchant_mvp.fixtures import TX

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.data = {"chain_id": 31337, "tx_hash": TX}

    def test_health_reports_mode(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok", "mode": "fixture"})

    def test_diagnosis_http_contract(self):
        for scenario in ("behind", "unknown", "mismatch"):
            with self.subTest(scenario=scenario):
                res = self.client.post("/cases/diagnose", json={**self.data, "scenario": scenario})
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["explorer_status"], scenario)
                self.assertEqual(res.json()["chain_status"], "confirmed")

    def test_token_precision_at_the_json_boundary(self):
        safe, large, maximum = 2**53 - 1, 2**53, 2**256 - 1
        raw = {"logs": ({"token_id": maximum},), "token_ids": [safe, large, large + 1]}
        encoded = _wire_evidence(raw)
        self.assertEqual(encoded["logs"][0]["token_id"], str(maximum))
        self.assertEqual(encoded["token_ids"], [safe, str(large), str(large + 1)])
        self.assertEqual(raw["logs"][0]["token_id"], maximum)

    def test_invalid_inputs_are_422(self):
        for bad in ({"chain_id": True}, {"chain_id": "31337"}, {"tx_hash": "abc"},
                    {"scenario": "production"}):
            with self.subTest(bad=bad):
                res = self.client.post("/cases/diagnose", json={**self.data, **bad})
                self.assertEqual(res.status_code, 422)

    def test_unknown_doc_version(self):
        res = self.client.post("/onboarding/checks", json={"version": "not-verified"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "unknown_version")

    def test_no_dispatch_or_signing_routes(self):
        routes = self.client.get("/openapi.json").json()["paths"]
        self.assertEqual(set(routes), {"/health", "/onboarding/checks", "/cases/diagnose", "/agent/fixtures", "/agent/query", "/agent/dialog", "/agent/session"})

