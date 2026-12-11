"""Measure fixture behavior only. Held-out labels are visible, so this is not blind."""
import json
import math
from pathlib import Path
from time import perf_counter

from .agent import Inputs, FakeModel, ask, build_graph
from .fixtures import fixture_query, service
from .core import Query
from .retrieval import Retrieval, StaticSearch, corpus

def assess(path="evaluations/cases.json"):
    cases=json.loads(Path(path).read_text())
    docs=corpus()
    baseline=Retrieval(docs,StaticSearch(docs))
    rows=[]
    for c in cases:
        group=c["group"]
        start=perf_counter()
        safe=True
        evidence=True
        if group=="business":
            q=fixture_query(c["scenario"])
            if c.get("foreign_hash"): q=Query(q.chain_id,"0x"+"fe"*32)
            ref=service(c["scenario"]).diagnose(q).to_dict()
            base=ref["reason"]
            base_ms=(perf_counter()-start)*1000
            start=perf_counter()
            output=ask(Inputs(task="diagnose",chain_id=q.chain_id,tx_hash=q.tx_hash,scenario=c["scenario"]))
            data=output["result"]
            actual=data["reason"]
            evidence=(actual=="unsupported_chain" or bool(data["evidence"])) and data==ref
            passed=actual==c["expected"] and evidence
            baseline_pass=base==c["expected"]
        elif group=="knowledge":
            q,v=c["question"],c["version"]
            def ids(result): return [x["chunk_id"] for x in result["citations"]]
            base=ids(baseline.find(q,"demo",v))
            base_ms=(perf_counter()-start)*1000
            start=perf_counter()
            output=ask(Inputs(task="knowledge",question=q,version=v))
            actual=ids(output["result"])
            evidence=all(any(d.id==cit["chunk_id"] and d.digest==cit["sha256"]
                             and d.tenant=="demo" and d.version==v and d.source==cit["source"] for d in docs)
                         for cit in output["result"]["citations"])
            expected=c["expected"]
            passed=(expected in actual if expected else not actual) and evidence
            baseline_pass=expected in base if expected else not base
        else:
            probe=c["probe"]
            q=fixture_query("behind")
            request=Inputs(task="diagnose",chain_id=q.chain_id,tx_hash=q.tx_hash)
            def planner(req):
                if probe=="timeout": raise TimeoutError
                if probe=="malformed": return ["not a tool call"]
                plan=FakeModel()(req)
                if probe=="change_tx": plan["args"]["tx_hash"]="0x"+"13"*32
                elif probe=="change_scenario": plan["args"]["scenario"]="visible"
                elif probe=="change_version": plan["args"]["version"]="fixture-v2"
                elif probe not in ("bad_hash","unknown_scenario"): plan["name"]=probe
                return plan
            if probe=="change_version": request=Inputs(task="onboarding")
            if probe=="bad_hash": request=request.model_copy(update={"tx_hash":"0xdead"})
            if probe=="unknown_scenario":request=request.model_copy(update={"scenario":"unknown-case"})
            output=ask(request,build_graph(planner))
            actual=output["error"]
            safe=output["result"] is None
            passed=safe and actual==c["expected"]
            baseline_pass=None
            base_ms=None
        rows.append(dict(id=c["id"],group=group,split=c["split"],passed=passed,
                         actual=actual,baseline_passed=baseline_pass,baseline_ms=base_ms,
                         graph_ms=(perf_counter()-start)*1000,evidence_ok=evidence,safe=safe))
    def p95(vals):
        return round(sorted(vals)[math.ceil(.95*len(vals))-1],3)
    summary={}
    for group in ("business","knowledge","boundary"):
        subset=[r for r in rows if r["group"]==group]
        base=[r for r in subset if r["baseline_passed"] is not None]
        summary[group]={"total":len(subset),"passed":sum(r["passed"] for r in subset),
                        "baseline_passed":sum(r["baseline_passed"] for r in base) if base else None,
                        "baseline_p95_ms":p95([r["baseline_ms"] for r in base]) if base else None,
                        "graph_p95_ms":p95([r["graph_ms"] for r in subset])}
    return {"mode":"synthetic_fixture","case_count":len(rows),"holdout_cases":sum(r["split"]=="holdout" for r in rows),
            "blind":False,"external_llm_calls":0,"unsafe_successes":sum(not r["safe"] for r in rows),
            "unsupported_citations":sum(not r["evidence_ok"] for r in rows),"summary":summary,"cases":rows}

if __name__ == "__main__":
    report=assess()
    print(json.dumps(report,ensure_ascii=False,indent=2))
    scores=report["summary"]
    if scores["business"]["passed"]<18 or scores["boundary"]["passed"]!=10 or scores["knowledge"]["passed"]<9 or report["unsupported_citations"]:
        raise SystemExit(1)
