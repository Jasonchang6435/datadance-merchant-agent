import {base} from "../agent/backend";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const r=await fetch(new URL("/ready",base()),{redirect:"error",cache:"no-store",signal:AbortSignal.timeout(2500)});
    const ready = r.ok && (await r.json()).ready===true;
    if(ready && process.env.MERCHANT_RUNTIME==="production" && process.env.MERCHANT_ORIGIN?.startsWith("https://"))
      return Response.json({ready:true});
  } catch {}
  return Response.json({ready:false},{status:503});
}
