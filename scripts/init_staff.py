"""Generate local staff codes once. Run from the project root. Never print credentials."""
import argparse
import os
from pathlib import Path
import secrets
import sys

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from merchant_mvp.merchant_profile import URL
from merchant_mvp.staff import Grants, digest


def provision(folder, app=None):
    shops = {"north":{"name":"北岸店", "replay":"paid"}, "south":{"name":"南山店", "replay":"completed"}}
    if app:
        body = httpx.get(URL, params={"appId":app}, timeout=10, trust_env=False).raise_for_status().json()
        if body["code"] != 0 or body["data"]["appId"] != app:
            raise ValueError("SDK demo binding unavailable")
        shops["north"]["profile"] = {"app":app, "site":body["data"]["siteId"]}
    grants = {"north-clerk":["north"], "south-clerk":["south"], "manager":["north","south"]}
    codes = {name:"ddc_" + secrets.token_urlsafe(32) for name in grants}
    staff = {name:dict(digest=digest(codes[name]), shops=allowed) for name,allowed in grants.items()}
    config = Grants(shops=shops, staff=staff)
    folder.mkdir(parents=True, mode=0o700, exist_ok=False)
    for file, text in [("staff.local.json",config.model_dump_json(indent=2)),
                       ("login.txt", "\n".join(f"{k} {v}" for k,v in codes.items()))]:
        with os.fdopen(os.open(folder/file, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), "w") as handle:
            handle.write(text+"\n")
    print("Provisioned 3 staff, 2 replay shops, DDC-Dev profiles:", int(bool(app)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=Path("secrets/staff"))
    parser.add_argument("--sdk-demo", action="store_true", help="Pin the SDK MerchantDemo development app and returned site")
    args = parser.parse_args()
    provision(args.folder, "app_lpamitw02c3krhbk" if args.sdk_demo else None)
