import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from merchant_mvp import telemetry
from merchant_mvp.verify_langfuse import check_case
from scripts.init_langfuse import console_password, init


class LocalTracingTests(unittest.TestCase):
    def test_password_retries_until_all_character_groups_present(self):
        with patch("scripts.init_langfuse.secrets.token_urlsafe",
                   side_effect=["a" * 32, "aB1" * 10 + "x_"]) as generate:
            console_password()
            self.assertEqual(generate.call_count, 2)

    def test_private_config_generated_once(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            directory = Path(tmp) / "secrets"
            init(directory)
            for name in ("agent.env", "stack.env", "login.txt"):
                self.assertEqual((directory / name).stat().st_mode & 0o777, 0o600)
            agent = (directory / "agent.env").read_text()
            self.assertEqual([line.split("=")[0] for line in agent.splitlines()],
                             ["LANGFUSE_BASE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"])
            self.assertIn("LANGFUSE_BASE_URL=" + telemetry.HOST, agent)
            self.assertEqual(telemetry.trace_url("a"*32),
                             "http://127.0.0.1:19300/project/datadance-merchant-agent/traces/" + "a"*32)
            with self.assertRaises(FileExistsError):
                init(directory)
            self.assertEqual((directory / "agent.env").read_text(), agent)

    def test_self_hosted_readback_requires_both_scores_and_matching_spans(self):
        client = Mock()
        row = dict(trace_id="a"*32, model="local", raw="checkout", decision="refuse", expected="refuse",
                   passed=True, calls=0, question="synthetic question", answer="synthetic answer")
        def span(name, parent="merchant.query", **kwargs):
            return SimpleNamespace(name=name, id=name, trace_id=row["trace_id"],
                                   parent_observation_id=parent, input={}, **kwargs)
        spans = [span("merchant.query", None, output={"decision": "refuse", "tool_calls": 0}),
                 span("merchant.routing", output={}),
                 span("ollama.intent", model="local", usage_details={"input": 2}, output={"decision": "checkout"})]
        scores = [SimpleNamespace(name="merchant.bdd_pass", value=1),
                  SimpleNamespace(name="merchant.intent_match", value=0)]
        client.api.trace.get.return_value = SimpleNamespace(id=row["trace_id"], observations=spans, scores=scores)
        self.assertTrue(check_case(client, row))
        client.api.trace.get.assert_called_once_with(row["trace_id"])
        spans[1].parent_observation_id = None
        self.assertFalse(check_case(client, row))
        spans[1].parent_observation_id = "merchant.query"
        scores.pop()
        self.assertFalse(check_case(client, row))
