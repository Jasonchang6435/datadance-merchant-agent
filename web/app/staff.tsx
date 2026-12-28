"use client";

import {useEffect, useState, type ReactNode} from "react";
import {Mark} from "./parts";

export type Session = { mode:"demo"|"staff"|"oidc"; view?:string; employee?:string; expires?:number;
  shops?:Record<string,{name:string; profile:boolean; replay:string}> };

async function session(op:string, view="", code?:string):Promise<Session> {
  const r=await fetch("/api/agent/session",{method:"POST",cache:"no-store",
    headers:{"Content-Type":"application/json","x-ddc-view":view},body:JSON.stringify({op,code})});
  if (r.status===401 && (op==="status"||op==="oidc")) {
    window.location.assign("/oauth2/start?rd=/");
    throw Error("企业登录已过期，请重新登录。");
  }
  if (r.status===403) throw Error("当前账号没有工作台权限，请联系管理员。");
  if (r.status===429) throw Error("登录过于频繁，请稍后重试。");
  if (!r.ok) throw Error(r.status===401?"访问码无效或登录已变化。":"登录服务暂不可用，请稍后重试。");
  return r.json();
}

export function Gate({children}:{children:(access:Session,logout:()=>void)=>ReactNode}) {
  const [access,set]=useState<Session>();
  const [error,warn]=useState("");
  const [busy,wait]=useState(false);
  useEffect(()=>{
    let active=true;
    session("status").then(s=>{if(active)set(s);}).catch(e=>{if(active)warn(e instanceof Error?e.message:"无法确认登录状态，请刷新页面。");});
    return ()=>{active=false;};
  },[]);
  useEffect(()=>{
    if (!access?.view) return;
    let active=true;
    const lock=()=>{if(active){set({mode:access.mode});warn("会话已结束，请重新登录。");}};
    const check=()=>session("status").then(s=>{if(s.view!==access.view)lock();}).catch(lock);
    const timer=setInterval(check,30000);
    const expiry=setTimeout(lock,Math.max(0,access.expires!*1000-Date.now()));
    window.addEventListener("focus",check);
    window.addEventListener("pageshow",check);
    window.addEventListener("ddc-locked",lock);
    return ()=>{
      active=false;clearInterval(timer);clearTimeout(expiry);
      window.removeEventListener("focus",check);
      window.removeEventListener("pageshow",check);
      window.removeEventListener("ddc-locked",lock);
    };
  },[access]);

  async function change(code?:string) {
    if(busy)return;
    wait(true);warn("");
    try {
      const action=access?.mode==="oidc" && !access.view ? "oidc" : code?"login":"logout";
      const result=await session(action,access?.view,code);
      set(result);
      if(action==="logout" && result.mode==="oidc") window.location.assign("/oauth2/sign_out");
    }
    catch(e){warn(e instanceof Error?e.message:"连接失败，请重试。");}
    finally {wait(false);}
  }
  if(!access)return <div className="boot">{error||"正在确认商户工作台权限…"}</div>;
  if(access.mode==="demo"||access.view)return <>
    {error && <div role="alert">{error}退出未完成，请重试。</div>}
    {children(access,()=>change())}</>;
  return <main className="staff-entry">
    <form onSubmit={e=>{
      e.preventDefault();
      const form=e.currentTarget, code=String(new FormData(form).get("code")).trim();
      form.reset();
      if (access.mode==="oidc" || code) change(code);
    }}>
      <div className="brand"><Mark/>DataDance</div>
      <h1>登录商户工作台</h1>
      {access.mode==="oidc" ? <p>使用当前企业身份进入已授权门店。</p> : <>
      <p>使用个人访问码，仅查看已授权的门店。</p>
      <label htmlFor="access-code">员工访问码</label>
      <input id="access-code" type="password" name="code" autoComplete="off" required maxLength={64}/></>}
      {error && <p role="alert">{error}</p>}
      <button disabled={busy}>{busy?"正在验证…":access.mode==="oidc"?"企业账号登录":"登录"}</button>
      <small>只读工作台 · 订单来自本地回放</small>
    </form>
  </main>;
}
