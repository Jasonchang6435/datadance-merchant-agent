from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from bdd.replay import Campaign, DEFAULT
from merchant_mvp.api import app


def before_all(context):
    if not __debug__:
        raise RuntimeError("BDD requires Python assertions")
    context.campaign = Campaign(context.config.userdata.get("replay", DEFAULT))
    port = context.config.userdata.get("web_port")
    if port:
        context.client = httpx.Client(base_url=f"http://127.0.0.1:{int(port)}/api", trust_env=False)
    else:
        context.client = TestClient(app)
        from bdd.offline import isolate
        isolate(context.add_cleanup)
        factory = patch("merchant_mvp.agent.service", context.campaign.service)
        factory.start()
        context.add_cleanup(factory.stop)
    context.add_cleanup(context.client.close)
    context.requests_seen = []
    context.add_cleanup(lambda: print(f"Agent requests={len(context.requests_seen)}"))
    print(f"seed={context.campaign.data['seed']}, receipts={len(context.campaign.txs)}")
