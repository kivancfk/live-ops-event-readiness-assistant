"""Verify business boundaries and the provider tool round trip without API keys."""

import json
import os
import unittest
from io import BytesIO
from urllib.error import HTTPError, URLError
from unittest.mock import patch

from agent import ASK_AUDIENCE, MAX_MODEL_CALLS, Agent
from audience import player_counts
from providers import MAX_OUTPUT_TOKENS, Provider, ProviderError
from readiness import CHANGES, MORE_INFO, READY, PlanningData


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


class ProviderTests(unittest.TestCase):
    def test_openai_luna_disables_reasoning_for_chat_completions_tools(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture"}):
            luna = Provider("openai", "gpt-6-luna")
            mini = Provider("openai", "gpt-4o-mini")
        for provider, expected in ((luna, "none"), (mini, None)):
            with patch.object(provider, "_post", return_value=openai_reply(text="Done.")) as post:
                provider.complete("test", [])
            payload = post.call_args.args[0]
            self.assertEqual(payload.get("reasoning_effort"), expected)
            self.assertTrue(payload["tools"])
            self.assertEqual(payload["max_completion_tokens"], 480)

    def test_http_failures_have_actionable_messages(self):
        for name, status, metadata, expected in (
            ("openai", 401, {"code": "invalid_api_key"}, "Check OPENAI_API_KEY"),
            ("claude", 403, {}, "workspace permissions"),
            ("openai", 404, {"code": "model_not_found"}, "model access"),
            ("ollama", 404, {}, "pull it with Ollama"),
            ("claude", 402, {}, "billing problem"),
            ("openai", 429, {"type": "insufficient_quota"}, "billing or usage limit"),
            ("claude", 429, {"details": {"error_code": "enforced_spend_limit_reached"}}, "billing or usage limit"),
            ("claude", 429, {"type": "rate_limit_error"}, "rate-limiting"),
            ("openai", 503, {}, "temporarily unavailable or overloaded"),
            ("claude", 529, {}, "temporarily unavailable or overloaded"),
            ("claude", 500, {"type": "timeout_error"}, "timed out"),
            ("openai", 400, {"code": "context_length_exceeded"}, "conversation is too large"),
            ("ollama", 400, {}, "supports tool calls"),
        ):
            with self.subTest(provider=name, status=status, metadata=metadata):
                with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture", "ANTHROPIC_API_KEY": "fixture"}):
                    provider = Provider(name)
                body = {"error": {**metadata, "message": "private provider details"}}
                failure = HTTPError("https://example.test", status, "fixture", None,
                                    BytesIO(json.dumps(body).encode()))
                with patch("providers.urlopen", side_effect=failure), self.assertRaisesRegex(ProviderError, expected) as raised:
                    provider.complete("test", [])
                self.assertNotIn("private provider details", str(raised.exception))

    def test_unreadable_http_error_and_network_timeout(self):
        provider = Provider("ollama")
        for failure, expected in (
            (HTTPError("https://example.test", 503, "fixture", None, BytesIO(b"<html>")), "temporarily unavailable"),
            (URLError(TimeoutError()), "timed out"),
            (URLError(ConnectionRefusedError()), "local Ollama server"),
        ):
            with self.subTest(failure=failure), patch("providers.urlopen", side_effect=failure):
                with self.assertRaisesRegex(ProviderError, expected):
                    provider.complete("test", [])

    def test_claude_separates_output_limit_from_context_limit(self):
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "fixture"}):
            provider = Provider("claude")
        for reason, expected in (("max_tokens", "output limit.*thinking"),
                                 ("model_context_window_exceeded", "conversation context")):
            with self.subTest(reason=reason), patch.object(provider, "_post", return_value={"stop_reason": reason}) as post:
                with self.assertRaisesRegex(ProviderError, expected):
                    provider.complete("test", [])
                self.assertEqual(post.call_args.args[0]["max_tokens"], MAX_OUTPUT_TOKENS["claude"])
                self.assertGreater(MAX_OUTPUT_TOKENS["claude"], 480)


class AgentTests(unittest.TestCase):
    def test_instructor_followups_after_a_nullable_tool_call(self):
        proposal = dict(event_name="Test Event", start="2026-12-20T14:00+03:00",
                        end="2026-12-20T16:00+03:00", gems_per_player=10, eligible_players=None)
        for message, count in (
            ("All of our 50,000 active players are eligible.", 50000), ("It's 50000", 50000),
            ("50000?", 50000), ("50000", 50000), ("50.000 players", 50000),
            ("2.5 million players", 2500000), ("Our eligible pool now totals 50,000.", 50000),
        ):
            with self.subTest(message=message):
                agent = Agent(Provider("ollama"), "structured")
                self.assertEqual(agent.data.timezone_design, "validated-converter")
                for name in ("check_rewards", "review_proposal"):
                    schema = agent.data.tools[name]["parameters"]
                    self.assertIn("eligible_players", schema["required"])
                    self.assertEqual(schema["properties"]["eligible_players"]["type"], ["integer", "null"])
                responses = [
                    openai_reply(tool="review_proposal", arguments=proposal),
                    openai_reply(tool="review_proposal", arguments={**proposal, "eligible_players": count}),
                    openai_reply(text="Review complete."),
                ]
                with patch.object(agent.provider, "_post", side_effect=responses):
                    missing = agent.reply("Review Test Event on 20 December 2026, 14:00 to 16:00, at 10 gems per player.")
                    result = agent.reply(message)
                self.assertEqual(missing.text, ASK_AUDIENCE)
                self.assertEqual(missing.tools, [])
                checked = result.tools[0]["result"]
                self.assertEqual(checked["rewards"]["maximum_payout"], 10 * count)
                self.assertEqual(checked["readiness"], READY if count == 50000 else CHANGES)

    def test_reward_checks_need_a_grounded_positive_count(self):
        for message, proposed in (
            ("The eligible players get 50 gems each.", 50),
            ("Check the rewards for these players on December 20.", 20),
            ("Eligible players need to reach level 50.", 50),
            ("The eligible pool now totals 50,000.", 5000),
            ("Compare 40,000 players and 50,000 players.", 50000),
            ("Eligible players: 0", 1),
            ("Eligible players: -50", 50),
        ):
            with self.subTest(message=message):
                agent = Agent(Provider("ollama"), "few-shot")
                call = openai_reply(tool="check_rewards", arguments={"eligible_players": proposed, "gems_per_player": 10})
                with patch.object(agent.provider, "_post", return_value=call):
                    turn = agent.reply(message)
                self.assertEqual(turn.text, ASK_AUDIENCE)
                self.assertEqual(turn.tools, [])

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
            first = agent.reply("Review the revised Meteor Convoy plan for 50,000 eligible players")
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
            {"type": "thinking", "thinking": "", "signature": "fixture"},
            {"type": "text", "text": "I will check that."},
            {"type": "tool_use", "id": "reward_1", "name": "check_rewards", "input": {"gems_per_player": 7, "eligible_players": 100}},
            {"type": "tool_use", "id": "reward_2", "name": "check_rewards", "input": {"gems_per_player": -5, "eligible_players": 100}},
        ]
        initial = {"content": blocks, "stop_reason": "tool_use", "usage": {"input_tokens": 32, "output_tokens": 10}}
        final = {"content": [{"type": "text", "text": "The valid reward fits the limits."}], "stop_reason": "end_turn"}
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "fixture"}):
            provider = Provider("claude")
        with patch.object(provider, "_post", side_effect=[initial, final]) as post:
            Agent(provider, "baseline").reply("Compare these reward proposals for 100 eligible players")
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
            turn = agent.reply("Check this reward for 40,000 players.")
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

    def test_missing_audience_is_blocked_and_bare_answer_completes_review(self):
        proposal = {
            "event_name": "Supply Drop",
            "start": "2026-12-15T10:00+03:00",
            "end": "2026-12-15T11:00+03:00",
            "gems_per_player": 10,
            "eligible_players": 1,
        }
        responses = [
            openai_reply(tool="review_proposal", arguments=proposal),
            openai_reply(tool="review_proposal", arguments={**proposal, "eligible_players": 60000}),
            openai_reply(text="Ready for review."),
        ]
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture"}):
            provider = Provider("openai")
        with patch.object(provider, "_post", side_effect=responses) as post:
            agent = Agent(provider, "baseline")
            missing = agent.reply("Review Supply Drop on December 15, 10:00 to 11:00, at 10 gems per player.")
            next_turn = agent.reply("60,000")
        self.assertTrue(missing.audience_clarification)
        self.assertEqual(missing.text, ASK_AUDIENCE)
        self.assertEqual(missing.readiness, MORE_INFO)
        self.assertEqual(missing.tools, [])
        continued = post.call_args_list[1].args[0]["messages"]
        self.assertEqual(continued[-2], {"role": "assistant", "content": ASK_AUDIENCE})
        self.assertEqual(next_turn.readiness, READY)
        self.assertEqual(next_turn.tools[0]["result"]["rewards"]["maximum_payout"], 600000)

    def test_new_named_proposal_requires_its_own_audience(self):
        proposal = {
            "event_name": "Crystal Run",
            "start": "2026-12-17T14:00+03:00",
            "end": "2026-12-17T16:00+03:00",
            "gems_per_player": 20,
            "eligible_players": 40000,
        }
        responses = [
            openai_reply(tool="review_proposal", arguments=proposal),
            openai_reply(text="Ready for review."),
            openai_reply(tool="review_proposal", arguments={**proposal, "event_name": "Supply Drop"}),
        ]
        provider = Provider("ollama")
        with patch.object(provider, "_post", side_effect=responses):
            agent = Agent(provider, "structured")
            first = agent.reply("Review Crystal Run. Audience size: 40k.")
            different = agent.reply("Now review Supply Drop.")
        self.assertEqual(first.readiness, READY)
        self.assertEqual(different.text, ASK_AUDIENCE)
        self.assertEqual(different.tools, [])

    def test_reward_only_tool_cannot_guess_audience(self):
        provider = Provider("ollama")
        invented = openai_reply(tool="check_rewards", arguments={"gems_per_player": 20, "eligible_players": 1})
        with patch.object(provider, "_post", return_value=invented):
            turn = Agent(provider, "few-shot").reply("Can I offer 20 gems per player?")
        self.assertTrue(turn.audience_clarification)
        self.assertEqual(turn.tools, [])

    def test_reward_followup_reuses_the_verified_audience_when_the_model_sends_null(self):
        provider = Provider("ollama")
        responses = [
            openai_reply(tool="check_rewards", arguments={"gems_per_player": 30, "eligible_players": 50000}),
            openai_reply(text="The reward exceeds both limits."),
            openai_reply(tool="check_rewards", arguments={"gems_per_player": 20, "eligible_players": None}),
            openai_reply(text="The event budget covers 40,000 players."),
        ]
        with patch.object(provider, "_post", side_effect=responses):
            agent = Agent(provider, "structured")
            agent.reply("Check 30 gems per player for 50,000 eligible players.")
            followup = agent.reply("What if we keep 20 gems per player?")
        entry = followup.tools[0]
        self.assertIsNone(entry["arguments"]["eligible_players"])
        self.assertEqual(entry["effective_arguments"]["eligible_players"], 50000)
        self.assertEqual(entry["result"]["max_players_at_current_reward_within_budget"], 40000)
        self.assertEqual(followup.readiness, CHANGES)

    def test_bare_reply_works_after_a_model_clarification(self):
        provider = Provider("ollama")
        responses = [
            openai_reply(text="Please provide the number of eligible players."),
            openai_reply(tool="check_rewards", arguments={"gems_per_player": 10, "eligible_players": 1000}),
            openai_reply(text="The payout is 10,000 gems."),
        ]
        with patch.object(provider, "_post", side_effect=responses):
            agent = Agent(provider, "structured")
            agent.reply("Check a reward of 10 gems per player.")
            followup = agent.reply("1,000")
        self.assertEqual(followup.tools[0]["result"]["maximum_payout"], 10000)

    def test_reward_tool_must_use_the_count_stated_by_the_producer(self):
        provider = Provider("ollama")
        responses = [
            openai_reply(tool="check_rewards", arguments={"gems_per_player": 10, "eligible_players": 1}),
            openai_reply(tool="check_rewards", arguments={"gems_per_player": 10, "eligible_players": 60000}),
            openai_reply(text="The payout is 600,000 gems."),
        ]
        with patch.object(provider, "_post", side_effect=responses):
            turn = Agent(provider, "structured").reply("Check 10 gems per player for 60,000 eligible players.")
        self.assertIn("error", turn.tools[0]["result"])
        self.assertEqual(turn.tools[1]["result"]["maximum_payout"], 600000)

    def test_player_counts_require_audience_context_or_a_pending_question(self):
        self.assertEqual(player_counts("20 gems per player at 14:00 on December 15."), set())
        self.assertEqual(player_counts("There is 1 player."), {1})
        self.assertEqual(player_counts("Audience size: 50,000."), {50000})
        self.assertEqual(player_counts("Audience size:50,000."), {50000})
        self.assertEqual(player_counts("Compare 40,000 players and 50 thousand eligible players."), {40000, 50000})
        self.assertEqual(player_counts("60k", allow_bare=True), {60000})
        self.assertEqual(player_counts("60k"), set())


if __name__ == "__main__":
    unittest.main()
