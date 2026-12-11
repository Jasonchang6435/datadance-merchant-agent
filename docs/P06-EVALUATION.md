# P06 fixture evaluation

Run `python -m merchant_mvp.evaluate`. The frozen set contains 20 transaction/state cases, 10 SDK knowledge questions and 10 planner/permission negative cases. Ten rows are marked holdout but their labels are visible in the repository, so this is not an independent blind test. It compares the deterministic receipt implementation and plain static lookup against the FakeModel + LangGraph fixture flow. External model calls are zero; P95 is wall-clock execution time for this small run, not a capacity or production latency claim. Real Elasticsearch/Milvus integration is verified separately in P04. CI does not aggregate production accuracy, costs or savings.

Gates: 18/20 transaction cases, 9/10 knowledge cases, 10/10 boundary cases, zero unsupported citations. Negative tests require both the expected failure code and no candidate result.
