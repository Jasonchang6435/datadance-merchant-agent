import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from fastapi.testclient import TestClient
from evaluations.production.support import generate,setup,issue,ORIGIN
from merchant_mvp.api import app


def before_all(c):
    if not __debug__:
        raise RuntimeError("Assertions required")
    c.key = generate()


def before_scenario(c,scenario):
    tmp = tempfile.TemporaryDirectory()
    c.add_cleanup(tmp.cleanup)
    c.root = Path(tmp.name)
    c.cfg,c.grants = setup(c.root,c.key)
    env = patch.dict(os.environ, MERCHANT_RUNTIME="production", MERCHANT_DIALOG_DIR=tmp.name,
                     MERCHANT_SECURITY_FILE=str(c.root/"security.json"), MERCHANT_STAFF_FILE=str(c.root/"staff.json"),
                     MERCHANT_LANGFUSE_ENABLED="0", MERCHANT_DIALOG_WRITER="0", MERCHANT_DDC_READONLY="0")
    env.start()
    c.add_cleanup(env.stop)
    c.client = TestClient(app,base_url=ORIGIN)
    c.add_cleanup(c.client.close)
    c.client.headers["authorization"] = "Bearer " + issue(c.key)
