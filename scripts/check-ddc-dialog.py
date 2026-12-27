"""Opt-in live acceptance via the Web conversation API, exclusively pinned public samples."""
import json
import sys

import httpx


def main(port):
    expected = {"membership":"matched", "deployment":"deployment_consistent_no_logs", "event":"matched"}
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/agent/", trust_env=False, timeout=120) as web:
        info = web.get("fixtures").raise_for_status().json()["ddc"]
        assert info["enabled"] and info["chain_id"] == 44508
        assert web.post("dialog", json={"op":"list"}).raise_for_status().json() == []
        for sample, outcome in expected.items():
            request = {"op":"send", "question":"核对这笔交易的链上回执和日志", "options":{"sample":sample}}
            response = web.post("dialog", json=request).raise_for_status()
            events = [json.loads(line) for line in response.iter_lines()]
            assert events[-1]["type"] == "done"
            turn = events[-1]["turn"]
            report, = turn["reports"]
            result = report["result"]
            print(sample, result["outcome"], result.get("reason"), turn["answer"], turn["explanation"], flush=True)
            assert report["mode"] == "ddc_testnet_readonly" and report["decision"] == "reconcile"
            assert result["hashes"] == info["hashes"][sample] and result["sample"] == sample
            assert not result["broadcast"] and not result["resend_allowed"] and result["finality"] == "not_checked"
            assert result["outcome"] == outcome
            if sample == "deployment":
                assert result["rpc_token_logs"] == result["explore_token_logs"] == 0
            else:
                assert result["mint_logs" if sample == "membership" else "token_log_count"] > 0
            web.post("dialog", json={"op":"delete","thread":events[-1]["thread"],"revision":1}).raise_for_status()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    main(int(sys.argv[1]))
