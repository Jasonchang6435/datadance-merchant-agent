# P04: version-scoped SDK evidence

Offline workbench: LangGraph knowledge tool → deterministic keyword and hashed-vector baselines → reciprocal rank fusion (RRF) → source excerpt, version, and content digest. Empty results get at most one controlled synonym rewrite. Results are filtered before retrieval and checked again against the trusted document catalog. No generated citations; facts about transactions still go to the P01 service.

Integrated verification: CI boots Elasticsearch (Chinese CJK analyzer plus a standard exact-identifier field) and uses Milvus Lite on a temporary local file. Both run retrieval against the same isolated corpus including a cross-tenant distractor. The fixture vectors are lexical hashes, not a trained semantic model; CI doesn't claim semantic recall or relevance beyond the test. A future adapter can substitute a real embedding model without changing citation/tenant policies.
