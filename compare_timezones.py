"""Compare the timezone tool contracts against the saved OpenAI instructor baseline."""

import argparse
import json
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from types import SimpleNamespace
from typing import NamedTuple

from benchmark import run, score
from prompts import VARIANTS
from providers import Provider, ProviderError
from readiness import CONVERTER_DESIGNS, ROOT

CASE_IDS = ("season-finale-utc", "utc-crosses-midnight", "season-finale-istanbul")
MODEL = "gpt-4o-mini"
DESIGNS = ("v1", "field", *CONVERTER_DESIGNS)


class TurnScore(NamedTuple):
    business: bool
    workflow: bool
    tools: int
    model_calls: int


def study_cases(design):
    suite = json.loads((ROOT / "evaluation/instructor.json").read_text(encoding="utf-8"))
    cases = [case for case in suite if case["id"] in CASE_IDS]
    if design in CONVERTER_DESIGNS:
        for case in cases:
            case["turns"][0]["expected"]["allowed_tools"].append("convert_slot")
    return cases


def used_converter(row, business_tool):
    converted = set()
    for call in row["tools"]:
        if call["tool"] == "convert_slot" and "error" not in call["result"]:
            converted.add((call["result"]["start"], call["result"]["end"]))
        if call["tool"] == business_tool:
            args = call["arguments"]
            if (args.get("start"), args.get("end")) in converted:
                return True
    return False


def read_results(path, design):
    cases = {case["id"]: case["turns"][0] for case in study_cases(design)}
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["case"] not in cases:
            continue
        key = (row["variant"], row["case"])
        item = cases[row["case"]]
        expected = item["expected"]
        if (row["provider"], row["model"], row["suite"], row["prompt_version"],
            row.get("timezone_design", "v1"), row["turn"]) != ("openai", MODEL, "instructor", "v1", design, 1):
            raise ValueError(f"Unmatched experiment settings in {path}: {key}")
        if key in rows or row["message"] != item["message"] or row["expected"] != expected:
            raise ValueError(f"Duplicate or changed case in {path}: {key}")
        if "error" in row:
            raise ValueError(f"Provider error in {path} for {key}: {row['error']}")
        passed = score(SimpleNamespace(**row), expected)
        if passed != row["checks_passed"]:
            raise ValueError(f"Score mismatch in {path}: {key}")
        workflow = passed and (design not in CONVERTER_DESIGNS or used_converter(row, expected["required_checks"][0]["tool"]))
        rows[key] = TurnScore(passed, workflow, len(row["tools"]), row["model_calls"])
    if set(rows) != {(v, c) for v in VARIANTS for c in CASE_IDS}:
        raise ValueError(f"Incomplete or unexpected case/variant combinations in {path}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for design in DESIGNS:
        path = (ROOT / "docs/openai-instructor-v1.jsonl" if design == "v1" else
                args.output_dir / f"openai-timezone-{design}.jsonl")
        if not path.exists():
            if design == "v1":
                parser.error(f"Missing instructor baseline: {path}")
            try:
                provider = Provider("openai", MODEL)
            except ProviderError as exc:
                parser.error(str(exc))
            with NamedTemporaryFile(mode="w", dir=path.parent, prefix=path.stem + "-", suffix=".partial",
                                    encoding="utf-8", delete=False) as output:
                run(provider, study_cases(design), VARIANTS, output, suite="instructor", timezone_design=design,
                    prompt_version="v1")
            attempt = Path(output.name)
            rows = read_results(attempt, design)
            path.hardlink_to(attempt)
            attempt.unlink()
        else:
            rows = read_results(path, design)
        print(f"\n{design} results (business checks)")
        for case_id in CASE_IDS:
            print(case_id, " ".join(f"{v}={'pass' if rows[v, case_id].business else 'fail'}" for v in VARIANTS))
        utc_passes = sum(rows[v, c].business for v in VARIANTS for c in CASE_IDS[:2])
        control = sum(rows[v, CASE_IDS[2]].business for v in VARIANTS)
        print(f"UTC {utc_passes}/6 | Istanbul {control}/3 | "
              f"prescribed workflow {sum(r.workflow for r in rows.values())}/9 | "
              f"tools/turn {mean(r.tools for r in rows.values()):.2f} | "
              f"model calls/turn {mean(r.model_calls for r in rows.values()):.2f}", flush=True)


if __name__ == "__main__":
    main()
