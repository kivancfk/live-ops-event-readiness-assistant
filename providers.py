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
    "openai": "gpt-6-luna",
    "claude": "claude-haiku-5-5",
    "ollama": "qwen2.5:1.5b-instruct",
}
API_KEYS = {"openai": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}
OLLAMA_URL = "http://127.0.0.1:11434"
ENDPOINTS = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "claude": "https://api.anthropic.com/v1/messages",
    "ollama": f"{OLLAMA_URL}/v1/chat/completions",
}
OPENAI_NO_REASONING_MODELS = {"gpt-6-luna", "gpt-5.4-mini"}
MAX_OUTPUT_TOKENS = {"openai": 480, "claude": 4096, "ollama": 480}
PROVIDER_LABELS = {"openai": "OpenAI", "claude": "Claude", "ollama": "Ollama"}
SPEND_LIMIT_CODES = {
    "insufficient_quota", "credit_balance_exhausted", "organization_spend_limit_exceeded",
    "project_spend_limit_exceeded", "api_key_spend_limit_exceeded", "organization_usage_limit_exceeded",
    "enforced_spend_limit_reached",
}
TIMEOUT = 45


class ProviderError(Exception):
    pass


def ollama_models():
    """Read the model tags from the same local server used for chat."""
    try:
        with urlopen(f"{OLLAMA_URL}/api/tags", timeout=2) as response:
            models = json.load(response)["models"]
        if not isinstance(models, list):
            raise ValueError("Expected a list of model tags.")
    except (OSError, HTTPException, ValueError, TypeError, KeyError) as exc:
        raise ProviderError("Could not load Ollama models. Check that the local server is running.") from exc
    return tuple(sorted({model["name"] for model in models
                         if isinstance(model, dict) and isinstance(model.get("name"), str) and model["name"]}))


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


def error_codes(response):
    """Read structured codes only. Provider messages can contain sensitive input."""
    try:
        payload = json.loads(response.read(16384))
    except (ValueError, OSError, HTTPException):
        return ()
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        return ()
    details = error.get("details")
    detail_code = details.get("error_code") if isinstance(details, dict) else None
    return tuple(code for code in (error.get("code"), error.get("type"), detail_code) if isinstance(code, str))


class Provider:
    def __init__(self, name, model=None):
        if name not in ENDPOINTS:
            raise ValueError("Select OpenAI, Claude, or Ollama.")
        self.name = name
        self.label = PROVIDER_LABELS[name]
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

    def _http_error(self, response):
        status = response.code
        codes = error_codes(response)
        if status == 401:
            key_name = API_KEYS.get(self.name)
            return f"{self.label} rejected the API key. Check {key_name}." if key_name else "Ollama requires sign-in for this model."
        if status == 403:
            return f"{self.label} denied access. Check the account or workspace permissions for this model."
        if status == 404:
            if self.name == "ollama":
                return "Ollama could not find the model. Check the model ID or pull it with Ollama."
            return f"{self.label} could not find an available model with that ID. Check the ID and model access."
        if status == 402:
            return f"{self.label} reported a billing problem. Check payment settings or available credits."
        if SPEND_LIMIT_CODES.intersection(codes):
            return f"{self.label} reached a billing or usage limit. Check available credits and spend limits."
        if status == 429:
            return f"{self.label} is rate-limiting requests. Wait briefly before trying again."
        if status in (408, 504) or "timeout_error" in codes:
            return f"{self.label} timed out. Try the request again."
        if status in (502, 503, 529):
            return f"{self.label} is temporarily unavailable or overloaded. Try again shortly."
        if 500 <= status < 600:
            return f"{self.label} had a server error (HTTP {status}). Try again shortly."
        if status == 413 or "context_length_exceeded" in codes:
            return f"The conversation is too large for {self.label}. Start a new chat or shorten the request."
        if status in (400, 422):
            return f"{self.label} rejected the request (HTTP {status}). Check whether this model supports tool calls."
        return f"{self.label} returned HTTP {status}."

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
            with exc:
                message = self._http_error(exc)
            raise ProviderError(message) from exc
        except TimeoutError as exc:
            raise ProviderError(f"{self.label} timed out. Try the request again.") from exc
        except (URLError, OSError, HTTPException) as exc:
            if isinstance(exc, URLError) and isinstance(exc.reason, TimeoutError):
                raise ProviderError(f"{self.label} timed out. Try the request again.") from exc
            hint = "Check that the local Ollama server is running." if self.name == "ollama" else "Check your network connection."
            raise ProviderError(f"Could not reach {self.label}. {hint}") from exc
        except (ValueError, UnicodeError) as exc:
            raise ProviderError(f"{self.name} returned unreadable JSON.") from exc

    def complete(self, instructions, messages, *, tools=TOOLS):
        try:
            if self.name == "claude":
                return self._claude(instructions, messages, tools)
            return self._chat_completions(instructions, messages, tools)
        except (AttributeError, IndexError, KeyError, TypeError) as exc:
            raise ProviderError(f"{self.name} returned an unexpected message format.") from exc

    def _chat_completions(self, instructions, messages, tools):
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": instructions}, *messages],
            "tools": [{"type": "function", "function": item} for item in tools.values()],
        }
        if self.name == "ollama":
            payload.update(max_tokens=MAX_OUTPUT_TOKENS[self.name], temperature=0.0)
        else:
            payload["max_completion_tokens"] = MAX_OUTPUT_TOKENS[self.name]
            if self.model in OPENAI_NO_REASONING_MODELS:
                # These models require reasoning to be off for tools in Chat Completions.
                payload["reasoning_effort"] = "none"
        data = self._post(payload)
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ProviderError(f"{self.label} cut the reply short at its output token limit. Ask for a shorter reply.")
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

    def _claude(self, instructions, messages, tools):
        data = self._post({
            "model": self.model,
            "system": instructions,
            "max_tokens": MAX_OUTPUT_TOKENS[self.name],
            "messages": messages,
            "tools": [
                {"name": item["name"], "description": item["description"], "input_schema": item["parameters"]}
                for item in tools.values()
            ],
        })
        if data.get("stop_reason") == "max_tokens":
            limit = MAX_OUTPUT_TOKENS[self.name]
            raise ProviderError(f"Claude reached the {limit:,}-token output limit, which includes thinking. Try a narrower request.")
        if data.get("stop_reason") == "model_context_window_exceeded":
            raise ProviderError("Claude ran out of conversation context. Start a new chat with the current proposal.")
        if data.get("stop_reason") == "refusal":
            raise ProviderError("Claude declined this request.")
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
