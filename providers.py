"""Translate between the agent loop and the providers' tool-call protocols."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from readiness import TOOLS

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "claude": "claude-haiku-5-5",
    "ollama": "qwen2.5:1.5b-instruct",
}
API_KEYS = {"openai": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}
ENDPOINTS = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "claude": "https://api.anthropic.com/v1/messages",
    "ollama": "http://127.0.0.1:11434/v1/chat/completions",
}
MAX_OUTPUT_TOKENS = 480
TIMEOUT = 45


class ProviderError(Exception):
    pass


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: object


@dataclass(frozen=True)
class ModelReply:
    message: dict
    text: str
    calls: list[ToolCall]
    input_tokens: int | None
    output_tokens: int | None


def decode_arguments(raw):
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except ValueError:
        return None


class Provider:
    def __init__(self, name, model=None):
        if name not in ENDPOINTS:
            raise ValueError("Select OpenAI, Claude, or Ollama.")
        self.name = name
        self.model = (DEFAULT_MODELS[name] if model is None else model).strip()
        if not self.model:
            raise ValueError("Enter a model ID.")
        key_name = API_KEYS.get(name)
        key = os.environ.get(key_name, "").strip() if key_name else ""
        if key_name and not key:
            raise ProviderError(f"Set {key_name} in the environment before using {name}.")
        self.headers = {"Content-Type": "application/json"}
        if name == "claude":
            self.headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        elif name == "openai":
            self.headers["Authorization"] = f"Bearer {key}"

    def _post(self, payload):
        request = Request(
            ENDPOINTS[self.name],
            data=json.dumps(payload).encode("utf-8"),
            headers=self.headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=TIMEOUT) as response:
                return json.load(response)
        except HTTPError as exc:
            raise ProviderError(f"{self.name} returned HTTP {exc.code}. Check the API key, model ID and access.") from exc
        except (URLError, OSError, HTTPException) as exc:
            raise ProviderError(f"Could not reach {self.name}. Check the connection or local server.") from exc
        except (ValueError, UnicodeError) as exc:
            raise ProviderError(f"{self.name} returned unreadable JSON.") from exc

    def complete(self, instructions, messages):
        try:
            if self.name == "claude":
                return self._claude(instructions, messages)
            return self._chat_completions(instructions, messages)
        except (AttributeError, IndexError, KeyError, TypeError) as exc:
            raise ProviderError(f"{self.name} returned an unexpected message format.") from exc

    def _chat_completions(self, instructions, messages):
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": instructions}, *messages],
            "tools": [{"type": "function", "function": item} for item in TOOLS.values()],
        }
        if self.name == "ollama":
            payload.update(max_tokens=MAX_OUTPUT_TOKENS, temperature=0.0)
        else:
            payload["max_completion_tokens"] = MAX_OUTPUT_TOKENS
        data = self._post(payload)
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ProviderError(f"{self.name} reached the output token limit.")
        raw = choice["message"]
        text = raw.get("content") or ""
        message = {"role": "assistant", "content": raw.get("content")}
        calls = []
        if raw.get("tool_calls"):
            message["tool_calls"] = [
                {key: call[key] for key in ("id", "type", "function")}
                for call in raw["tool_calls"]
            ]
            for call in message["tool_calls"]:
                function = call["function"]
                calls.append(ToolCall(call["id"], function["name"], decode_arguments(function["arguments"])))
        usage = data.get("usage") or {}
        return ModelReply(message, text.strip(), calls, usage.get("prompt_tokens"), usage.get("completion_tokens"))

    def _claude(self, instructions, messages):
        data = self._post({
            "model": self.model,
            "system": instructions,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "messages": messages,
            "tools": [
                {"name": item["name"], "description": item["description"], "input_schema": item["parameters"]}
                for item in TOOLS.values()
            ],
        })
        if data.get("stop_reason") in ("max_tokens", "model_context_window_exceeded"):
            raise ProviderError("Claude reached a token limit.")
        blocks = data["content"]
        text = "\n".join(block["text"] for block in blocks if block["type"] == "text")
        calls = [
            ToolCall(block["id"], block["name"], block["input"])
            for block in blocks
            if block["type"] == "tool_use"
        ]
        usage = data.get("usage") or {}
        input_tokens = usage.get("input_tokens")
        if input_tokens is not None:
            input_tokens += usage.get("cache_creation_input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
        return ModelReply(
            {"role": "assistant", "content": blocks},
            text.strip(),
            calls,
            input_tokens,
            usage.get("output_tokens"),
        )

    def tool_messages(self, results):
        if self.name == "claude":
            return [{
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": call.id,
                        "content": json.dumps(result),
                        "is_error": "error" in result,
                    }
                    for call, result in results
                ],
            }]
        return [
            {"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)}
            for call, result in results
        ]
