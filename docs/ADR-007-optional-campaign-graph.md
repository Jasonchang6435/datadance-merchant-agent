# ADR 007: optional Neo4j evidence paths

Use Neo4j for a demonstrable variable-length relationship question: which synthetic receipts can be traced back to this campaign through membership, benefit, and redemption? Paths are bounded to four hops and must stay in one tenant. An unrelated, cross-tenant edge is present in the integration test. This is a trace, not sales uplift or wallet ownership. Canonical facts and approvals stay in PostgreSQL.

We retain an in-memory traversal as baseline; the graph result must match it on the fixture. If graph maintenance isn't worth the cost, remove the optional driver, CI service, and test, retaining the baseline. Mem0 and MongoDB are deferred because this demo does not require persistent preferences or an independent heterogeneous event database.
