"""Verify business boundaries and the provider tool round trip without API keys."""

import json
import os
import unittest
from unittest.mock import patch

from agent import MAX_MODEL_CALLS, Agent
from providers import Provider, ProviderError
from readiness import CHANGES, READY, PlanningData


def openai_reply(text=None, tool=None, arguments=None):
    message = {"content": text}
    if tool:
        message["tool_calls"] = [{
            "id": "call_review",
            "type": "function",
            "function": {"name": tool, "arguments": json.dumps(arguments)},
        }]
    return {
        "choices": [{"message": message, "finish_reason": "tool_calls" if tool else "stop"}],
        "usage": {"prompt_tokens": 20, "completion_tokens": 5},
    }


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.data = PlanningData()

    def test_adjacent_slot_is_clear_and_conflicting_slot_keeps_duration(self):
        clear = self.data.check_schedule("2026-12-18T19:00+03:00", "2026-12-18T21:00+03:00")
        conflict = self.data.check_schedule("2026-12-18T15:00Z", "2026-12-18T17:00Z")
        self.assertEqual(clear["status"], "clear")
        self.assertEqual(conflict["status"], "overlap")
        self.assertEqual(conflict["conflicts"][0]["name"], "Season Finale")
        self.assertEqual(conflict["next_available_slot"], clear["requested_slot"])

    def test_outside_fixture_and_invalid_dates(self):
        result = self.data.check_schedule("2026-12-22T10:00+03:00", "2026-12-22T11:00+03:00")
        self.assertEqual(result["status"], "outside_window")
        self.assertIsNone(result["next_available_slot"])
        for start, end in (
            ("2026-12-18T10:00", "2026-12-18T11:00"),
            ("2026-12-18T11:00Z", "2026-12-18T10:00Z"),
        ):
            with self.assertRaises(ValueError):
                self.data.check_schedule(start, end)

    def test_budget_includes_both_boundaries(self):
        self.assertEqual(self.data.check_rewards(20, 40000)["status"], "within_limits")
        failed = self.data.check_rewards(30, 50000)
        self.assertEqual(failed["violations"], ["per_player_cap", "event_budget"])
        self.assertEqual(failed["maximum_payout"], 1500000)
        self.assertEqual(failed["max_gems_at_current_audience"], 16)
        self.assertEqual(self.data.check_rewards(20, 50000)["max_players_at_current_reward_within_budget"], 40000)

    def test_dispatch_rejects_unknown_tools_and_invalid_inputs(self):
        self.assertIn("error", self.data.run("publish_event", {}))
        self.assertIn("error", self.data.run("check_rewards", {"gems_per_player": True, "eligible_players": 20}))
        self.assertIn("error", self.data.run("check_rewards", {"gems_per_player": 10}))


class AgentTests(unittest.TestCase):
    def test_openai_full_review_and_follow_up(self):
        arguments = {
            "event_name": "Meteor Convoy",
            "start": "2026-12-18T19:00+03:00",
            "end": "2026-12-18T21:00+03:00",
            "gems_per_player": 16,
            "eligible_players": 50000,
        }
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture"}):
            provider = Provider("openai")
        responses = [
            openai_reply(tool="review_proposal", arguments=arguments),
            openai_reply(text="Ready for review."),
            openai_reply(tool="check_rewards", arguments={"gems_per_player": 20, "eligible_players": 50000}),
            openai_reply(text="The budget covers 40,000 players."),
        ]
        with patch.object(provider, "_post", side_effect=responses) as post:
            agent = Agent(provider, "structured")
            first = agent.reply("Review the revised Meteor Convoy plan")
            followup = agent.reply("Keep 20 gems. What can we afford?")

        first_body, second_body, followup_body, _ = [call.args[0] for call in post.call_args_list]
        self.assertIn("max_completion_tokens", first_body)
        returned_tool = second_body["messages"][-1]
        self.assertEqual(returned_tool["tool_call_id"], "call_review")
        self.assertEqual(json.loads(returned_tool["content"])["readiness"], READY)
        self.assertEqual(followup_body["messages"][-2]["content"], "Ready for review.")
        self.assertEqual(first.readiness, READY)
        self.assertEqual(first.input_tokens, 40)
        self.assertEqual(followup.readiness, CHANGES)

    def test_claude_groups_results_and_preserves_assistant_blocks(self):
        blocks = [
            {"type": "text", "text": "I will check that."},
            {"type": "tool_use", "id": "reward_1", "name": "check_rewards", "input": {"gems_per_player": 7, "eligible_players": 100}},
            {"type": "tool_use", "id": "reward_2", "name": "check_rewards", "input": {"gems_per_player": -5, "eligible_players": 1}},
        ]
        initial = {"content": blocks, "stop_reason": "tool_use", "usage": {"input_tokens": 32, "output_tokens": 10}}
        final = {"content": [{"type": "text", "text": "The valid reward fits the limits."}], "stop_reason": "end_turn"}
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "fixture"}):
            provider = Provider("claude")
        with patch.object(provider, "_post", side_effect=[initial, final]) as post:
            Agent(provider, "baseline").reply("Compare these reward proposals")
        body = post.call_args.args[0]
        self.assertIn("input_schema", body["tools"][0])
        self.assertEqual(body["messages"][-2]["content"], blocks)
        results = body["messages"][-1]
        self.assertEqual(results["role"], "user")
        self.assertEqual([item["tool_use_id"] for item in results["content"]], ["reward_1", "reward_2"])
        self.assertEqual([item["is_error"] for item in results["content"]], [False, True])

    def test_limit_stops_repeating_calls_and_leaves_history_clean(self):
        provider = Provider("ollama")
        call = openai_reply(tool="check_rewards", arguments={"gems_per_player": 20, "eligible_players": 40000})
        with patch.object(provider, "_post", return_value=call) as post:
            agent = Agent(provider, "few-shot")
            turn = agent.reply("Check this reward.")
        self.assertTrue(turn.stopped)
        self.assertIsNone(turn.readiness)
        self.assertEqual(post.call_count, MAX_MODEL_CALLS)
        self.assertEqual(agent.messages, [])

    def test_missing_cloud_credentials_or_failed_turn(self):
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            with self.assertRaisesRegex(ProviderError, "ANTHROPIC_API_KEY"):
                Provider("claude")
        provider = Provider("ollama")
        agent = Agent(provider, "baseline")
        with patch.object(provider, "_post", side_effect=ProviderError("Test outage")):
            with self.assertRaises(ProviderError):
                agent.reply("Check the schedule.")
        self.assertEqual(agent.messages, [])


if __name__ == "__main__":
    unittest.main()
