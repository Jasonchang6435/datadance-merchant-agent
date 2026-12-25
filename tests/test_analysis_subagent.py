import json
import time

from merchant_mvp.agent import Inputs, ask
from merchant_mvp.analysis_subagent import AnalysisSubagent, render_conclusion

BEHIND = {
    "chain_status": "confirmed",
    "membership_status": "mint_observed",
    "explorer_status": "behind",
    "reason": "membership_watermark_below_event_block",
    "evidence": [{"id": "fixture.chain", "detail": {"logs": ["raw"]}}],
}


def test_rule_renderer_behind_is_index_delay_not_missing():
    conclusion = render_conclusion("diagnose", BEHIND)
    assert conclusion.source == "rule"
    assert conclusion.confidence >= 0.9
    assert "索引" in conclusion.summary


def test_unknown_status_gets_low_confidence():
    conclusion = render_conclusion(
        "diagnose",
        {"chain_status": "unknown", "membership_status": "unknown",
         "explorer_status": "unknown", "reason": "x", "evidence": []},
    )
    assert conclusion.confidence <= 0.3


def test_graph_carries_conclusion_and_trace():
    result = ask(Inputs(task="diagnose", chain_id=31337,
                         tx_hash="0x" + "a" * 64, scenario="behind"))
    assert result["error"] is None
    assert [t["tool"] for t in result["trace"]] == ["diagnose", "analyze"]
    assert result["conclusion"]["source"] == "rule"
    # Context isolation: raw evidence stays in result, not in conclusion.
    assert "evidence" not in json.dumps(result["conclusion"])


def test_llm_output_must_pass_schema_or_fall_back():
    bad = AnalysisSubagent(llm=lambda s, u: "会员没到账是因为索引延迟")
    assert bad.run("diagnose", BEHIND)["source"] == "fallback"

    def good(system_prompt, user_prompt):
        assert "evidence" in json.loads(user_prompt)
        return json.dumps({
            "summary": "索引延迟，会员已铸造。",
            "key_findings": ["explorer_status=behind"],
            "recommended_actions": ["等待水位追平"],
            "confidence": 0.88,
        }, ensure_ascii=False)

    assert AnalysisSubagent(llm=good).run("diagnose", BEHIND)["source"] == "llm"


def test_llm_timeout_falls_back():
    def slow(system_prompt, user_prompt):
        time.sleep(0.5)
        return "{}"

    subagent = AnalysisSubagent(llm=slow, timeout_seconds=0.05)
    assert subagent.run("diagnose", BEHIND)["source"] == "fallback"


def load_tests(loader, tests, pattern):
    """Include the module-level test functions in unittest discovery used by CI."""
    import unittest
    for name, case in globals().items():
        if name.startswith("test_") and callable(case):
            tests.addTest(unittest.FunctionTestCase(case))
    return tests
