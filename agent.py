"""One bounded tool-calling loop for the terminal, UI and benchmark."""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

from audience import ASKS_FOR_COUNT, grounded_model_count, player_counts
from prompts import DEFAULT_VERSION, system_prompt
from providers import ProviderError
from readiness import CHANGES, MORE_INFO, PlanningData, explicit_utc_source

MAX_MODEL_CALLS = 5
MAX_TOOL_CALLS = 8
AUDIENCE_TOOLS = {"check_rewards", "review_proposal"}
ASK_AUDIENCE = "How many players are eligible for this event?"


@dataclass(frozen=True)
class Turn:
    text: str
    readiness: str | None
    tools: list[dict]
    duration_ms: int
    input_tokens: int | None
    output_tokens: int | None
    model_calls: int
    stopped: bool
    audience_clarification: bool


def total_tokens(replies, field):
    counts = [getattr(reply, field) for reply in replies]
    return sum(counts) if all(count is not None for count in counts) else None


def readiness_from_tools(trace):
    for entry in reversed(trace):
        if entry["tool"] == "review_proposal":
            return entry["result"].get("readiness", MORE_INFO)
    for entry in trace:
        if entry["result"].get("status") in ("overlap", "over_limit", "outside_window"):
            return CHANGES
    return MORE_INFO


def review_event(call):
    if call.name == "review_proposal" and isinstance(call.arguments, dict):
        name = call.arguments.get("event_name")
        if isinstance(name, str):
            return name.strip().casefold() or None
    return None


class Agent:
    def __init__(self, provider, variant, data=None, *, prompt_version=DEFAULT_VERSION, assistant_name=None):
        self.provider = provider
        self.data = data if data is not None else PlanningData()
        self.instructions = system_prompt(variant, self.data, prompt_version)
        if assistant_name:
            self.instructions += f"\n\nYour nickname in this chat is {assistant_name}."
        self.messages = []
        self.audience = None
        self.audience_event = None
        self.awaiting_audience = False

    def reply(self, message):
        message = message.strip()
        if not message:
            raise ValueError("Enter a message.")
        user_history = [*self.messages, {"role": "user", "content": message}]
        history = user_history
        source_is_utc = self.data.timezone_design == "validated-converter" and explicit_utc_source(message)
        stated = player_counts(message, allow_bare=self.awaiting_audience)
        audience = self.audience
        event = self.audience_event
        if stated:
            audience = next(iter(stated)) if len(stated) == 1 else None
            if audience is not None and audience <= 0:
                audience = None
        started = perf_counter()
        replies, trace = [], []
        text = None
        audience_clarification = False
        for _ in range(MAX_MODEL_CALLS):
            reply = self.provider.complete(self.instructions, history, tools=self.data.tools)
            replies.append(reply)
            if not reply.calls:
                if not reply.text:
                    raise ProviderError("The model returned an empty reply.")
                text = reply.text
                self.messages = [*history, reply.message]
                break
            audience_calls = [call for call in reply.calls if call.name in AUDIENCE_TOOLS]
            if audience_calls and not stated:
                if event and any(review_event(call) not in (None, event) for call in audience_calls):
                    audience = event = None
                for call in audience_calls:
                    proposed = call.arguments.get("eligible_players") if isinstance(call.arguments, dict) else None
                    if grounded_model_count(message, proposed):
                        audience = proposed
                        break
            if audience_calls and audience is None:
                audience_clarification = True
                audience = event = None
                text = ASK_AUDIENCE
                # The blocked call has no tool result to send back to the provider.
                self.messages = [*user_history, {"role": "assistant", "content": text}]
                break
            if len(replies) == MAX_MODEL_CALLS or len(trace) + len(reply.calls) > MAX_TOOL_CALLS:
                break
            results = []
            for call in reply.calls:
                arguments = call.arguments
                entry = {"tool": call.name, "arguments": arguments}
                if (source_is_utc and call.name == "convert_slot" and isinstance(arguments, dict)
                        and "timezone" in arguments and arguments["timezone"] != "UTC"):
                    arguments = {**arguments, "timezone": "UTC"}
                    entry["effective_arguments"] = arguments
                if (call.name == "check_rewards" and self.audience is not None and audience == self.audience
                        and isinstance(arguments, dict) and "eligible_players" in arguments
                        and arguments["eligible_players"] is None):
                    arguments = {**arguments, "eligible_players": audience}
                    entry["effective_arguments"] = arguments
                if call.name in AUDIENCE_TOOLS and isinstance(arguments, dict) and (
                    arguments.get("eligible_players") != audience
                ):
                    result = {"error": f"Use the producer's eligible player count of {audience}."}
                else:
                    result = self.data.run(call.name, arguments)
                if call.name == "review_proposal" and "readiness" in result:
                    event = review_event(call)
                results.append((call, result))
                trace.append({**entry, "result": result})
            history = [*history, reply.message, *self.provider.tool_messages(results)]
        stopped = text is None
        if not stopped:
            self.audience = audience
            self.audience_event = event
            self.awaiting_audience = audience is None and (
                self.awaiting_audience or audience_clarification or bool(ASKS_FOR_COUNT.search(text))
            )
        return Turn(
            text=text if not stopped else "The review reached its tool-call limit. Try a narrower request.",
            readiness=None if stopped else MORE_INFO if audience_clarification else readiness_from_tools(trace),
            tools=trace,
            duration_ms=round((perf_counter() - started) * 1000),
            input_tokens=total_tokens(replies, "input_tokens"),
            output_tokens=total_tokens(replies, "output_tokens"),
            model_calls=len(replies),
            stopped=stopped,
            audience_clarification=audience_clarification,
        )
