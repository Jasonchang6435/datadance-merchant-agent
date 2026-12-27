"use client";

import {useEffect, useRef, useState} from "react";
import type {Fixtures, Report, Sample} from "./types";
import {Evidence, Icon, Mark, toolNames} from "./parts";
import "./dialog.css";
import {Gate, type Session} from "./staff";

type Shop = "north"|"south";
type Options = {sample?:Sample|null; checkout:string; membership:string; version:string};
type Index = {thread:string; title:string; revision:number; updated:number};
export type Turn = {explanation?:string; question:string; answer:string; reports:Report[]; time:string; follow?:string;
  langfuse_url?:string; langfuse_trace_id?:string};
type Conversation = {thread:string; revision:number; options:Options; turns:Turn[]};
type Event = {type:"explanation"|"planning"|"tool"|"delta"|"conflict"|"error"|"done"; tool:string; text:string;
  thread:string; revision:number; turn:Turn};
const defaults = {checkout:"paid",membership:"behind",version:"0.4.0"};
const shops = {north:"北岸店",south:"南山店"};
const live:Record<Sample,string>={
  membership:"Membership · 部署和发卡",deployment:"DDCTEST · 部署记录",event:"DDCTEST · 事件日志"
};
const examples = [
  ["card","支付与核销","我已经付款了，为什么券还在？"],
  ["member","会员排查","这笔会员交易到账了吗？"],
  ["code","SDK 知识库","JsonRpcProvider 是干什么的？"],
  ["book","接入指南","接入 SDK 前需要准备什么？"]
];
const scenes:Record<string,string> = {behind:"索引落后", visible:"已查到记录", pending:"等待回执",
  wrong_chain:"网络不受支持",reverted:"交易失败",unknown:"索引进度未知",mismatch:"索引缺少记录"};
const storageKey = (shop:Shop)=>"ddc-active-"+shop;

async function call(view:string,shop:Shop, op:string, params:object={}) {
  const res = await fetch("/api/agent/dialog",{method:"POST",headers:{"Content-Type":"application/json","x-ddc-view":view},
    body:JSON.stringify({op,shop,...params})});
  if (res.status===401 && view) window.dispatchEvent(new Event("ddc-locked"));
  if (!res.ok) throw Error(res.status===409 ? "对话已更新或已达 40 轮，请重新打开或新建对话。" :
    res.status===404 ? "找不到这个对话，可能已删除或过期。" : "无法连接本机服务，请刷新重试。");
  return res;
}

async function* events(res:Response) {
  if (!res.body) throw Error("未收到回答，请从历史记录恢复。");
  const reader=res.body.getReader(), decoder=new TextDecoder();
  let buf="";
  try {
    for (;;) {
      const {done,value}=await reader.read();
      if (done) break;
      buf+=decoder.decode(value,{stream:true});
      const lines=buf.split("\n");
      buf=lines.pop()!;
      for (const line of lines) yield JSON.parse(line) as Event;
    }
  } finally {reader.releaseLock();}
}

export default function Home() {
  return <Gate>{(access,logout)=><Workspace key={access.view||"demo"} access={access} logout={logout}/>}</Gate>;
}

function Workspace({access,logout}:{access:Session;logout:()=>void}) {
  const saved=sessionStorage.getItem("ddc-shop")==="south"?"south":"north";
  const [shop,setShop]=useState<Shop>(access.shops && !access.shops[saved] ? Object.keys(access.shops)[0] as Shop : saved);
  function change(next:Shop) {
    sessionStorage.setItem("ddc-shop",next);
    setShop(next);
  }
  if(!shop) return <div className="boot">商户工作台</div>;
  return <Desk access={access} logout={logout} key={shop} shop={shop} change={change}/>;
}

function Desk({shop,change,access,logout}:{shop:Shop;change:(s:Shop)=>void;access:Session;logout:()=>void}) {
  const staff=access.shops?.[shop];
  const request = (shop:Shop,op:string,params?:object)=>call(access.view||"",shop,op,params);
  const [fixtures,setFixtures]=useState<Fixtures>();
  const [items,setItems]=useState<Index[]>([]);
  const [chat,setChat]=useState<Conversation>();
  const [options,setOptions]=useState<Options>(defaults);
  const [draft,setDraft]=useState("");
  const [pending,setPending]=useState("");
  const [stage,setStage]=useState("");
  const [comment,setComment]=useState("");
  const [partial,setPartial]=useState("");
  const [busy,setBusy]=useState(true);
  const [error,setError]=useState("");
  const [selected,select]=useState(-1);
  const [drawer,show]=useState("");
  const [confirm,askDelete]=useState(false);
  const [settings,configure]=useState(false);
  const input=useRef<HTMLTextAreaElement>(null);
  const end=useRef<HTMLDivElement>(null);
  const turns=chat?.turns || [];
  const current=turns[selected];
  const locked=useRef(false);

  async function list() {
    const rows:Index[]=await (await request(shop,"list")).json();
    setItems(rows);
    return rows;
  }
  function replace(doc?:Conversation) {
    setChat(doc);setOptions(doc?.options || defaults);select(doc ? doc.revision-1 : -1);
    setError("");setDraft("");show("");configure(false);askDelete(false);
    if (doc) sessionStorage.setItem(storageKey(shop),doc.thread);
    else sessionStorage.removeItem(storageKey(shop));
  }
  async function open(thread:string) {
    setBusy(true);
    try {replace(await (await request(shop,"open",{thread})).json());}
    catch {setError("对话不可用，请刷新历史记录。");}
    finally {setBusy(false);}
  }
  useEffect(()=>{
    let active=true;
    (async()=>{
      const f=await fetch("/api/agent/fixtures");
      if(!f.ok) throw Error();
      const fixtures=await f.json();
      if(!active) return;
      setFixtures(fixtures);
      const rows=await list();
      const saved=sessionStorage.getItem(storageKey(shop));
      if(active && saved && rows.some(row=>row.thread===saved)) await open(saved);
    })().catch(()=>setError("无法载入本机工作台，请刷新重试。")).finally(()=>{if(active)setBusy(false);});
    return ()=>{active=false;};
  },[shop]);
  useEffect(()=>{end.current?.scrollIntoView({block:"end"});},[turns.length,pending,partial,chat?.thread]);

  async function remove() {
    if(!chat||busy) return;
    setBusy(true);
    try {await request(shop,"delete",{thread:chat.thread,revision:chat.revision});replace();await list();}
    catch {setError("无法删除，可能已有新消息。请刷新后确认。");}
    finally {setBusy(false);}
  }

  async function send(value:string) {
    const question=value.trim();
    if(!question||busy||locked.current||!fixtures) return;
    if (/ddc_[a-z0-9_-]{32,}|访问码|私钥|助记词|密钥|private key|seed phrase|sk-[\w-]{12,}|\b[a-f0-9]{64}\b/i.test(question)) {
      setDraft(""); setError("已在浏览器拦截敏感内容，未发送。请勿输入钱包或客户资料。");return;
    }
    locked.current=true;
    setBusy(true);setError("");setDraft("");setPending(question);setStage("正在理解问题");
    configure(false);show("");askDelete(false);
    try {
      const res=await request(shop,"send",{question, ...(chat ? {thread:chat.thread,revision:chat.revision}:{options:staff?{sample:options.sample,version:options.version}:options})});
      for await(const event of events(res)) {
        if(event.type==="tool") setStage("正在查询 · "+toolNames[event.tool]);
        if(event.type==="explanation") setComment(event.text);
        if(event.type==="delta") setPartial(s=>s+event.text);
        if(event.type==="conflict") throw Error("对话已变更或历史已满。请刷新重试，最多保留 50 个对话。");
        if(event.type==="done") {
          setChat({thread:event.thread,revision:event.revision,options,turns:[...turns,event.turn]});
          select(event.revision-1);
          sessionStorage.setItem(storageKey(shop),event.thread);
          await list().catch(()=>setError("已收到回答，历史列表刷新失败。"));
          return;
        }
      }
      throw Error("回答中断，请先从历史记录核对本轮结果。");
    } catch(e) {setError(e instanceof Error ? e.message : "暂时无法回答。");setDraft(question);}
    finally {locked.current=false;setPending("");setPartial("");setComment("");setBusy(false);input.current?.focus();}
  }

  const topic=turns.at(-1)?.reports[0].decision;
  const sample=options.sample;
  const suggestions=sample ? ["交易哈希是什么？","查看依据","再查一次"] : topic==="profile" ? ["查看依据","再查一次","怎么回复顾客？"] : topic==="clarify" ? ["订单","会员","接入清单"] :
    turns.at(-1)?.reports.length===2 ? ["订单","会员"] :
    turns.at(-1)?.reports[0].result ? ["那我下一步该怎么办？","怎么回复顾客？","再简短一点","查看依据","再查一次"] : [];
  return <div className="desk" onKeyDown={e=>{if(e.key==="Escape"){show("");configure(false);askDelete(false);}}}>
    {drawer && <button className="veil" aria-label="关闭面板" onClick={()=>show("")}/>}
    <nav className={drawer==="nav"?"shown":""}>
      <div className="brand"><Mark/>DataDance</div>
      <button className="create" disabled={busy} onClick={()=>{replace();input.current?.focus();}}>
        <Icon name="plus"/>新建对话</button>
      <div className="caption">最近对话</div>
      <div className="history">
        {!items.length && <p>发送问题后，对话会保留在这里。</p>}
        {items.map(i=><button key={i.thread} disabled={busy} className={chat?.thread===i.thread?"active":""}
          onClick={()=>open(i.thread)}><Icon name="chat"/><span>{i.title}</span></button>)}
      </div>
      {staff ? <button className="manual" onClick={logout}><Icon name="shield"/>{access.employee} · 退出</button> : <a className="manual" href="/tools"><Icon name="grid"/>高级工具 <Icon name="arrow"/></a>}
      <label className="shop"><Icon name="shop"/><select aria-label={staff?"授权门店":"演示门店"} disabled={busy} value={shop}
        onChange={e=>change(e.target.value as Shop)}>
        {access.shops ? Object.entries(access.shops).map(([k,v])=><option key={k} value={k}>{v.name}</option>) : Object.entries(shops).map(([k,name])=><option key={k} value={k}>{name} · 演示</option>)}
      </select></label>
    </nav>
    <main className="conversation">
      <header><button className="mobile" aria-label="打开历史" onClick={()=>show("nav")}><Icon name="menu"/></button>
        <strong>商户工作台</strong><span className="shop-label">{staff?.name||shops[shop]}</span><span className="readonly"><Icon name="shield"/>只读</span>
        <div className="stretch"/>
        <span className="model"><i className={fixtures?.local_planner?"on":""}/>{fixtures?.local_planner?"Qwen · 本机":"离线模式"}</span>
        {chat && <button disabled={busy} className="trash" onClick={()=>askDelete(true)} aria-label="删除对话"><Icon name="trash"/></button>}
        <button className="inspect" onClick={()=>show("proof")}><Icon name="panel"/>证据</button>
      </header>
      {confirm && <div role="alert" className="confirm">永久删除本对话及本地记录？
        <button onClick={()=>askDelete(false)}>取消</button><button onClick={remove}>确认删除</button></div>}
      <div className="timeline">
        {!turns.length && !pending ? <div className="intro">
          <Mark/><h1>今天想核对什么？</h1>
          <p>{sample?"读取真实测试网回执和 Explore 索引，仅核对所选公开样本。":staff ? "付款与核销来自本地回放，未接入真实门店订单。" : "查询演示订单、会员和 SDK，或切换到真实测试网。"}</p>
          {staff?.profile && !sample && <button className="profile-card" disabled={busy} onClick={()=>send("帮我看看当前门店的商户资料")}>
            <Icon name="shop"/><b>查询商户资料</b><small>DDC-Dev · 实时只读</small><Icon name="arrow"/></button>}
          {sample ? <div className="examples liveCards">
            {["核对这笔交易的链上回执和日志","这笔交易的区块和哈希是什么？"].map(q=>
              <button key={q} disabled={busy} onClick={()=>send(q)}><Icon name="file"/><b>DDC-Dev · 实时核验</b><Icon name="arrow"/><span>{q}</span></button>)}
          </div> :
          <div className="examples">{examples.map(([icon,title,q])=>
            <button key={icon} disabled={busy} onClick={()=>send(q)}>
              <Icon name={icon}/><b>{title}</b><Icon name="arrow"/><span>{q}</span>
            </button>)}</div>}
        </div> : <div className="turns">
          {turns.map((t,i)=><div className="turn" key={i}>
            <div className="question">{t.question}</div>
            <div className="speaker"><Mark/>DataDance <small className={sample||t.reports[0].mode==="ddc_profile"?"real":""}>{t.reports[0].mode==="ddc_profile"?"DDC-Dev · 商户资料":sample?"DDC-Dev · 测试网":t.reports[0].mode==="sdk_source"?"SDK 源码" :t.reports[0].trace.length?"本地回放 / 演示":"未查询业务数据"}</small><small>{new Date(t.time).toLocaleTimeString("zh-CN",{hour:"2-digit",minute:"2-digit"})}</small></div>
            {t.explanation && <div className="reply">{t.explanation}</div>}
            <div className={t.explanation?"fact-card":"reply"}>{t.answer}</div>
            <button className={"source "+(i===selected?"chosen":"")} onClick={()=>{select(i);if(innerWidth<=1100)show("proof");}}>
              <Icon name="file"/>{t.reports.map(r=>toolNames[r.decision||""]||"处理说明").join(" · ")} · 查看依据 <Icon name="arrow"/></button>
          </div>)}
          {pending && <><div className="question">{pending}</div><div role="status" className="speaker"><Mark/>{comment||partial||stage+"…"}</div></>}
          {!busy && <div className="suggest">{suggestions.map(q=><button key={q} onClick={()=>send(q)}>{q}</button>)}</div>}
          <div ref={end}/>
        </div>}
      </div>
      <footer>
        <div className="sources">
          <label>数据源<select aria-label="数据源" disabled={!!chat||busy} value={sample||""}
            onChange={e=>{setOptions({...options,sample:(e.target.value||null) as Sample|null});configure(false);setDraft("");}}>
            <option value="">{staff?.profile?"商户资料、本地回放与 SDK":"模拟业务与 SDK 资料"}</option>
            {Object.entries(live).map(([k,v])=><option key={k} value={k} disabled={!fixtures?.ddc.enabled}>DDC-Dev · {v}</option>)}
          </select></label>
          {sample ? <small className="real">实时只读 · 链 44508</small> :
            !chat && fixtures?.ddc.enabled && <button className="real" type="button" disabled={busy}
              onClick={()=>{setOptions({...options,sample:"membership"});configure(false);setDraft("");}}>查真实测试网 ↗</button>}
        </div>
        {error && <p role="alert">{error}</p>}
        {settings && <div className="settings">
          <strong>演示数据</strong>
          {chat && <small>本次对话已绑定条件。新建对话后可更换。</small>}
          <label>订单状态<select disabled={!!chat} value={options.checkout} onChange={e=>setOptions({...options,checkout:e.target.value})}>
            {Object.entries(fixtures?.checkout.scenarios||{}).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
          <label>会员交易<select disabled={!!chat} value={options.membership} onChange={e=>setOptions({...options,membership:e.target.value})}>
            {fixtures?.scenarios.map(k=><option key={k} value={k}>{scenes[k]||k}</option>)}</select></label>
          <label>知识库版本<select disabled={!!chat} value={options.version} onChange={e=>setOptions({...options,version:e.target.value})}>
            {["0.4.0","fixture-v1","fixture-v2","unavailable"].map(k=><option key={k}>{k}</option>)}</select></label>
        </div>}
        <form onSubmit={e=>{e.preventDefault();send(draft);}}>
          <textarea aria-label="商户问题" ref={input} value={draft} rows={2} maxLength={320} placeholder={sample?"询问所选 DDC-Dev 交易的回执、区块或日志…":chat?"继续追问这笔记录…":"询问订单、会员交易或 SDK 接入…"}
            onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send(draft);}}}/>
          <div className="actions">
            {sample ? <small>固定公开样本 · 不签名</small> : staff ? <small>订单回放 · {fixtures?.checkout.scenarios[staff.replay]}</small> : <button type="button" disabled={busy} aria-expanded={settings} onClick={()=>configure(!settings)}><Icon name="sliders"/>演示数据</button>}
            <span className="stretch"/><small>{draft.length ? draft.length+"/320":"⇧ Enter 换行"}</small>
            <button className="send" disabled={busy||!draft.trim()||!fixtures} aria-label="发送"><Icon name="up"/></button>
          </div>
        </form>
        <small>更换数据源请新建对话 · {staff?"退出后清除会话":"本机保留 7 天"} · 请勿输入密钥或客户信息</small>
      </footer>
    </main>
    <Evidence turn={current} number={selected+1} shown={drawer==="proof"} close={()=>show("")}/>
  </div>;
}
