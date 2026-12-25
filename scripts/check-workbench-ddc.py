"""Read back existing public samples via a local production build. No signing."""
import json
from pathlib import Path
import sys

import httpx


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    expected = {"membership": "matched", "deployment": "deployment_consistent_no_logs", "event": "matched"}
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/agent/", timeout=90, trust_env=False) as web:
        network = web.get("fixtures").raise_for_status().json()["ddc"]
        if not network["enabled"] or network["chain_id"] != 44508:
            raise SystemExit("Start the local API with MERCHANT_DDC_READONLY=1")
        output = Path("artifacts")
        output.mkdir(exist_ok=True)
        passed = True
        for sample, outcome in expected.items():
            payload = {"task": "reconcile", "sample": sample, "chain_id": network["chain_id"]}
            report = web.post("query", json=payload).raise_for_status().json()
            (output / f"ddc-{sample}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
            result = report["result"]
            print(sample, result["outcome"], result.get("stage"), result.get("reason"), flush=True)
            assert report["mode"] == "ddc_testnet_readonly" and report["error"] is None
            assert report["tool_calls"] == 1 and report["conclusion"]["source"] == "rule"
            assert report["trace"] == [{"tool": name, "status": "ok"} for name in ("reconcile", "analyze")]
            assert result["broadcast"] is False and result["resend_allowed"] is False
            assert result["finality"] == "not_checked" and result["hashes"] == network["hashes"][sample]
            passed &= result["outcome"] == outcome
            if result["outcome"] == "matched":
                assert result["mint_logs" if sample == "membership" else "token_log_count"] > 0
            if result["outcome"] == "deployment_consistent_no_logs":
                assert result["rpc_token_logs"] == result["explore_token_logs"] == 0
        if not passed:
            raise SystemExit("One or more public samples could not be verified")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    main()
