"""Generate fresh checkout fault receipts and verify them via the built workbench."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess
import tempfile

from bdd.capture import ROOT, capture

if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="faults-", dir=artifacts))
    print(f"Local checkout output={out}", flush=True)
    capture(args.sdk, "isolated", out, faults=True)
    subprocess.run(["bash", "bdd/run-web.sh", "bdd/data/spring.json", out / "checkout.json"],
                   cwd=ROOT, check=True)
