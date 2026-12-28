"""Exercise the production Web proxy against an isolated, unbound staff file."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import time

import httpx

from init_staff import provision


def main():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)/"staff"
        provision(folder)
        config = str(folder/"staff.local.json")
        codes = dict(x.split() for x in (folder/"login.txt").read_text().splitlines())
        env = dict(os.environ, MERCHANT_STAFF_FILE=config, MERCHANT_DIALOG_DIR=tmp,
                   MERCHANT_LANGFUSE_ENABLED="0", MERCHANT_DIALOG_WRITER="0", MERCHANT_DDC_READONLY="0")
        api = [sys.executable,"-m","uvicorn","merchant_mvp.api:app","--host","127.0.0.1","--port","19651"]
        web = ["node","web/node_modules/next/dist/bin/next","start","web","--hostname","127.0.0.1","--port","19652"]
        processes = []
        try:
            processes.append(subprocess.Popen(api, env=env))
            processes.append(subprocess.Popen(web, env=dict(os.environ, MERCHANT_API_ORIGIN="http://127.0.0.1:19651")))
            with httpx.Client(base_url="http://127.0.0.1:19652/api/agent/",trust_env=False) as c:
                for _ in range(40):
                    if any(p.poll() is not None for p in processes):
                        raise RuntimeError("Isolated ports unavailable")
                    try:
                        r = c.post("session", json={"op":"status"})
                        if r.is_success and r.json()=={"mode":"staff"}:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(.5)
                else:
                    raise RuntimeError("Staff mode not ready")
                assert c.get("fixtures").status_code == 401
                assert c.post("session", headers={"Origin":"https://example.invalid"},json={"op":"login"}).status_code==403
                for emp, shop, expected, other in [("north-clerk","north","paid_pending_redeem","south"),
                                                    ("south-clerk","south","completed","north")]:
                    login = c.post("session", json={"op":"login","code":codes[emp]}).raise_for_status().json()
                    assert list(login["shops"]) == [shop]
                    c.headers["x-ddc-view"] = login["view"]
                    assert c.get("fixtures").is_success
                    assert c.post("dialog",json={"op":"list","shop":other}).status_code == 403
                    turn = c.post("dialog",json={"op":"send","shop":shop,"question":"订单"}).raise_for_status()
                    report = json.loads(turn.text.splitlines()[-1])["turn"]["reports"][0]
                    assert report["result"]["status"] == expected
                    c.post("session",json={"op":"logout"}).raise_for_status()
                    assert c.post("dialog",json={"op":"list","shop":shop}).status_code==401
                print("Web staff isolation OK: origin, 2 logins, scoped replays, denials, logout")
        finally:
            for p in processes:
                p.terminate()
                p.wait(timeout=15)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    main()
