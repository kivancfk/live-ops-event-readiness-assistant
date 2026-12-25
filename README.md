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

Choose a provider, model, and prompt variant in Scout's sidebar. Ollama's model dropdown shows the tags reported by your local server. OpenAI offers GPT-6 Luna, GPT-5.4 mini, and legacy GPT-4o mini. Cloud model dropdowns also accept a custom model ID. **New chat** resets conversation history. A successful tool call gives you a checked summary, and the **Tool trace** and **Model reply** panels show the inputs, results, and model wording. Changing providers, models, or prompts starts a fresh chat.

| Provider | Configuration | Default model |
| --- | --- | --- |
| Ollama | Start the local Ollama server and run `ollama pull qwen2.5:1.5b-instruct` if needed. | `qwen2.5:1.5b-instruct` |
| OpenAI | Export `OPENAI_API_KEY` before launching the app. | `gpt-6-luna` |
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

The Streamlit app, terminal and benchmark default to the updated [v2 prompts](prompts/v2). Each variant builds on the preceding one. The baseline includes the studio context, structured adds review instructions, and few-shot adds worked examples. The submitted [v1 prompts](prompts/v1) are available with `--prompt-version v1` in the benchmark.

The reward and review schemas in v2 allow `null` for an unknown player count. Python asks for the count before computing a payout and accepts contextual replies such as “It's 50000,” “50.000 players,” and “2.5 million players.” It checks a model-proposed count against the producer's wording when it cannot parse the count directly.

The default benchmark uses the original seven conversations. The [instructor suite](evaluation/instructor.json) adds nine independent conversations (15 turns per variant). It pairs UTC and Istanbul requests for the same clock time, checks a UTC slot that crosses midnight in Istanbul, and tries six answers to the same player-count question. Each answer starts from a fresh conversation. Expected results describe the intended behavior, so a repeated clarification on the second turn fails the tool check. The `expected.answer` field is a rubric for reviewing the written reply.

```sh
python benchmark.py --provider ollama --suite instructor --prompt-version v1 --output results/instructor-v1.jsonl
```

Each new trace records the suite and prompt version alongside the provider, model, and variant.

OpenAI runs use GPT-6 Luna by default with Chat Completions function calling. The [model comparison](docs/report.md#openai-model-replacement) reports the v2 results for all three prompt variants on GPT-6 Luna and GPT-4o mini.

### Compare timezone designs

With the OpenAI key exported, run `.venv/bin/python compare_timezones.py` from the project directory. It reads the saved v1 OpenAI trace and runs the same two UTC cases and Istanbul control on all three v1 prompt variants with `gpt-4o-mini`. The **field** design puts the producer's clock times and source timezone on the scheduling tools. The **converter** design asks the model to call `convert_slot` first and pass its timestamps to the scheduling tool. Both use the same Python conversion and calendar checks.

The comparison reports UTC and Istanbul passes separately, plus average tool and model calls per turn. Both designs must satisfy the original business checks. The converter may also call its helper and gets credit for the design only when the scheduling tool uses the helper's returned timestamps. The script saves one JSONL trace per design under `docs/` and reuses complete traces on subsequent runs. Each case and variant runs once per design.

The Streamlit app and terminal use the validated converter by default. When the producer labels the requested interval as UTC, Python uses UTC for conversion. The tool trace keeps the model's original `arguments` and records `effective_arguments` when Python corrects the source zone.

The benchmark records the raw model response, tool evidence, readiness, token counts, latency, and machine-checkable assertions. Use a fresh output filename for each run. See the [report](docs/report.md), [example conversations](docs/example-conversations.md), and [first Ollama run](docs/ollama-run.jsonl).
