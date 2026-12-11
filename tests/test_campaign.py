import json
import os
import time
import unittest
from pathlib import Path

from merchant_mvp.campaign import Neo4jCampaignGraph, baseline

class GraphTests(unittest.TestCase):
    def test_baseline_respects_scope_and_ignores_unredeemed_benefit(self):
        demo=baseline("demo","campaign:winter")
        self.assertEqual(len(demo),1)
        self.assertEqual(demo[0]["nodes"][-1],"receipt:synthetic-a")
        self.assertNotIn("benefit:unused",demo[0]["nodes"])
        self.assertEqual(baseline("missing","campaign:winter"),[])

    @unittest.skipUnless(os.getenv("MERCHANT_TEST_NEO4J"),"requires fixture Neo4j")
    def test_multi_hop_parity_and_cross_tenant_edge_is_filtered(self):
        from neo4j import GraphDatabase
        from neo4j.exceptions import ServiceUnavailable
        with GraphDatabase.driver(os.environ["MERCHANT_TEST_NEO4J"],
                                  auth=("neo4j","fixture-graph-password"),connection_timeout=2) as driver:
            for i in range(45):
                try:
                    driver.verify_connectivity()
                    break
                except ServiceUnavailable:
                    if i==44: raise
                    time.sleep(1)
            graph=Neo4jCampaignGraph(driver)
            graph.seed_fixture()
            driver.execute_query("""
                MATCH (a:MerchantFixture {tenant:'demo',id:'campaign:winter'}),
                      (b:MerchantFixture {tenant:'other',id:'receipt:blocked'})
                MERGE (a)-[:FIXTURE_REL {relation:'invalid_cross_scope'}]->(b)
            """,database_="neo4j")
            path=graph.trace_fixture("demo","campaign:winter")
            self.assertEqual(path,baseline("demo","campaign:winter"))
            self.assertEqual(graph.trace_fixture("other","campaign:winter"),baseline("other","campaign:winter"))
            self.assertEqual(graph.trace_fixture("demo","campaign:missing"),[])
            out=os.getenv("MERCHANT_TEST_GRAPH_ARTIFACT")
            if out:
                Path(out).write_text(json.dumps({"mode":"fixture","paths":path,"baseline_matches":True},indent=2))
