"""Serve the BDD test application in a separate process, on loopback only."""
import sys
from pathlib import Path
from unittest.mock import patch

import uvicorn

from bdd.replay import Campaign
from merchant_mvp.api import app

if __name__ == "__main__":
    with (patch("merchant_mvp.agent.service", Campaign(sys.argv[2]).service),
          patch("merchant_mvp.checkout.FIXTURE", Path(sys.argv[3]))):
        uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]))
