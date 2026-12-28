export const base = () => process.env.MERCHANT_API_ORIGIN || "http://127.0.0.1:8000";

// Only the production gateway supplies an ID token. Never echo it to the browser.
export function identity(request?:Request):Record<string,string> {
  if (process.env.MERCHANT_RUNTIME!=="production" || !request) return {};
  const bearer=request.headers.get("authorization");
  return bearer ? {Authorization:bearer} : {};
}

export async function callBackend(path: "/agent/fixtures" | "/agent/query", body?: string, cookie?:string, request?:Request) {
  let task;
  try {
    task = body && JSON.parse(body)?.task;
  } catch {
    return Response.json({error:"Invalid JSON"}, {status:400});
  }
  // Chat can spend up to 45s on routing and 60s on SDK selection.
  const timeout = task === "chat" ? 115000 : ["knowledge","reconcile"].includes(task) ? 70000 : 5000;
  try {
    const response = await fetch(new URL(path, base()), {
      method: body === undefined ? "GET" : "POST",
      redirect:"error", headers: {"Content-Type": "application/json", ...identity(request), ...(cookie ? {cookie} : {})},
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(timeout),
    });
    return Response.json(await response.json(), {status: response.status, headers:{"Cache-Control":"private, no-store"}});
  } catch {
    return Response.json({error: "backend_unavailable"}, {status: 503});
  }
}
