"""Read-only checks against the studio's fictional planning data."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent
READY = "Ready for review"
CHANGES = "Changes needed"
MORE_INFO = "More information needed"

CONVERTER_DESIGNS = ("converter", "validated-converter")
DEFAULT_TIMEZONE_DESIGN = "validated-converter"

# Bind UTC to an input time range or an explicit source-zone declaration.
# An output preference ("show this in UTC") and UTC+03:00 are different inputs.
_CLOCK = r"(?<![\w:])(?:[01]?\d|2[0-3])(?::[0-5]\d(?::[0-5]\d)?(?:\s*[ap]m)?|\s*[ap]m)\b"
_UTC = r"\bUTC\b(?!\s*[+\-−]\s*\d)"
_RANGE = rf"{_CLOCK}(?:\s+{_UTC})?\s*(?:to|until|through|[-–—])\s*{_CLOCK}"
_SOURCE_UTC = re.compile(
    rf"{_RANGE}\s*(?:\(\s*|in\s+)?{_UTC}|"
    rf"{_UTC}\s*[:,]?\s*(?:from\s+)?{_RANGE}|"
    rf"\b(?:all times (?:are )?(?:in )?|source time\s*zone\s*(?:[:=]|is)\s*){_UTC}|"
    rf"(?:^|[.;]\s*)use\s+{_UTC}\s*(?:[.;]|$)",
    re.IGNORECASE,
)


def explicit_utc_source(message):
    return bool(_SOURCE_UTC.search(message))


def parse_time(value):
    if not isinstance(value, str) or "T" not in value:
        raise ValueError("Use an ISO 8601 date and time with an offset, such as 2026-12-18T18:00+03:00.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("Include a UTC offset in the event times.")
    return parsed


def describe_slot(slot):
    start, end = (parse_time(slot[field]) for field in ("start", "end"))
    start_text = start.strftime("%d %b %Y, %H:%M")
    end_text = end.strftime("%H:%M" if start.date() == end.date() else "%d %b %Y, %H:%M")
    return f"{start_text} to {end_text} Istanbul time"


def describe_schedule(result):
    requested = describe_slot(result["requested_slot"])
    if result["status"] == "clear":
        return f"The calendar is clear for {requested}."
    if result["status"] == "outside_window":
        finding = f"{requested} is outside the planning window."
    else:
        names = ", ".join(slot["name"] for slot in result["conflicts"])
        finding = f"{requested} overlaps with {names}."
    if result["next_available_slot"]:
        finding += f" Next available slot of the same duration: {describe_slot(result['next_available_slot'])}."
    return finding


def describe_rewards(result):
    gems = result["gems_per_player"]
    players = result["eligible_players"]
    payout = result["maximum_payout"]
    cap = result["per_player_cap"]
    budget = result["event_budget"]
    findings = [f"{gems:,} gems × {players:,} eligible players pays out up to {payout:,} gems."]
    if not result["violations"]:
        findings.append(f"This is within the {cap:,}-gem per-player cap and {budget:,}-gem event budget.")
    else:
        if "per_player_cap" in result["violations"]:
            findings.append(f"The per-player cap is {cap:,} gems.")
        if "event_budget" in result["violations"]:
            findings.append(f"The event budget is {budget:,} gems.")
        affordable = result["max_gems_at_current_audience"]
        if affordable:
            findings.append(f"At the current audience size, the allowed reward is up to {affordable:,} gems per player.")
        if gems <= cap and "event_budget" in result["violations"]:
            max_players = result["max_players_at_current_reward_within_budget"]
            findings.append(f"Keeping {gems:,} gems per player covers up to {max_players:,} players.")
    return " ".join(findings)


def verified_summary(trace):
    """Render business facts from the tool payloads used by the readiness verdict."""
    full = next((entry["result"] for entry in reversed(trace) if entry["tool"] == "review_proposal"), None)
    if full is not None and "error" not in full:
        return "\n\n".join((describe_schedule(full["schedule"]), describe_rewards(full["rewards"])))
    results = {
        entry["tool"]: entry["result"] for entry in trace
        if entry["tool"] in ("check_schedule", "check_rewards") and "error" not in entry["result"]
    }
    lines = []
    if "check_schedule" in results:
        lines.append(describe_schedule(results["check_schedule"]))
    if "check_rewards" in results:
        lines.append(describe_rewards(results["check_rewards"]))
    return "\n\n".join(lines)


class PlanningData:
    def __init__(self, directory=ROOT / "data", *, timezone_design=DEFAULT_TIMEZONE_DESIGN, nullable_audience=True):
        self.timezone_design = timezone_design
        self.tools = schedule_tools(timezone_design).copy()
        if not nullable_audience:
            # Keep the submitted tool schemas available for v1 prompt comparisons.
            for name in ("check_rewards", "review_proposal"):
                schema = self.tools[name]
                fields = {**schema["parameters"]["properties"], "eligible_players": {"type": "integer", "minimum": 1}}
                self.tools[name] = tool(name, schema["description"], fields)
        calendar = json.loads((directory / "event_calendar.json").read_text(encoding="utf-8"))
        self.timezone = ZoneInfo(calendar["timezone"])
        self.start = parse_time(calendar["planning_start"])
        self.end = parse_time(calendar["planning_end"])
        self.blocks = sorted(
            (parse_time(slot["start"]), parse_time(slot["end"]), slot["name"])
            for slot in calendar["blocked_slots"]
        )
        self.policy = json.loads((directory / "reward_policy.json").read_text(encoding="utf-8"))

    def _slot(self, start, end):
        return {
            "start": start.astimezone(self.timezone).isoformat(timespec="seconds"),
            "end": end.astimezone(self.timezone).isoformat(timespec="seconds"),
        }

    def convert_slot(self, start, end, timezone):
        if not isinstance(timezone, str) or not timezone:
            raise ValueError("Supply the source timezone, such as UTC or Europe/Istanbul.")
        try:
            zone = self.timezone if timezone == "studio" else ZoneInfo(timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Unknown source timezone. Use UTC or an IANA timezone name.") from exc
        instants = []
        for value in (start, end):
            if not isinstance(value, str) or "T" not in value:
                raise ValueError("Supply the producer's local date and time, e.g. 2026-12-18T14:00.")
            wall = datetime.fromisoformat(value)
            if wall.tzinfo is not None:
                raise ValueError("Copy the clock time without an offset and supply timezone separately.")
            # A daylight-saving transition can give a wall time zero or two valid instants.
            candidates = {wall.replace(tzinfo=zone, fold=fold).astimezone(dt_timezone.utc) for fold in (0, 1)}
            valid = [utc for utc in candidates if utc.astimezone(zone).replace(tzinfo=None) == wall]
            if len(valid) != 1:
                raise ValueError("This local time is ambiguous or nonexistent. Ask for the time in UTC.")
            instants.append(valid[0])
        if instants[1] <= instants[0]:
            raise ValueError("The end time must be after the start time.")
        return self._slot(*instants)

    def check_schedule(self, start, end):
        start, end = parse_time(start), parse_time(end)
        if end <= start:
            raise ValueError("The end time must be after the start time.")
        duration = end - start
        outside = start < self.start or end > self.end
        conflicts = [
            {"name": name, **self._slot(block_start, block_end)}
            for block_start, block_end, name in self.blocks
            if start < block_end and end > block_start
        ]
        result = {
            "status": "outside_window" if outside else "overlap" if conflicts else "clear",
            "requested_slot": self._slot(start, end),
            "conflicts": conflicts,
            "next_available_slot": None,
            "planning_window": self._slot(self.start, self.end),
        }
        if outside or conflicts:
            candidate = max(start, self.start)
            for block_start, block_end, _ in self.blocks:
                if candidate + duration <= block_start:
                    break
                if candidate < block_end:
                    candidate = block_end
            if candidate + duration <= self.end:
                result["next_available_slot"] = self._slot(candidate, candidate + duration)
        return result

    def check_rewards(self, gems_per_player, eligible_players):
        for name, value in (("gems_per_player", gems_per_player), ("eligible_players", eligible_players)):
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive whole number.")
        cap = self.policy["max_gems_per_player"]
        budget = self.policy["event_budget_gems"]
        payout = gems_per_player * eligible_players
        violations = []
        if gems_per_player > cap:
            violations.append("per_player_cap")
        if payout > budget:
            violations.append("event_budget")
        return {
            "status": "over_limit" if violations else "within_limits",
            "gems_per_player": gems_per_player,
            "eligible_players": eligible_players,
            "maximum_payout": payout,
            "per_player_cap": cap,
            "event_budget": budget,
            "violations": violations,
            "max_gems_at_current_audience": min(cap, budget // eligible_players),
            "max_players_at_current_reward_within_budget": budget // gems_per_player,
        }

    def review_proposal(self, event_name, start, end, gems_per_player, eligible_players):
        if not isinstance(event_name, str) or not event_name.strip():
            raise ValueError("Enter the name of the event.")
        schedule = self.check_schedule(start, end)
        rewards = self.check_rewards(gems_per_player, eligible_players)
        ready = schedule["status"] == "clear" and rewards["status"] == "within_limits"
        return {
            "readiness": READY if ready else CHANGES,
            "event_name": event_name.strip(),
            "schedule": schedule,
            "rewards": rewards,
        }

    def run(self, name, arguments):
        if name not in self.tools:
            return {"error": "Unknown tool."}
        if not isinstance(arguments, dict):
            return {"error": "Tool arguments must be a JSON object."}
        if arguments.keys() != self.tools[name]["parameters"]["properties"].keys():
            return {"error": "Supply exactly the arguments defined in the tool schema."}
        try:
            if self.timezone_design == "field" and name in ("check_schedule", "review_proposal"):
                arguments = arguments.copy()
                slot = self.convert_slot(arguments["start"], arguments["end"], arguments.pop("timezone"))
                arguments.update(slot)
            return getattr(self, name)(**arguments)
        except (ValueError, OverflowError) as exc:
            return {"error": str(exc)}


SCHEDULE_FIELDS = {
    "start": {"type": "string", "description": "ISO 8601 start with UTC offset, e.g. 2026-12-18T18:00+03:00."},
    "end": {"type": "string", "description": "ISO 8601 end with UTC offset, after start."},
}
REWARD_FIELDS = {
    "gems_per_player": {"type": "integer", "minimum": 1},
    "eligible_players": {
        "type": ["integer", "null"], "minimum": 1,
        "description": "Positive count supplied by the producer for this event. Send null if unknown. Never guess.",
    },
}


def tool(name, description, fields):
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        },
    }


TOOLS = {
    item["name"]: item
    for item in (
        tool(
            "check_schedule",
            "Check a time slot and find the next free slot. Use for a schedule-only question.",
            SCHEDULE_FIELDS,
        ),
        tool(
            "check_rewards",
            "Check both gem limits and calculate affordable amounts. Use for a reward-only question.",
            REWARD_FIELDS,
        ),
        tool(
            "review_proposal",
            "Check schedule and rewards for the producer's complete proposal and return its readiness.",
            {"event_name": {"type": "string"}, **SCHEDULE_FIELDS, **REWARD_FIELDS},
        ),
    )
}


def schedule_tools(design):
    if design == "v1":
        return TOOLS
    if design != "field" and design not in CONVERTER_DESIGNS:
        raise ValueError(f"Unknown timezone design: {design}")
    local_fields = {
        "start": {"type": "string", "description": "Original ISO local start, with date and clock time as stated. Omit the offset."},
        "end": {"type": "string", "description": "Original ISO local end, with date and clock time as stated. Omit the offset."},
        "timezone": {"type": "string", "description": "Producer's source zone, e.g. UTC or Europe/Istanbul. Use studio when omitted."},
    }
    tools = TOOLS.copy()
    for name in ("check_schedule", "review_proposal"):
        original = TOOLS[name]
        fields = original["parameters"]["properties"]
        if design == "field":
            description = " Copy the producer's clock times and timezone directly. Python converts them."
            fields = {**fields, **local_fields}
        else:
            description = " First call convert_slot, then pass its returned start and end unchanged."
        tools[name] = tool(name, original["description"] + description, fields)
    if design in CONVERTER_DESIGNS:
        tools["convert_slot"] = tool("convert_slot", "Convert the producer's original clock times into studio timestamps before a schedule check or full review.", local_fields)
    return tools
