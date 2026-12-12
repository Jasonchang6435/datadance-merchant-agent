import json
from pathlib import Path
import unittest
from unittest.mock import patch

from merchant_mvp.model_evidence import Settings, choose, cosine, select


class ModelEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Settings(enabled=True, base_url="http://127.0.0.1:11434/v1", model="test",
                            embedding_model="test", timeout_seconds=10)
        self.docs = [{"chunk_id": "a", "excerpt": "A"}, {"chunk_id": "b", "excerpt": "B"}]

    @patch("merchant_mvp.model_evidence.httpx.Client")
    def test_source_selection_is_bounded(self, client):
        stream = client.return_value.__enter__.return_value.stream
        response = stream.return_value.__enter__.return_value
        vectors = {"data": [{"index": i, "embedding": v}
                            for i, v in enumerate([[1,0],[0,1],[1,0]])]}
        for answer in ({"id":"a"}, {"id":None}, {"id":"fake"}, {"id":"a","tool":"broadcast"}):
            completion = {"choices":[{"message":{"content":json.dumps(answer)}}]}
            response.iter_bytes.side_effect = [[json.dumps(x).encode()] for x in (vectors,completion)]
            if answer == {"id":"a"}:
                self.assertEqual(choose(self.cfg, "test", self.docs), self.docs[:1])
            elif answer == {"id":None}:
                self.assertEqual(choose(self.cfg, "test", self.docs), [])
            else:
                with self.assertRaises(ValueError):
                    choose(self.cfg, "test", self.docs)

    def test_no_network_by_default_or_without_evidence(self):
        result = {"citations":self.docs}
        with patch("merchant_mvp.model_evidence.choose") as mock:
            self.assertEqual(select("q", result, Path("config/llm.example.toml")), result)
            self.assertEqual(select("q", {"citations":[]}), {"citations":[]})
            mock.assert_not_called()

    def test_timeout_retains_lexical_citations(self):
        with patch("merchant_mvp.model_evidence.choose", side_effect=TimeoutError), \
             patch("merchant_mvp.model_evidence.Settings.model_validate", return_value=self.cfg):
            response = select("q", {"citations":self.docs}, Path("config/llm.example.toml"))
            self.assertEqual(response["selection"], "lexical_fallback")
            self.assertEqual(response["citations"], self.docs)

    def test_invalid_vector_and_remote_without_opt_in(self):
        for v in ([0,0], [True,1], [float("nan"),0], [1]):
            with self.assertRaises(ArithmeticError if v == [0,0] else ValueError):
                cosine([1,2], v)
        for url in ("http://example.org/v1","https://example.org/v1","http://u:p@127.0.0.1/v1"):
            with self.assertRaises(ValueError):
                Settings.model_validate(dict(self.cfg.model_dump(), base_url=url))
