"""Exercise both scheduling contracts with scripted OpenAI calls and real calendar data."""

import os
import unittest
from dataclasses import asdict
from unittest.mock import patch

from agent import Agent
from benchmark import score
from compare_timezones import study_cases, used_converter
from providers import Provider
from readiness import CONVERTER_DESIGNS, PlanningData, explicit_utc_source
from test_readiness import openai_reply


class TimezoneDesignTests(unittest.TestCase):
    def test_calendar_outcomes_through_each_contract(self):
        for design in ("field", *CONVERTER_DESIGNS):
            data = PlanningData(timezone_design=design)
            for case in study_cases(design):
                with self.subTest(design=design, case=case["id"]):
                    midnight = case["id"] == "utc-crosses-midnight"
                    local = {
                        "start": "2026-12-20T20:30" if midnight else "2026-12-18T14:00",
                        "end": "2026-12-20T21:30" if midnight else "2026-12-18T16:00",
                        "timezone": "Europe/Istanbul" if case["id"] == "season-finale-istanbul" else "UTC",
                    }
                    tool = "check_schedule" if midnight else "review_proposal"
                    args = {} if midnight else dict(event_name="Test Event", eligible_players=50000, gems_per_player=10)
                    responses = []
                    if design in CONVERTER_DESIGNS:
                        requested = dict(local)
                        if design == "validated-converter":
                            requested["timezone"] = "Europe/Istanbul"
                        responses.append(openai_reply(tool="convert_slot", arguments=requested))
                        args.update(data.convert_slot(**local))
                    else:
                        args.update(local)
                    responses.extend([openai_reply(tool=tool, arguments=args), openai_reply(text="Review complete.")])
                    with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture"}):
                        provider = Provider("openai")
                    with patch.object(provider, "_post", side_effect=responses) as post:
                        item = case["turns"][0]
                        turn = Agent(provider, "few-shot", data).reply(item["message"])
                    self.assertTrue(score(turn, item["expected"]))
                    self.assertEqual(used_converter(asdict(turn), tool), design in CONVERTER_DESIGNS)
                    if design == "validated-converter":
                        entry = turn.tools[0]
                        self.assertEqual(entry["arguments"]["timezone"], "Europe/Istanbul")
                        if local["timezone"] == "UTC":
                            self.assertEqual(entry["effective_arguments"], local)
                        else:
                            self.assertNotIn("effective_arguments", entry)
                    exposed = {t["function"]["name"]: t["function"] for t in post.call_args.args[0]["tools"]}
                    self.assertEqual("convert_slot" in exposed, design in CONVERTER_DESIGNS)
                    self.assertEqual("timezone" in exposed[tool]["parameters"]["required"], design == "field")

    def test_conversion_inputs(self):
        field = PlanningData(timezone_design="field")
        args = dict(start="2026-12-18T14:00", end="2026-12-18T16:00", timezone="studio")
        self.assertEqual(field.run("check_schedule", args)["status"], "clear")
        for invalid in (dict(timezone="Bad/Zone"), dict(start="2026-12-18T14:00+03:00"),
                        dict(timezone="America/New_York", start="2026-11-01T01:30"),
                        dict(timezone="America/New_York", start="2026-03-08T02:30")):
            self.assertIn("error", field.run("check_schedule", {**args, **invalid}))

    def test_explicit_utc_is_an_input_zone(self):
        for message in ("14:00–16:00 utc", "UTC: 2pm to 4pm", "14:00 UTC to 16:00 UTC",
                        "All times are in UTC.", "Use UTC."):
            self.assertTrue(explicit_utc_source(message), message)
        for message in ("14:00 to 16:00 UTC+03:00", "14:00 to 16:00 UTC - 5",
                        "14:00 to 16:00 Istanbul time; display the result in UTC.",
                        "14:00 to 16:00, not UTC.", "Use UTC for the output.", "14:00 to 16:00"):
            self.assertFalse(explicit_utc_source(message), message)
