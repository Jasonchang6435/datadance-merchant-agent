import {callBackend} from "../backend";

export const dynamic = "force-dynamic";
export async function GET(request:Request) {
  const cookie = request.headers.get("cookie")?.match(/(?:^|;\s*)((?:__Host-)?ddc_staff=[a-f0-9]{64})(?:;|$)/)?.[1];
  return callBackend("/agent/fixtures", undefined, cookie,request);
}
