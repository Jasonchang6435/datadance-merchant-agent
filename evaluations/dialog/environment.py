import os
import tempfile
from unittest.mock import patch

from fastapi.testclient import TestClient

from merchant_mvp.api import app


def before_scenario(context, scenario):
    folder = tempfile.TemporaryDirectory()
    context.add_cleanup(folder.cleanup)
    settings = patch.dict(os.environ, MERCHANT_DIALOG_DIR=folder.name, MERCHANT_LANGFUSE_ENABLED="0", MERCHANT_DIALOG_WRITER="0")
    settings.start()
    context.add_cleanup(settings.stop)

    def select(question, topic=None):
        # Deliberately wrong for follow-ups and unsafe requests.
        intent = "diagnose" if "会员" in question else "checkout" if "订单" in question or "付款" in question else "onboarding"
        return {"model": "test", "decision": intent}

    model = patch("merchant_mvp.planner.select_tool", side_effect=select)
    model.start()
    context.add_cleanup(model.stop)
    context.client = TestClient(app)
    context.add_cleanup(context.client.close)
