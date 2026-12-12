const base = () => process.env.MERCHANT_API_ORIGIN || "http://127.0.0.1:8000";

export async function callBackend(path: "/agent/fixtures" | "/agent/query", body?: string) {
  try {
    const response = await fetch(new URL(path, base()), {
      method: body === undefined ? "GET" : "POST",
      headers: {"Content-Type": "application/json"},
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(body && JSON.parse(body)?.task === "knowledge" ? 65000 : 5000),
    });
    return Response.json(await response.json(), {status: response.status});
  } catch {
    return Response.json({error: "backend_unavailable"}, {status: 503});
  }
}
