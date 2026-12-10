"""One bounded tool-calling loop for the terminal, UI and benchmark."""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

from prompts import VARIANTS, system_prompt
from providers import ProviderError
from readiness import CHANGES, MORE_INFO, PlanningData

MAX_MODEL_CALLS = 5
MAX_TOOL_CALLS = 8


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


class Agent:
    def __init__(self, provider, variant, data=None):
        if variant not in VARIANTS:
            raise ValueError("Unknown prompt variant.")
        self.provider = provider
        self.data = data if data is not None else PlanningData()
        self.instructions = system_prompt(variant, self.data)
        self.messages = []

    def reply(self, message):
        message = message.strip()
        if not message:
            raise ValueError("Enter a message.")
        history = [*self.messages, {"role": "user", "content": message}]
        started = perf_counter()
        replies, trace = [], []
        text = None
        for _ in range(MAX_MODEL_CALLS):
            reply = self.provider.complete(self.instructions, history)
            replies.append(reply)
            if not reply.calls:
                if not reply.text:
                    raise ProviderError("The model returned an empty reply.")
                text = reply.text
                self.messages = [*history, reply.message]
                break
            if len(replies) == MAX_MODEL_CALLS or len(trace) + len(reply.calls) > MAX_TOOL_CALLS:
                break
            results = []
            for call in reply.calls:
                result = self.data.run(call.name, call.arguments)
                results.append((call, result))
                trace.append({"tool": call.name, "arguments": call.arguments, "result": result})
            history = [*history, reply.message, *self.provider.tool_messages(results)]
        stopped = text is None
        return Turn(
            text=text if not stopped else "The review reached its tool-call limit. Try a narrower request.",
            readiness=None if stopped else readiness_from_tools(trace),
            tools=trace,
            duration_ms=round((perf_counter() - started) * 1000),
            input_tokens=total_tokens(replies, "input_tokens"),
            output_tokens=total_tokens(replies, "output_tokens"),
            model_calls=len(replies),
            stopped=stopped,
        )
