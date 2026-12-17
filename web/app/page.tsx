"use client";
import {useEffect, useRef, useState} from "react";
import type {FormEvent} from "react";

type Fixtures = {chain_id: number; tx_hash: string; scenarios: string[]};
type Fact = {id: string; source: string; observed_at: string; detail: unknown};
type Data = {reason?: string; chain_status?: string; membership_status?: string; explorer_status?: string;
  status?: string; checklist?: string[]; source?: string | null; evidence?: Fact[]; citations?: {chunk_id:string;source:string;excerpt:string;version:string}[]};
type Conclusion = {summary: string; key_findings: string[]; recommended_actions: string[]; confidence: number; source: string; latency_ms?: number};
type Report = {result: Data | null; conclusion?: Conclusion | null; error: string | null; trace: {tool: string;status: string}[]};
const scenarios: Record<string,string> = {behind:"索引落后", unknown:"无水位，无法判断", mismatch:"索引已覆盖但缺记录", visible:"已查到记录", reverted:"交易失败", pending:"等待回执"};

export default function Workbench() {
  const [fixtures,setFixtures] = useState<Fixtures|null>(null);
  const [task,setTask] = useState<"diagnose"|"onboarding"|"knowledge">("diagnose");
  const [scenario,setScenario] = useState("behind");
  const [question,setQuestion] = useState("JsonRpcProvider");
  const [version,setVersion] = useState("fixture-v1");
  const [hash,setHash] = useState("");
  const [chain,setChain] = useState(31337);
  const [loading,setLoading] = useState(false);
  const [error,setError] = useState("");
  const [report,setReport] = useState<Report|null>(null);
  const inflight = useRef<AbortController|null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/agent/fixtures", {signal:controller.signal})
      .then(r => {if (!r.ok) throw Error(); return r.json() as Promise<Fixtures>;})
      .then(f => {setFixtures(f);setChain(f.chain_id);setHash(f.tx_hash);})
      .catch(() => {if (!controller.signal.aborted) setError("无法载入演示数据，请检查本地 API。");});
    return () => {controller.abort();inflight.current?.abort();};
  }, []);

  function clear() {
    inflight.current?.abort();
    setReport(null);setError("");setLoading(false);
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    clear();
    const controller = new AbortController();
    inflight.current = controller;
    setLoading(true);
    try {
      const payload = task === "diagnose" ? {task, chain_id:chain, tx_hash:hash, scenario} : task === "knowledge" ? {task,version,question} : {task,version};
      const r = await fetch("/api/agent/query", {method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify(payload), signal:controller.signal});
      if (!r.ok) throw Error(r.status === 422 ? "输入不符合要求。" : "本地 API 暂不可用。");
      const json = await r.json() as Report;
      if (!controller.signal.aborted) setReport(json);
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "查询失败。");
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }
  const result = report?.result;
  return <main>
    <div className="eyebrow">DATADANCE · MERCHANT OPERATIONS</div>
    <h1>商户工作台</h1>
    <p className="notice">P02 离线演示 · 合成数据 · FakeModel · 不连接真实链或钱包</p>
    <form onSubmit={submit}>
      <label>任务<select value={task} onChange={e=>{clear();setTask(e.target.value as typeof task);}}>
        <option value="diagnose">核对 Membership 交易</option><option value="onboarding">生成 SDK 接入清单</option><option value="knowledge">查询 SDK 知识库</option>
      </select></label>
      {task==="diagnose" ? <>
        <label>演示场景<select value={scenario} onChange={e=>{clear();setScenario(e.target.value);}}>
          {(fixtures?.scenarios ?? ["behind"]).map(s=><option key={s} value={s}>{scenarios[s] ?? s}</option>)}
        </select></label>
        <label>Chain ID<input type="number" min="1" step="1" required value={chain} onChange={e=>{clear();setChain(Number(e.target.value));}}/></label>
        <label>交易哈希<input required pattern="0x[0-9a-fA-F]{64}" maxLength={66} value={hash} onChange={e=>{clear();setHash(e.target.value);}}/></label>
      </> : <label>SDK 文档版本<select value={version} onChange={e=>{clear();setVersion(e.target.value);}}>
        <option>fixture-v1</option><option>fixture-v2</option><option>unavailable</option>
      </select></label>}
      {task==="knowledge" && <label>问题<input required maxLength={320} value={question} onChange={e=>{clear();setQuestion(e.target.value);}}/></label>}
      <button disabled={loading || !fixtures}>{loading ? "查询中…" : "运行只读检查"}</button>
    </form>
    <section aria-live="polite">
      <h2>结果与证据</h2>
      {(error || report?.error) && <p role="alert">{error || report?.error} 未生成结论。</p>}
      {report?.conclusion && <article>
        <h3>分析子代理结论</h3>
        <p>{report.conclusion.summary}</p>
        <dl><dt>置信度</dt><dd>{report.conclusion.confidence}</dd><dt>来源</dt><dd>{report.conclusion.source}</dd>{report.conclusion.latency_ms !== undefined && <><dt>耗时</dt><dd>{report.conclusion.latency_ms} ms</dd></>}</dl>
        {report.conclusion.key_findings.length > 0 && <><p>关键发现</p><ul>{report.conclusion.key_findings.map(item=><li key={item}><code>{item}</code></li>)}</ul></>}
        {report.conclusion.recommended_actions.length > 0 && <><p>建议动作</p><ol>{report.conclusion.recommended_actions.map(item=><li key={item}>{item}</li>)}</ol></>}
      </article>}
      {result?.reason && <><p>{result.reason}</p><dl><dt>链上状态</dt><dd>{result.chain_status}</dd><dt>会员事件</dt><dd>{result.membership_status}</dd><dt>Explorer</dt><dd>{result.explorer_status}</dd></dl></>}
      {result?.checklist && (result.checklist.length ? <><ol>{result.checklist.map(item=><li key={item}>{item}</li>)}</ol><p>来源：<code>{result.source}</code></p></> : <p>该 SDK 版本没有可核验资料。</p>)}
      {result?.evidence?.map(f=><details key={f.id}><summary>{f.id} · {f.observed_at}</summary><code>{f.source}</code><pre>{JSON.stringify(f.detail,null,2)}</pre></details>)}
      {result?.citations?.map(c=><article key={c.chunk_id}><p>{c.excerpt}</p><code>{c.version} · {c.source}</code></article>)}
      {result?.status==="insufficient_evidence" && <p>当前版本没有足够的资料。</p>}
      {report?.trace.map((step,i)=><p key={i} className="eyebrow">工具调用：{step.tool} / {step.status}</p>)}
      {!report&&!error&&!loading&&<p>选择场景并运行，查看报告和原始证据。</p>}
    </section>
  </main>;
}
