from fastapi.testclient import TestClient

from bdd.offline import isolate
from merchant_mvp.api import app


def before_all(context):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    isolate(context.add_cleanup)
    context.client = TestClient(app)
    context.add_cleanup(context.client.close)
