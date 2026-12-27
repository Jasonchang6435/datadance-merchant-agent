"""Verify the production Web stream with the local model and optional Langfuse."""
import argparse
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from merchant_mvp import telemetry


def main(port, traces):
    client = telemetry.client() if traces else None
    if traces and not client:
        raise SystemExit("Local Langfuse configuration required")
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/agent/", trust_env=False, timeout=120) as web:
        def call(op, **params):
            response = web.post("dialog", json=dict(op=op, **params)).raise_for_status()
            if op != "send":
                return response.json()
            events = [json.loads(line) for line in response.iter_lines()]
            assert events[0]["type"] == "planning" and events[-1]["type"] == "done"
            assert any(e["type"] == "delta" for e in events)
            return events[-1]

        assert call("list") == []
        one = call("send", question="我已经付款了，为什么券还在？")
        key = one["thread"]
        assert one["turn"]["reports"][0]["model"] == "qwen3.5:4b"
        two = call("send", question="那我下一步该怎么办？", thread=key, revision=1)
        assert two["turn"]["reports"][0]["decision"] == "checkout"
        assert "核销" in two["turn"]["answer"] and "请勿重复付款" in two["turn"]["answer"]
        assert call("open", thread=key)["turns"] == [one["turn"], two["turn"]]
        assert call("list", shop="south") == []
        three = call("send", question="这笔会员交易到账了吗？", thread=key, revision=2)
        assert three["turn"]["reports"][0]["decision"] == "diagnose"
        four = call("send", question="查看依据", thread=key, revision=3)
        assert "索引" in four["turn"]["answer"] and "付款" not in four["turn"]["answer"]
        fresh = call("send", question="那我下一步该怎么办？")
        assert fresh["turn"]["reports"][0]["decision"] == "clarify"
        print("Web dialog: 4 turns, restored payment, topic switch, isolated fresh turn OK")
        if traces:
            sessions = []
            for event in (one, two, three, four, fresh):
                turn = event["turn"]
                for _ in range(25):
                    try:
                        trace = client.api.trace.get(turn["langfuse_trace_id"])
                        if trace.session_id and trace.observations:
                            break
                    except Exception as exc:
                        if getattr(exc, "status_code", None) != 404:
                            raise
                    time.sleep(1)
                else:
                    raise RuntimeError("Missing trace or session")
                sessions.append(trace.session_id)
                assert trace.session_id != event["thread"]
                for obs in trace.observations:
                    assert all(x not in str(obs.input)+str(obs.output) for x in
                               (turn["question"], turn["answer"], key, "local-checkout-1", "0x"+"aa"*32))
            assert len(set(sessions[:4])) == 1 and sessions[4] != sessions[0]
            print("Langfuse: 5/5 correlated, 2 separate sessions, filtered span inputs and outputs")
        for item in (four, fresh):
            assert call("delete", thread=item["thread"], revision=item["revision"])["deleted"]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    parser = argparse.ArgumentParser()
    parser.add_argument("port", type=int)
    parser.add_argument("--traces", action="store_true")
    args = parser.parse_args()
    main(args.port, args.traces)
