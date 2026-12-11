# P05: asynchronous fixture ingestion and read-only MCP

CI uses PostgreSQL outbox, RabbitMQ, and RustFS as an S3-compatible fixture source.
The uploader writes immutable content-addressed bytes, then inserts an outbox row; an interrupted upload may leave an unreferenced object. Relay uses row locking and publisher confirms. Worker verifies the object digest, commits derived chunk IDs at most once, then acknowledges. Delivery can repeat; the CI test deliberately redelivers the same job. Unavailable objects retry twice via a TTL queue; malformed events and exhausted retries go to a dead-letter queue. This stage verifies the ingestion handoff, not a production scheduler or an atomic multi-index rebuild.

For local MCP clients, command `python -m merchant_mvp.mcp_stdio` from the project root. Only versioned checklist, SDK evidence, and Membership diagnosis are offered. MCP is fixture-only stdio: no remote endpoint, approvals, signing, identity impersonation or raw SQL. CI exercises the MCP wire protocol using a real subprocess.
