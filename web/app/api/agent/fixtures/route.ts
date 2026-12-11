import {callBackend} from "../backend";

export const dynamic = "force-dynamic";
export async function GET() { return callBackend("/agent/fixtures"); }
