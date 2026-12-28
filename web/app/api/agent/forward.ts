import {base,identity} from "./backend";
import {readBody} from "./body";

export async function forward(request: Request, path: "/agent/dialog"|"/agent/session") {
  const origin = request.headers.get("origin");
  if (process.env.MERCHANT_RUNTIME==="production" && (!origin || origin!==process.env.MERCHANT_ORIGIN))
    return Response.json({}, {status:403});
  if (origin && !["http://","https://"].some(scheme=>origin===scheme+request.headers.get("host")))
    return Response.json({}, {status:403});
  const body = await readBody(request);
  if (typeof body !== "string") return body;
  const cookie = (request.headers.get("cookie") || "").split(";").map(c=>c.trim())
    .filter(c=>/^(?:__Host-)?ddc_(staff|dialog)=[a-f0-9]{64}$/.test(c)).join("; ");
  const view = request.headers.get("x-ddc-view") || "";
  try {
    const response = await fetch(new URL(path,base()), {
      method:"POST", body, redirect:"error", cache:"no-store",
      headers:{"Content-Type":"application/json", "x-ddc-view":view, ...identity(request), ...(cookie ? {cookie} : {})},
      signal:AbortSignal.timeout(120000)
    });
    const headers = new Headers({"Content-Type":response.headers.get("content-type") || "application/json",
      "Cache-Control":"private, no-store","X-Accel-Buffering":"no"});
    const set = response.headers.get("set-cookie");
    if (set) headers.set("set-cookie",set);
    return new Response(response.body,{status:response.status,headers});
  } catch {
    return Response.json({}, {status:503});
  }
}
