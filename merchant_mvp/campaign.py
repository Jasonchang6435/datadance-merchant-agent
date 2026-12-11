"""Optional fixture campaign paths. Never infer sales or wallet ownership."""
from collections import defaultdict

EDGES = (
 ("demo","campaign:winter","membership:gold","offers"),
 ("demo","membership:gold","benefit:welcome","includes"),
 ("demo","benefit:welcome","redemption:synthetic-001","redeemed_in"),
 ("demo","redemption:synthetic-001","receipt:synthetic-a","verified_by"),
 ("demo","campaign:winter","membership:unused","offers"),
 ("demo","membership:unused","benefit:unused","includes"),
 ("other","campaign:winter","receipt:blocked","offers"),
)

def baseline(tenant, start):
    adj=defaultdict(list)
    for t,a,b,relation in EDGES:
        if t==tenant:adj[a].append((b,relation))
    matches=[]
    def walk(nodes,rel):
        if nodes[-1].startswith("receipt:"):
            matches.append({"nodes":nodes,"relations":rel})
        if len(rel)==4:return
        for neighbor,r in adj[nodes[-1]]:
            if neighbor not in nodes:walk(nodes+[neighbor],rel+[r])
    walk([start],[])
    return sorted(matches,key=lambda x:(x["nodes"],x["relations"]))

class Neo4jCampaignGraph:
    def __init__(self,driver):
        self.driver=driver

    def seed_fixture(self):
        rows=[{"tenant":t,"a":a,"b":b,"relation":r} for t,a,b,r in EDGES]
        self.driver.execute_query("""
        CREATE CONSTRAINT merchant_scoped_node IF NOT EXISTS
        FOR (n:MerchantFixture) REQUIRE (n.tenant,n.id) IS UNIQUE
        """,database_="neo4j")
        self.driver.execute_query("""
        UNWIND $rows AS item
        MERGE (a:MerchantFixture {tenant:item.tenant,id:item.a})
        MERGE (b:MerchantFixture {tenant:item.tenant,id:item.b})
        MERGE (a)-[:FIXTURE_REL {relation:item.relation}]->(b)
        """,rows=rows,database_="neo4j")

    def trace_fixture(self,tenant,start):
        records,_,_=self.driver.execute_query("""
        MATCH p=(a:MerchantFixture {tenant:$tenant,id:$start})-[:FIXTURE_REL*1..4]->(b:MerchantFixture)
        WHERE b.id STARTS WITH 'receipt:'
          AND all(n IN nodes(p) WHERE n.tenant=$tenant)
          AND all(n IN nodes(p) WHERE single(m IN nodes(p) WHERE m=n))
        RETURN [n IN nodes(p) | n.id] AS nodes, [r IN relationships(p) | r.relation] AS relations
        ORDER BY nodes, relations LIMIT 20
        """,tenant=tenant,start=start,database_="neo4j",routing_="r")
        return [r.data() for r in records]
