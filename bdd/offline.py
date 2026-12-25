"""Keep the deterministic suite offline even on a configured development machine."""
import os
from unittest.mock import patch


def isolate(cleanup):
    for guard in (
        patch.dict(os.environ, MERCHANT_DDC_READONLY="0", MERCHANT_LANGFUSE_ENABLED="0"),
        patch("merchant_mvp.model_evidence.select", side_effect=lambda question, result: result),
        patch("merchant_mvp.planner.settings", return_value=None),
    ):
        guard.start()
        cleanup(guard.stop)
