"use client";
import {useEffect, useRef, useState} from "react";
import type {FormEvent} from "react";

const sampleNames = {membership:"Membership · 合约部署与首次发卡", deployment:"DDCTEST · 合约部署", event:"DDCTEST · 事件核对"};
type Sample = keyof typeof sampleNames;
type Network = {enabled:boolean; chain_id:number; hashes:Record<Sample,Record<string,string>>};
type Fixtures = {ddc:Network; sdk_version:string; local_planner: boolean; chain_id: number; tx_hash: string; scenarios: string[]; checkout: {order_id: string; scenarios: Record<string,string>}};
type Fact = {id: string; source: string; observed_at: string; detail: unknown};
type Data = {outcome?:string; stage?:string; selection?:string; deploy_block?:number; mint_block?:number;
  deploy_logs?:number; mint_logs?:number; block_height?:number; rpc_token_logs?:number; explore_token_logs?:number;
  order_id?: string; next_step?: string; resend_allowed?: boolean;
  attempts?: {step:string; block:number|null; tx_hash:string; status:0|1|null}[];
  recipient_status?: "matched"|"mismatch"|"unverified"|"not_checked"; reason?: string; chain_status?: string; membership_status?: string; explorer_status?: string;
  status?: string; checklist?: string[]; source?: string | null; evidence?: Fact[]; citations?: {chunk_id:string;source:string;excerpt:string;version:string}[]};
type Conclusion = {summary: string; key_findings: string[]; recommended_actions: string[]; confidence: number; source: string; latency_ms?: number};
type Report = {mode:string; conclusion?: Conclusion | null; langfuse_trace_id?:string; langfuse_url?:string; planner:string; model?:string; answer?:string; decision?:string; result: Data | null; error: string | null; trace: {tool: string;status: string}[]};
const scenarios: Record<string,string> = {wrong_chain:"模拟所选网络不受支持", behind:"索引落后", unknown:"无水位，无法判断", mismatch:"索引已覆盖但缺记录", visible:"已查到记录", reverted:"交易失败", pending:"等待回执"};

const recipientLabels = {
  matched:"接收者与订单一致", mismatch:"接收者与订单不符，请人工核查",
  unverified:"未核实目标顾客", not_checked:"未核对"
};

const checkoutStates: Record<string,string> = {
  payment_pending:"支付待核实", payment_failed:"支付失败", paid_pending_redeem:"已付款，待核销",
  redeem_pending:"核销待核实", completed:"订单已完成", review_required:"需要人工核对"
};

function NetworkResult({data}: {data:Data}) {
  const rows = [
    ["核验结果",data.outcome], ["停止步骤",data.stage], ["原因",data.reason],
    ["部署区块",data.deploy_block], ["发卡区块",data.mint_block],
    ["部署日志",data.deploy_logs], ["发卡日志",data.mint_logs],
    ["交易区块",data.block_height], ["RPC 目标日志",data.rpc_token_logs], ["Explore 目标日志",data.explore_token_logs]
  ] as const;
  return <>
    <dl>{rows.filter(([,v])=>v!==undefined).map(([k,v])=><div key={k} className="pair"><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    <details><summary>查看原始对账结果</summary><pre>{JSON.stringify(data,null,2)}</pre></details>
  </>;
}

export default function Workbench() {
  const [fixtures,setFixtures] = useState<Fixtures|null>(null);
  const [task,setTask] = useState<"diagnose"|"onboarding"|"knowledge"|"checkout"|"chat"|"reconcile">("diagnose");
  const [sample,setSample] = useState<Sample>("membership");
  const [scenario,setScenario] = useState("behind");
  const [checkoutScene,setCheckoutScene] = useState("paid");
  const [message,setMessage] = useState("我已经付款了，为什么券还在？");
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
      const payload = task === "reconcile"
        ? {task, sample, chain_id:fixtures?.ddc.chain_id}
        : task === "chat"
        ? {task, question:message, chain_id:fixtures?.chain_id, order_id:fixtures?.checkout.order_id,
           tx_hash:fixtures?.tx_hash, scenario, checkout_scenario:checkoutScene, version}
        : task === "checkout"
        ? {task, chain_id:fixtures?.chain_id, order_id:fixtures?.checkout.order_id, scenario:checkoutScene}
        : task === "diagnose" ? {task, chain_id:chain, tx_hash:hash, scenario} : task === "knowledge" ? {task,version,question} : {task,version};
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
    <div className="capabilities">
      <span>只读 · 无钱包</span>
      <span>SDK {fixtures?.sdk_version ?? "…"}</span>
      <span>本机模型 {fixtures ? fixtures.local_planner ? "已启用" : "未启用" : "…"}</span>
      <span>DDC-Dev {fixtures ? fixtures.ddc.enabled ? "可核验" : "已关闭" : "…"}</span>
    </div>
    <form onSubmit={submit}>
      <label>任务<select value={task} onChange={e=>{clear();
        setTask(e.target.value as typeof task);
        setVersion(e.target.value === "knowledge" ? fixtures?.sdk_version ?? "0.4.0" : "fixture-v1");}}>
        <option value="chat">自然语言问答（本机模型）</option>
        <option value="reconcile">DDC-Dev · 核对已验证的交易样本</option>
        <option value="diagnose">核对 Membership 交易（模拟）</option><option value="checkout">核对支付与核销</option><option value="onboarding">生成 SDK 接入清单</option><option value="knowledge">查询 SDK 知识库</option>
      </select></label>
      {task==="reconcile" && fixtures && <>
        <label>公开样本 · 链 {fixtures.ddc.chain_id}
          <select value={sample} onChange={e=>{clear();setSample(e.target.value as Sample);}}>
            {Object.entries(sampleNames).map(([k,v])=><option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        {Object.entries(fixtures.ddc.hashes[sample]).map(([k,v])=><div key={k}>
          <small>{k==="mint"?"发卡":k==="event"?"事件":"部署"}交易</small><code className="hash">{v}</code>
        </div>)}
        <p className="notice">{fixtures.ddc.enabled
          ? "运行时只读查询 DDC-Dev RPC 与 Explore。只核验所列交易，不判断最终性。"
          : "测试网查询已关闭。在本机 API 启动时设置 MERCHANT_DDC_READONLY=1 后刷新。"}</p>
      </>}
      {task!=="reconcile" && task!=="chat" && <small>{task==="knowledge" && version===fixtures?.sdk_version
        ? "来源为固定版本的 DDC-Market-SDK 源码，可查看原文和提交。" : "使用合成数据，仅供本机演示。"}</small>}
      {task==="chat" && <>
        <label>商户问题<input required maxLength={320} value={message} onChange={e=>{clear();setMessage(e.target.value);}}/></label>
        <p className="notice">{fixtures?.local_planner
          ? "本机模型查询模拟订单、会员或所选 SDK 资料，不访问测试网。请勿输入密钥或客户信息。"
          : "本机模型未启用，可选择其他只读任务。"}</p>
        <details><summary>演示数据 · 订单、会员交易与 SDK 版本</summary>
          <label>订单 {fixtures?.checkout.order_id}<select value={checkoutScene} onChange={e=>{clear();setCheckoutScene(e.target.value);}}>
            {Object.entries(fixtures?.checkout.scenarios ?? {}).map(([key,text])=><option key={key} value={key}>{text}</option>)}
          </select></label>
          <label>会员交易 · 链 {fixtures?.chain_id}<code>{fixtures?.tx_hash}</code>
            <select value={scenario} onChange={e=>{clear();setScenario(e.target.value);}}>
              {fixtures?.scenarios.map(key=><option key={key} value={key}>{scenarios[key] ?? key}</option>)}
            </select></label>
          <label>SDK 版本<select value={version} onChange={e=>{clear();setVersion(e.target.value);}}>
            {fixtures && <option value={fixtures.sdk_version}>SDK {fixtures.sdk_version} · 源码</option>}
            <option>fixture-v1</option><option>fixture-v2</option><option>unavailable</option>
          </select></label>
        </details>
      </>}
      {task==="chat" || task==="reconcile" ? null : task==="checkout" ? <>
        <label>演示订单<input readOnly value={fixtures?.checkout.order_id ?? ""}/></label>
        <label>订单进度与异常<select value={checkoutScene} onChange={e=>{clear();setCheckoutScene(e.target.value);}}>
          {Object.entries(fixtures?.checkout.scenarios ?? {}).map(([key,text])=><option key={key} value={key}>{text}</option>)}
        </select></label>
      </> : task==="diagnose" ? <>
        <label>演示场景<select value={scenario} onChange={e=>{clear();setScenario(e.target.value);}}>
          {(fixtures?.scenarios ?? ["behind"]).map(s=><option key={s} value={s}>{scenarios[s] ?? s}</option>)}
        </select></label>
        <label>Chain ID<input type="number" min="1" step="1" required value={chain} onChange={e=>{clear();setChain(Number(e.target.value));}}/></label>
        <label>交易哈希<input required pattern="0x[0-9a-fA-F]{64}" maxLength={66} value={hash} onChange={e=>{clear();setHash(e.target.value);}}/></label>
      </> : <label>SDK 文档版本<select value={version} onChange={e=>{clear();setVersion(e.target.value);}}>
        {task!=="onboarding" && fixtures && <option value={fixtures.sdk_version}>SDK {fixtures.sdk_version} · 源码</option>}
            <option>fixture-v1</option><option>fixture-v2</option><option>unavailable</option>
      </select></label>}
      {task==="knowledge" && <label>问题<input required maxLength={320} value={question} onChange={e=>{clear();setQuestion(e.target.value);}}/></label>}
      {(task==="diagnose" || task==="chat") && scenario==="wrong_chain" &&
        <small>会员错链演示保留所选 Chain ID，模拟网络不受支持，不查询会员回执或索引。</small>}
      <button disabled={loading || !fixtures || (task==="chat" && !fixtures.local_planner) || (task==="reconcile" && !fixtures.ddc.enabled)}>{loading ? "查询中…" : "运行只读检查"}</button>
    </form>
    <section aria-live="polite">
      <h2>结果与证据</h2>
      {report?.result && <p className="eyebrow">{report.mode==="sdk_source" ? "SDK 源码" :
        report.mode==="ddc_testnet_readonly" ? "DDC-Dev · 只读" : "模拟数据"}</p>}
      {report?.answer && <>
        <p>{report.answer}</p>
        <p className="notice">{report.model ?? "本地检查"} · {report.decision}</p>
      </>}
      {(error || report?.error) && <p role="alert">{error || report?.error} 未生成结论。</p>}
      {report?.conclusion && <article>
        <h3>分析子代理结论</h3>
        <p>{report.conclusion.summary}</p>
        <dl><dt>置信度</dt><dd>{report.conclusion.confidence}</dd><dt>来源</dt><dd>{report.conclusion.source}</dd>{report.conclusion.latency_ms !== undefined && <><dt>耗时</dt><dd>{report.conclusion.latency_ms} ms</dd></>}</dl>
        {report.conclusion.key_findings.length > 0 && <><p>关键发现</p><ul>{report.conclusion.key_findings.map(item=><li key={item}><code>{item}</code></li>)}</ul></>}
        {report.conclusion.recommended_actions.length > 0 && <><p>建议动作</p><ol>{report.conclusion.recommended_actions.map(item=><li key={item}>{item}</li>)}</ol></>}
      </article>}
      {result?.outcome && <NetworkResult data={result}/>}
      {result?.selection && <p className="notice">{result.selection==="embedding_and_llm" ? "向量检索与模型筛选" : "模型筛选不可用，已回退到关键词检索"}</p>}
      {result?.order_id && <>
        <h3>{checkoutStates[result.status ?? ""]}</h3>
        {!report?.answer && !report?.conclusion && <p>{result.next_step}</p>}
        {!report?.answer && !report?.conclusion && result.resend_allowed===false && <p className="notice">请勿重复付款或核销。本次检查未发起交易。</p>}
        <p>判断依据 <code>{result.reason}</code></p>
        {result.attempts?.map(a=><details key={a.tx_hash}>
          <summary>{a.step==="pay" ? "支付" : "核销"} · {a.status===null ? "等待回执" : a.status===1 ? "成功" : "失败"}
            {a.block!==null && " · 区块 "+a.block}</summary>
          <code>{a.tx_hash}</code>
        </details>)}
      </>}
      {result?.chain_status && <><p>{result.reason}</p><dl><dt>链上状态</dt><dd>{result.chain_status}</dd><dt>会员事件</dt><dd>{result.membership_status}</dd>{result.recipient_status && <><dt>发卡目标</dt><dd>{recipientLabels[result.recipient_status]}</dd></>}<dt>Explorer</dt><dd>{result.explorer_status}</dd></dl></>}
      {result?.checklist && (result.checklist.length ? <><ol>{result.checklist.map(item=><li key={item}>{item}</li>)}</ol><p>来源：<code>{result.source}</code></p></> : <p>该 SDK 版本没有可核验资料。</p>)}
      {result?.evidence?.map(f=><details key={f.id}><summary>{f.id} · {f.observed_at}</summary><code>{f.source}</code><pre>{JSON.stringify(f.detail,null,2)}</pre></details>)}
      {result?.citations?.map(c=><article key={c.chunk_id}><pre>{c.excerpt}</pre>
        {c.source.startsWith("https://") ? <a href={c.source} target="_blank" rel="noreferrer">查看 SDK {c.version} 源码 · {c.chunk_id}</a> : <code>{c.version} · {c.source}</code>}</article>)}
      {result?.status==="insufficient_evidence" && <p>当前版本没有足够的资料。</p>}
      {report?.trace.map((step,i)=><p key={i} className="eyebrow">工具调用：{step.tool} / {step.status}</p>)}
      {report?.langfuse_trace_id && <p>Langfuse Trace ID {report.langfuse_url
        ? <a href={report.langfuse_url} target="_blank" rel="noreferrer" className="eyebrow">{report.langfuse_trace_id}</a>
        : <code>{report.langfuse_trace_id}</code>}</p>}
      {!report&&!error&&!loading&&<p>选择场景并运行，查看报告和原始证据。</p>}
    </section>
  </main>;
}
