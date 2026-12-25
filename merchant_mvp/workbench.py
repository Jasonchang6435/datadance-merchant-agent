"""The web tool accepts fixed public samples only. No signer or arbitrary RPC."""
import json
import os
from pathlib import Path
from time import monotonic
from typing import Literal

from pydantic import BaseModel, ConfigDict

from scripts.membership import reconcile as membership
from . import ddc_readonly as token

Sample = Literal["membership", "deployment", "event"]
MANIFEST = json.loads((Path(__file__).resolve().parents[1] / "data/membership_ddc_dev.json").read_text())
CHAIN = int(token.CHAIN_ID, 16)


class SampleArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sample: Sample


def enabled():
    return os.getenv("MERCHANT_DDC_READONLY") == "1"


def samples():
    return {"enabled": enabled(), "chain_id": CHAIN,
            "hashes": {"membership": MANIFEST["pair"], "deployment": {"deploy": token.TX},
                       "event": {"event": token.EVENT_TX}}}


def check_sample(sample: Sample) -> dict:
    if not enabled():
        raise ValueError("readonly_disabled")
    deadline = monotonic() + 60
    is_pair = sample == "membership"

    def send(url, body):
        budget = deadline - monotonic()
        if budget <= 0:
            error = membership.VerificationError if is_pair else token.Unavailable
            raise error("deadline_exceeded")
        post = membership.post if is_pair else token.post
        return post(url, body, timeout=min(15, budget))

    if is_pair:
        result = membership.reconcile(MANIFEST["pair"], MANIFEST["spec"], send)
    else:
        result = token.reconcile(send, sample=sample)
    return dict(result, sample=sample, chain_id=CHAIN, hashes=samples()["hashes"][sample],
                resend_allowed=False)
