import {callBackend} from "../backend";

export async function POST(request: Request) {
  if (!request.headers.get("content-type")?.startsWith("application/json")) {
    return Response.json({error: "Expected application/json"}, {status: 415});
  }
  const reader = request.body?.getReader();
  if (!reader) return Response.json({error: "Request body required"}, {status: 400});
  const decoder = new TextDecoder();
  let size = 0, body = "";
  try {
    for (;;) {
      const {done,value} = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 4096) {
        await reader.cancel();
        return Response.json({error: "Payload too large"}, {status: 413});
      }
      body += decoder.decode(value, {stream:true});
    }
    return callBackend("/agent/query", body + decoder.decode());
  } catch {
    return Response.json({error: "Unreadable request"}, {status: 400});
  }
}
