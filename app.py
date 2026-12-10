"""Terminal entry point for the Live-Ops Event Readiness Assistant."""

import argparse

from agent import Agent
from prompts import VARIANTS
from providers import DEFAULT_MODELS, Provider, ProviderError
from readiness import verified_summary


def add_model_options(parser):
    parser.add_argument("--provider", choices=DEFAULT_MODELS, default="ollama")
    parser.add_argument("--model", help="Override the selected provider's default model ID.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_model_options(parser)
    parser.add_argument("--variant", choices=VARIANTS, default="few-shot")
    args = parser.parse_args()
    try:
        agent = Agent(Provider(args.provider, args.model), args.variant)
    except (ProviderError, ValueError) as exc:
        parser.error(str(exc))
    print("Live-Ops Event Readiness Assistant. Type /quit to exit.")
    while True:
        try:
            message = input("\nProducer> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if message.lower() == "/quit":
            return
        if not message:
            continue
        try:
            turn = agent.reply(message)
        except ProviderError as exc:
            print(f"Request failed. {exc}")
            continue
        if turn.readiness:
            print(f"[{turn.readiness}]")
        summary = "" if turn.stopped or turn.audience_clarification else verified_summary(turn.tools)
        print(summary or turn.text)


if __name__ == "__main__":
    main()
