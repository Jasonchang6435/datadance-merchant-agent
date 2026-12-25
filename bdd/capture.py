"""Run the SDK's local simulator without loading its project environment."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SIM = Path("tools/token-simulator")
FILES = [
    Path("dist/esm/index.js"), Path("src/abi/DDCNFT.json"), Path("src/abi/Membership.json"),
    *(SIM / name for name in (
        "robot.mjs", "robot-plan.mjs", "cli.mjs", "plan.mjs", "execution.mjs", "env.mjs",
        "campaign-ledger.mjs", "campaign-plan.mjs", "contracts/SimulationToken.sol",
        "config.robot-campaign.json",
    )),
]


def capture(sdk, seed, out, *, faults=False):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for path in FILES:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(sdk / path, root / path)
        digest = hashlib.sha256((root / "src/abi/Membership.json").read_bytes()).hexdigest()
        if digest != "71664fc14d0c34a6317e2c7b51bea4964c5f9f14d52b8e023c2f5bf6c549c305":
            raise ValueError("Review the Membership artifact and event decoder before recapturing")
        nft_digest = hashlib.sha256((root / "src/abi/DDCNFT.json").read_bytes()).hexdigest()
        if nft_digest != "e2e6433f54e8688007d09dc1c59e3856aff0f2b26a68161b8cea44e995238db8":
            raise ValueError("Review the DDCNFT artifact before recapturing")
        (root / "package.json").write_text('{"type":"module"}')
        for parent in (Path("."), SIM):
            (root / parent / "node_modules").symlink_to((sdk / parent / "node_modules").resolve(strict=True))
        script = "faults.mjs" if faults else "capture.mjs"
        shutil.copyfile(ROOT / "bdd" / script, root / "capture.mjs")
        subprocess.run(["node", "capture.mjs", seed, out], cwd=root, check=True,
                       env={"PATH": os.environ["PATH"], "HOME": tmp})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sdk", type=Path)
    parser.add_argument("seeds", nargs="*")
    parser.add_argument("--web", action="store_true", help="Replay through a built workbench")
    args = parser.parse_args()
    for seed in args.seeds or [secrets.token_hex(8)]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", seed):
            parser.error("Invalid seed")
        directory = ROOT / "artifacts" / "journeys"
        directory.mkdir(parents=True, exist_ok=True)
        out = Path(tempfile.mkdtemp(dir=directory, prefix=seed + "-"))
        print(f"seed={seed} output={out}", flush=True)
        capture(args.sdk, seed, out)
        if args.web:
            subprocess.run(["bash", "bdd/run-web.sh", out / "replay.json"], cwd=ROOT, check=True)
        else:
            subprocess.run([sys.executable, "-m", "behave", "bdd", "-D", f"replay={out / 'replay.json'}",
                            "--format", "progress", "--no-capture", "--junit", "--junit-directory", out],
                           cwd=ROOT, check=True)
