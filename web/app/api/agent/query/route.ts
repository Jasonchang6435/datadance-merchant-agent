import {callBackend} from "../backend";
import {readBody} from "../body";

export async function POST(request: Request) {
  const body = await readBody(request);
  return typeof body === "string" ? callBackend("/agent/query", body) : body;
}
