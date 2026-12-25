"use strict";
const $ = id => document.getElementById(id);
const genesis = "0x957f16f5e222ab4696ffc9b97b8bcfae9cb59a3f8caa53eef194435e931c391f";
const hex = n => "0x" + n.toString(16);
const units = n => (n / 10n ** 18n) + "." + (String(n % 10n ** 18n).padStart(18, "0").replace(/0+$/, "") || "0");
const validHash = s => /^0x[0-9a-f]{64}$/i.test(s);
let provider, account, spec, state, key, ready, busy = false, invalidated = false;
const rpc = (method, ...params) => provider.request({method, params});
function check(ok, message) { if (!ok) throw new Error(message); }
function status(text, error=false) {
  $("status").textContent = text;
  $("status").className = error ? "error" : "";
}
function lock() {
  for (const id of ["mint","deploy","refresh","recover","connect","budget","network"]) $(id).disabled = true;
}
function changed() {
  if (!account) return;
  invalidated = true;
  lock();
  status("账户或网络已变动，请重新加载页面。", true);
}
function save() { localStorage.setItem(key, JSON.stringify(state)); }
function budget(input = $("budget").value) {
  const raw = input.trim();
  check(/^[0-9]{1,12}(\.[0-9]{1,18})?$/.test(raw), "请先填写 Gas 总预算。");
  const [whole, frac=""] = raw.split(".");
  return BigInt(whole + frac.padEnd(18,"0"));
}
async function identity() {
  check(await rpc("eth_chainId") === "0xaddc", "请在 MetaMask 切换到 DDC-Dev 44508 后重新加载。");
  const block = await rpc("eth_getBlockByNumber","0x0",false);
  check(block?.number === "0x0" && block.hash === genesis, "创世块不匹配。");
  check((await rpc("eth_accounts"))[0]?.toLowerCase() === account && !invalidated, "账户或网络已变动。");
}
async function receipt(hash, data, to) {
  check(validHash(hash), "交易哈希格式有误。");
  const r = await rpc("eth_getTransactionReceipt",hash);
  check(r, "尚无回执，请稍后只读刷新，勿重复发送。");
  check(r.transactionHash.toLowerCase() === hash && r.status === "0x1", "回执不符或交易执行失败，请人工核对。");
  const tx = await rpc("eth_getTransactionByHash", hash);
  check(tx && tx.hash.toLowerCase() === hash && tx.from.toLowerCase() === account &&
        (tx.to?.toLowerCase() ?? null) === to && tx.input === data && BigInt(tx.value) === 0n &&
        tx.blockHash === r.blockHash, "交易内容与预定操作不符。");
  const block = await rpc("eth_getBlockByNumber",r.blockNumber,false);
  check(block?.hash === r.blockHash, "回执区块无法核验。");
  return {r, fee:BigInt(r.gasUsed) * BigInt(r.effectiveGasPrice ?? tx.gasPrice)};
}
async function comparePair() {
  const label = $("comparison");
  label.textContent = "已发放，正在独立核对 DDC-Dev 与 Explore。无需再次签名。";
  try {
    const response = await fetch("/verify", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({deploy:state.deploy, mint:state.mint}),
      signal:AbortSignal.timeout(120000)
    });
    check(response.ok, "unavailable");
    const report = await response.json();
    if (invalidated) return;
    label.textContent = report.outcome === "matched" ?
      "双源核验通过。部署区块 " + report.deploy_block + "，发放区块 " + report.mint_block +
      "，匹配会员事件 " + report.mint_logs + " 条。尚未检查最终性。" :
      "双源核验待确认（" + report.stage + " / " + report.reason + "）。请只读刷新，不要重发。";
  } catch {
    label.textContent = "暂时无法核对两侧数据。可稍后只读刷新，不要重发。";
  }
}
async function inspect() {
  ready = null;
  $("comparison").textContent = "";
  await identity();
  const price = BigInt(await rpc("eth_gasPrice"));
  const balance = BigInt(await rpc("eth_getBalance",account,"latest"));
  $("account").textContent = account + " · 余额 " + units(balance);
  $("deployed").textContent = state.deploy || "";
  $("minted").textContent = state.mint || "";
  $("quote").textContent = "";
  check(!state.pending, "上次请求状态未知，请核对 MetaMask 活动并从已有交易恢复。");
  let spent = 0n;
  let tx = {from:account,value:"0x0",data:spec.creation};
  if (state.deploy) {
    const {r,fee} = await receipt(state.deploy,spec.creation,null);
    spent = fee;
    const address = r.contractAddress?.toLowerCase();
    check(/^0x[0-9a-f]{40}$/.test(address), "缺少部署地址。");
    $("deployed").textContent += " · 合约 " + address;
    const read = data => rpc("eth_call", {to:address,data},"latest");
    check(await rpc("eth_getCode",address,"latest") === spec.runtime, "运行时代码不匹配。");
    check(await read(spec.owner) === "0x" + "0".repeat(24) + account.slice(2), "合约所有者不匹配。");
    const supply = BigInt(await read(spec.supply));
    if (state.mint) {
      const mint = await receipt(state.mint,spec.mint,address);
      const events = mint.r.logs.filter(log => !log.removed && log.address.toLowerCase() === address &&
        log.data === "0x" && JSON.stringify(log.topics) === JSON.stringify(spec.topics));
      check(events.length === 1 && supply === 1n && await read(spec.holder) === spec.topics[2], "事件或会员状态不符。");
      status("部署、所有者、Transfer 事件和持有人均已核验。两笔实际费用 " + units(spent+mint.fee) + "。");
      await comparePair();
      return;
    }
    check(supply === 0n, "已有会员，请从已有交易恢复，禁止重复发放。");
    tx = {from:account,value:"0x0",to:address,data:spec.mint};
  }
  const gas = (BigInt(await rpc("eth_estimateGas",tx)) * 12n + 9n)/10n;
  const reserve = state.deploy ? 0n : 150000n * price;
  const ceiling = spent + gas*price + reserve;
  $("quote").textContent = "本笔建议费用上限 " + units(gas*price) + "，含已支付及预留共 " + units(ceiling) + "。以钱包确认页为准。";
  check(balance >= gas*price + reserve, "余额不足，需补充测试币。");
  ready = {action:state.deploy ? "mint":"deploy", tx:{...tx,gas:hex(gas),gasPrice:hex(price)}, ceiling};
  status("链身份和账户已核实。请核对预算后在 MetaMask 中确认。");
}
async function send(action) {
  await inspect();
  check(ready?.action === action && budget() >= ready.ceiling, "超出预算或流程状态已变化。");
  await identity();
  if (state.deploy && state.budget) {
    check(budget() <= budget(state.budget), "不可提高部署时确认的预算。");
  }
  state.budget = $("budget").value;
  state.pending = action;
  save();
  let hash;
  try {
    hash = await rpc("eth_sendTransaction", ready.tx);
  } catch (e) {
    if (e.code === 4001) { delete state.pending; save(); }
    throw e;
  }
  check(validHash(hash), "钱包未返回有效哈希，请人工核对。");
  state[action] = hash.toLowerCase();
  delete state.pending;
  save();
  $(action === "deploy" ? "deployed" : "minted").textContent = state[action];
  status("交易已提交，等待回执。请勿重发。");
  for (let attempt = 0; attempt < 10 && !invalidated; attempt++) {
    if (await rpc("eth_getTransactionReceipt",state[action])) break;
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
  if (!invalidated) await inspect();
}
async function run(fn) {
  if (busy || invalidated) return;
  busy = true;
  lock();
  status("正在核验，请稍候…");
  try { await fn(); }
  catch (e) {
    ready = null;
    status(e.code === 4001 ? "已取消。可只读刷新。" : e.code ? "钱包请求失败，错误码 " + e.code + "。请检查账户和交易记录。" : e.message,true);
  } finally {
    busy = false;
    if (!invalidated) {
      $("network").disabled = false;
      $("connect").disabled = !!account;
      $("refresh").disabled = $("recover").disabled = !account;
      $("budget").disabled = !!state?.deploy && !!state?.budget;
      if (ready && !state.pending) $(ready.action).disabled = false;
    }
  }
}
window.addEventListener("eip6963:announceProvider", event => {
  if (event.detail?.info?.rdns === "io.metamask" && !provider) {
    provider = event.detail.provider;
    provider.on("chainChanged",changed);
    provider.on("accountsChanged",changed);
    status("已检测到 MetaMask。请选择 DDC-Dev 测试账户。");
  }
});
window.dispatchEvent(new Event("eip6963:requestProvider"));
if (!provider) status("请在已安装并启用 MetaMask 的 Chrome 中打开。");
$("network").onclick = () => run(async () => {
  check(provider,"未检测到 MetaMask 插件。");
  try {
    await rpc("wallet_switchEthereumChain",{chainId:"0xaddc"});
  } catch (e) {
    if (e.code === 4902) throw new Error("尚未添加 DDC-Dev。请按团队配置在 MetaMask 中添加链 ID 44508 的网络。");
    throw e;
  }
  if (!invalidated) status("请连接测试账户，页面将继续核对创世块。");
});
$("connect").onclick = () => run(async () => {
  check(provider,"未检测到 MetaMask 插件。");
  spec = await (await fetch("/plan.json")).json();
  const address = (await rpc("eth_requestAccounts"))[0]?.toLowerCase();
  check(/^0x[0-9a-f]{40}$/.test(address),"未连接账户。");
  key = "ddc:44508:membership:v1:" + address;
  state = JSON.parse(localStorage.getItem(key) || "{}");
  account = address;
  $("budget").value = state.budget || "";
  await inspect();
});
$("refresh").onclick = () => run(inspect);
$("recover").onclick = () => run(async () => {
  const deploy = $("deployHash").value.trim().toLowerCase();
  const mint = $("mintHash").value.trim().toLowerCase();
  check(validHash(deploy) && (!mint || validHash(mint)), "请填写正确的交易哈希。");
  check(!state.deploy || state.deploy === deploy, "与本机已记录的部署交易冲突。");
  check(!state.mint || state.mint === mint, "与已记录的 mint 冲突。");
  check(!state.pending || state.pending === "deploy" || mint, "请提供尚未确认的 mint 哈希。");
  const prev = state;
  state = {deploy,mint,budget:prev.budget || $("budget").value};
  try { await inspect(); save(); } catch (e) { state = prev; throw e; }
});
for (const action of ["deploy","mint"]) {
  $(action).onclick = () => run(async () => {
    check(ready?.action === action, "请先核验状态。");
    check(budget() >= ready.ceiling, "预算不足，请核对后只读刷新。");
    await navigator.locks.request(key,{ifAvailable:true},async token => {
      check(token && JSON.stringify(state) === (localStorage.getItem(key) || "{}"), "另一个页面已操作，请重新加载。");
      await send(action);
    });
  });
}
