# Live-Ops Event Readiness Assistant

Built for **Homework 01 in the Prompt Engineering course**. The project compares baseline, structured, and few-shot prompts across the same tool-calling scenarios.

An English-language chatbot for a fictional mobile game studio. A producer proposes an event, and the assistant checks its calendar slot and gem rewards. It shows conflicts, the next slot of the same duration, and the largest reward that fits both the per-player cap and the event budget. Its tools read only the sample calendar and reward policy.

## Run the chat UI

From this directory, use Python 3.11 or later.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run ui.py --server.address 127.0.0.1
```

Choose a provider, model, and prompt variant in the sidebar. **New chat** resets conversation history. A successful tool call gives you a checked summary, and the **Tool trace** and **Model reply** panels show the inputs, results, and model wording. Changing providers, models, or prompts starts a fresh chat.

| Provider | Configuration | Default model |
| --- | --- | --- |
| Ollama | Start the local Ollama server and run `ollama pull qwen2.5:1.5b-instruct` if needed. | `qwen2.5:1.5b-instruct` |
| OpenAI | Export `OPENAI_API_KEY` before launching the app. | `gpt-4o-mini` |
| Claude | Appears in the sidebar when Streamlit starts with `ANTHROPIC_API_KEY` set. | `claude-haiku-5-5` |

Use the provider's model ID for any tool-capable model your account can access. To load credentials from a local file, copy `.env.example` to `.env`, fill in your selected provider's key, and run `source .env` before starting Streamlit or the terminal app. The repository ignores `.env`.

## Try a review

> Review Meteor Convoy for 18 December 2026, 18:00 to 20:00 Istanbul time, with 30 gems per player and 50,000 eligible players.

The sample calendar covers 14–20 December 2026 in Istanbul time. A correct review finds the Season Finale overlap, the next slot from 19:00 to 21:00, and a maximum reward of 16 gems per player at the proposed audience size. For a two-turn local demo, choose **baseline** and follow up with *“Keep 20 gems per player. How many players can we afford under the current budget? Just check the rewards.”* The verified calculation covers up to 40,000 players.

The same flow is available in the terminal.

```sh
python app.py --provider ollama --variant baseline
python app.py --provider openai --variant few-shot
python app.py --provider claude --variant few-shot
```

## Agent and evaluation

The model selects a tool. Python validates the inputs and runs `check_schedule`, `check_rewards`, or `review_proposal`. A complete review checks both rules against one proposal before returning a readiness verdict. Provider adapters translate the same tool definitions and results into each API's message format. The bounded loop keeps the prior conversation so it can interpret follow-ups.

The provider formats follow the [OpenAI Chat Completions reference](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), [Claude tool-call documentation](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls), and [Ollama compatibility documentation](https://docs.ollama.com/api/openai-compatibility).

```sh
python -m unittest -v
python benchmark.py --provider ollama --output results/ollama-run.jsonl
python benchmark.py --provider openai --case conflict-and-limits --output results/openai-smoke.jsonl
python benchmark.py --provider claude --case conflict-and-limits --output results/claude-smoke.jsonl
```

The benchmark records the raw model response, tool evidence, readiness, token counts, latency, and machine-checkable assertions. Use a fresh output filename for each run. See the [report](docs/report.md), [example conversations](docs/example-conversations.md), and [first Ollama run](docs/ollama-run.jsonl).
