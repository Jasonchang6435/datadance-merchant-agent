import json
import os
import tempfile
import unittest
from pathlib import Path

from merchant_mvp.retrieval import ElasticSearch, MilvusSearch, Retrieval, StaticSearch, corpus

class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.docs=corpus()

    def test_exact_identifier_and_citation(self):
        result=Retrieval(self.docs,StaticSearch(self.docs)).find("JsonRpcProvider","demo","fixture-v1")
        self.assertEqual(result["citations"][0]["chunk_id"],"v1-rpc")
        self.assertRegex(result["citations"][0]["sha256"],r"^[0-9a-f]{64}$")

    def test_unknown_version_is_not_guessed(self):
        self.assertEqual(Retrieval(self.docs,StaticSearch(self.docs)).find("Membership","demo","fixture-v9")["status"],"insufficient_evidence")

    def test_scope_is_verified_after_retrieval(self):
        class Stale:
            def rank(self,*args): return ["other-private","v2-membership","v1-membership","v1-membership"]
        result=Retrieval(self.docs,Stale(),Stale()).find("会员","demo","fixture-v1")
        self.assertEqual([r["chunk_id"] for r in result["citations"]],["v1-membership"])

    def test_bounded_rewrite_and_empty_response(self):
        class Spy:
            log=[]
            def rank(self,q,*args):
                self.log.append(q); return ["v1-rpc"] if q=="JsonRpcProvider" else []
        spy=Spy()
        r=Retrieval(self.docs,spy).find("接入节点","demo","fixture-v1")
        self.assertEqual(spy.log,["接入节点","JsonRpcProvider"])
        self.assertTrue(r["rewritten"])
        self.assertEqual(r["status"],"cited")

    @unittest.skipUnless(os.getenv("MERCHANT_TEST_ELASTIC"),"requires Elasticsearch service")
    def test_hybrid_on_real_engines(self):
        from pymilvus import MilvusClient
        es=ElasticSearch(os.environ["MERCHANT_TEST_ELASTIC"])
        es.seed(self.docs)
        with tempfile.TemporaryDirectory() as tmp:
            client=MilvusClient(uri=str(Path(tmp)/"sdk.db"))
            try:
                mv=MilvusSearch(client)
                mv.seed(self.docs)
                self.assertEqual(es.rank("JsonRpcProvider","demo","fixture-v1",4)[0],"v1-rpc")
                self.assertEqual(mv.rank("JsonRpcProvider","demo","fixture-v1",4)[0],"v1-rpc")
                hybrid=Retrieval(self.docs,es,mv)
                result=hybrid.find("JsonRpcProvider","demo","fixture-v1")
                self.assertEqual(result["citations"][0]["chunk_id"],"v1-rpc")
                self.assertTrue(all(x["source"].startswith("fixture://sdk/v1/") for x in result["citations"]))
                self.assertEqual(hybrid.find("Membership","demo","not-indexed")["citations"],[])
                output=os.getenv("MERCHANT_TEST_RETRIEVAL_ARTIFACT")
                if output: Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2))
            finally:
                client.close()
