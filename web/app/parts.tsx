import type {Report, Source} from "./types";
import type {Turn} from "./page";

export const toolNames:Record<string,string>={profile:"商户资料",reconcile:"DDC-Dev 对账",checkout:"支付与核销",diagnose:"会员交易",knowledge:"SDK 知识库",onboarding:"接入清单"};
const labels:Record<Source,string> = {
  none:"未查询业务数据", ddc_profile:"DDC-Dev · 商户资料", ddc_testnet_readonly:"DDC-Dev · 测试网",
  sdk_source:"SDK 源码", fixture:"本地回放 / 演示"
};

export function SourceLabel({report}:{report:Report}) {
  // Conversations saved before M1.3 could mark a clarification as a fixture.
  const source = report.tool_calls ? report.mode : "none";
  const remote = source==="ddc_profile" || source==="ddc_testnet_readonly";
  return <small className={remote?"real":""}>{labels[source]||"来源未知"}{report.error && remote?" · 未核实":""}</small>;
}

const paths:Record<string,string>={
  plus:"M12 5v14M5 12h14", up:"M12 20V4m-7 7 7-7 7 7",arrow:"M6 18 18 6M7 6h11v11",
  chat:"M5 4h14q2 0 2 2v10q0 2-2 2H9l-5 3v-3q-1 0-1-2V6q0-2 2-2Z",
  shop:"M4 11v10h16V11M2 9l3-6h14l3 6q-2 5-7 1-3 4-6 0-5 4-7-1Zm8 12v-6h4v6",
  grid:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  menu:"M3 6h18M3 12h18M3 18h18",panel:"M3 4h18v16H3zM14 4v16",
  trash:"M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
  shield:"M12 2 4 5v6q0 7 8 11 8-4 8-11V5ZM8 11l3 3 5-5",
  card:"M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM2 10h20M6 15h4",
  member:"M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21a8 7 0 0 1 16 0",
  code:"M7 7 2 12l5 5M17 7l5 5-5 5M14 4l-4 16",
  book:"M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
  file:"M5 2h10l5 5v15H5zM14 2v6h6M9 12h7M9 16h5",
  sliders:"M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM17 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z",
  close:"M6 6l12 12M6 18 18 6",check:"M5 12l4 4L19 6"
};
export function Icon({name}:{name:string}) {
  return <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>;
}

export function Mark() {
  return <img className="mark" src="/ddc.png" width="34" height="34" alt=""/>;
}

export function Evidence({turn,number,shown,close}:{turn?:Turn;number:number;shown:boolean;close:()=>void}) {
  return <aside className={shown?"shown":""}>
    <header><Icon name="panel"/>执行与证据<button className="mobile" onClick={close} aria-label="关闭证据"><Icon name="close"/></button></header>
    {!turn ? <div className="blank"><Icon name="file"/><b>等待首次查询</b><p>这里会显示工具执行记录、原始回执和引用来源。</p></div> :
      <div className="proof">
        <div className="caption">第 {number} 轮 · {turn.follow?"承接上文":"本轮提问"}</div>
        <b>{turn.question}</b>
        {turn.reports.map((r,i)=><div className="record" key={i}>
          <h3>{toolNames[r.decision||""]||"处理说明"}</h3>
          <SourceLabel report={r}/> <small>· {r.model||"本地规则"}</small>
          {r.trace.length===0 && <p>本轮未调用业务工具。</p>}
          {r.trace.map(step=><div className="step" key={step.tool}>
            {step.status==="ok"?<Icon name="check"/>:"!"}{toolNames[step.tool]||"分析结论"} · {step.status==="ok"?"已完成":step.status}
          </div>)}
          {r.result?.hashes && Object.entries(r.result.hashes).map(([k,v])=>
            <details key={k}><summary>{k==="deploy"?"部署":k==="mint"?"发卡":"事件"}交易哈希</summary><code>{v}</code></details>)}
          {r.result?.reason && <code>{r.result.reason}</code>}
          {r.result?.attempts?.map(a=><details key={a.tx_hash}><summary>{a.step==="pay"?"支付":"核销"} · {a.status===null?"待确认":a.status?"成功":"失败"}</summary>
            区块 {a.block??"未知"}<br/><code>{a.tx_hash}</code></details>)}
          {r.result?.evidence?.map(e=><details key={e.id}><summary>{e.source}</summary>{e.observed_at}<pre>{JSON.stringify(e.detail,null,2)}</pre></details>)}
          {r.result?.citations?.map(c=><details key={c.chunk_id}><summary>{c.chunk_id} · {c.version}</summary>
            <pre>{c.excerpt}</pre>{c.source.startsWith("https://")?<a href={c.source} target="_blank" rel="noreferrer">查看源码 ↗</a>:c.source}</details>)}
          {r.result && <details><summary>完整查询结果</summary><pre>{JSON.stringify(r.result,null,2)}</pre></details>}
        </div>)}
        {turn.explanation && <p>本机 Qwen 根据证据生成解释，核验结论由规则给出。</p>}
        {turn.langfuse_url && <a href={turn.langfuse_url} target="_blank" rel="noreferrer">Langfuse 追踪 ↗<br/><code>{turn.langfuse_trace_id}</code></a>}
      </div>}
  </aside>;
}
