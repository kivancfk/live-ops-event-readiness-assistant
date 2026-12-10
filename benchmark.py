"""Run prompt variants against fixed conversations and save the evidence."""

import argparse
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from agent import Agent
from app import add_model_options
from prompts import VARIANTS
from providers import Provider, ProviderError
from readiness import ROOT, PlanningData


def contains(actual, expected):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and contains(actual[key], value) for key, value in expected.items()
        )
    return actual == expected


def score(turn, expected):
    return (
        not turn.stopped
        and turn.readiness == expected["readiness"]
        and all("error" not in entry["result"] for entry in turn.tools)
        and all(entry["tool"] in expected["allowed_tools"] for entry in turn.tools)
        and all(
            any(contains(entry, required) for entry in turn.tools)
            for required in expected.get("required_checks", [])
        )
    )


def run(provider, cases, variants, output):
    data = PlanningData()
    counts = {variant: [0, 0] for variant in variants}
    started = datetime.now(timezone.utc).isoformat()
    for index, case in enumerate(cases):
        offset = index % len(variants)
        for variant in variants[offset:] + variants[:offset]:
            agent = Agent(provider, variant, data)
            for number, item in enumerate(case["turns"], 1):
                record = {
                    "run_started_at": started,
                    "provider": provider.name,
                    "model": provider.model,
                    "variant": variant,
                    "case": case["id"],
                    "turn": number,
                    **item,
                }
                try:
                    turn = agent.reply(item["message"])
                except ProviderError as exc:
                    record.update(error=str(exc), checks_passed=False)
                else:
                    record.update(asdict(turn), checks_passed=score(turn, item["expected"]))
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
                output.flush()
                counts[variant][0] += int(record["checks_passed"])
                counts[variant][1] += 1
                print(f"{case['id']} #{number} | {variant} | {'pass' if record['checks_passed'] else 'fail'}", flush=True)
                if "error" in record or record.get("stopped"):
                    break
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_model_options(parser)
    parser.add_argument("--variant", choices=VARIANTS, action="append")
    parser.add_argument("--case", help="Run just one case by ID.")
    parser.add_argument("--output", type=Path, required=True, help="Write the JSONL trace to a new file.")
    args = parser.parse_args()
    cases = json.loads((ROOT / "evaluation" / "cases.json").read_text(encoding="utf-8"))
    if args.case:
        cases = [case for case in cases if case["id"] == args.case]
        if not cases:
            parser.error(f"Unknown case: {args.case}")
    variants = tuple(dict.fromkeys(args.variant or VARIANTS))
    try:
        provider = Provider(args.provider, args.model)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            results = run(provider, cases, variants, output)
    except (OSError, ProviderError, ValueError) as exc:
        parser.error(str(exc))
    for variant, (passed, attempted) in results.items():
        print(f"{variant}  {passed}/{attempted} attempted turns passed tool checks")


if __name__ == "__main__":
    main()
