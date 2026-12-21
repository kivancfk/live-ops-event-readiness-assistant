"""Run prompt variants against fixed conversations and save the evidence."""

import argparse
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from agent import Agent
from app import add_model_options
from prompts import DEFAULT_VERSION, VARIANTS, VERSIONS
from providers import Provider, ProviderError
from readiness import CONVERTER_DESIGNS, DEFAULT_TIMEZONE_DESIGN, ROOT, PlanningData


SUITES = {"original": "cases.json", "instructor": "instructor.json"}


def contains(actual, expected):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and contains(actual[key], value) for key, value in expected.items()
        )
    return actual == expected


def score(turn, expected):
    executed_tools = [
        {**entry, "arguments": entry.get("effective_arguments", entry["arguments"])} for entry in turn.tools
    ]
    return (
        not turn.stopped
        and turn.readiness == expected["readiness"]
        and all("error" not in entry["result"] for entry in turn.tools)
        and all(entry["tool"] in expected["allowed_tools"] for entry in turn.tools)
        and all(
            any(contains(entry, required) for entry in executed_tools)
            for required in expected.get("required_checks", [])
        )
    )


def run(provider, cases, variants, output, *, suite="original", prompt_version=DEFAULT_VERSION,
        timezone_design=DEFAULT_TIMEZONE_DESIGN):
    data = PlanningData(timezone_design=timezone_design, nullable_audience=prompt_version != "v1")
    counts = {variant: [0, 0] for variant in variants}
    started = datetime.now(timezone.utc).isoformat()
    for index, case in enumerate(cases):
        offset = index % len(variants)
        for variant in variants[offset:] + variants[:offset]:
            agent = Agent(provider, variant, data, prompt_version=prompt_version)
            for number, item in enumerate(case["turns"], 1):
                record = {
                    "run_started_at": started,
                    "provider": provider.name,
                    "model": provider.model,
                    "suite": suite,
                    "prompt_version": prompt_version,
                    "timezone_design": timezone_design,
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
    parser.add_argument("--prompt-version", choices=VERSIONS, default=DEFAULT_VERSION)
    parser.add_argument("--suite", choices=SUITES, default="original")
    parser.add_argument("--case", help="Run just one case by ID.")
    parser.add_argument("--output", type=Path, required=True, help="Write the JSONL trace to a new file.")
    args = parser.parse_args()
    cases = json.loads((ROOT / "evaluation" / SUITES[args.suite]).read_text(encoding="utf-8"))
    if args.case:
        cases = [case for case in cases if case["id"] == args.case]
        if not cases:
            parser.error(f"Unknown case: {args.case}")
    variants = tuple(dict.fromkeys(args.variant or VARIANTS))
    timezone_design = "v1" if args.prompt_version == "v1" else DEFAULT_TIMEZONE_DESIGN
    if timezone_design in CONVERTER_DESIGNS:
        for case in cases:
            for item in case["turns"]:
                allowed = item["expected"]["allowed_tools"]
                if "review_proposal" in allowed or "check_schedule" in allowed:
                    allowed.append("convert_slot")
    try:
        provider = Provider(args.provider, args.model)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            results = run(provider, cases, variants, output, suite=args.suite, prompt_version=args.prompt_version,
                          timezone_design=timezone_design)
    except (OSError, ProviderError, ValueError) as exc:
        parser.error(str(exc))
    for variant, (passed, attempted) in results.items():
        print(f"{variant}  {passed}/{attempted} attempted turns passed tool checks")


if __name__ == "__main__":
    main()
