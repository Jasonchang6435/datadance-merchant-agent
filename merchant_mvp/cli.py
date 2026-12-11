import argparse
import json
from .core import onboarding
from .fixtures import SCENARIOS, FixturePorts, fixture_query, service


def main():
    parser = argparse.ArgumentParser(description="DDC Merchant Agent offline MVP")
    p = parser.add_subparsers(dest="command", required=True)
    d = p.add_parser("diagnose")
    d.add_argument("scenario", choices=SCENARIOS)
    o = p.add_parser("onboard")
    o.add_argument("version")
    p.add_parser("demo")
    args = parser.parse_args()
    if args.command == "onboard":
        output = onboarding(args.version, FixturePorts("behind"))
    else:
        names = ("behind", "unknown", "mismatch") if args.command == "demo" else (args.scenario,)
        output = {name: service(name).diagnose(fixture_query(name)).to_dict() for name in names}
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

