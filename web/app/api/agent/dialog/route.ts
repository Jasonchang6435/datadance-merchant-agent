import {base} from "../backend";
import {readBody} from "../body";

export async function POST(request: Request) {
  const origin = request.headers.get("origin");
  if (origin && !["http://","https://"].some(scheme=>origin===scheme+request.headers.get("host")))
    return Response.json({}, {status:403});
  const body = await readBody(request);
  if (typeof body !== "string") return body;
  const cookie = request.headers.get("cookie")?.match(/(?:^|;\s*)(ddc_dialog=[a-f0-9]{64})(?:;|$)/)?.[1];
  try {
    const response = await fetch(new URL("/agent/dialog",base()), {
      method:"POST", body, redirect:"error", cache:"no-store",
      headers:{"Content-Type":"application/json", ...(cookie ? {cookie} : {})},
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
