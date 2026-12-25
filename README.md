# Live-Ops Event Readiness Assistant

Built for **Homework 01 in the Prompt Engineering course**. The project compares baseline, structured, and few-shot prompts across the same tool-calling scenarios.

An English-language chatbot for a fictional mobile game studio. A producer proposes an event, and the assistant checks its calendar slot and gem rewards. It shows conflicts, the next slot of the same duration, and the largest reward that fits both the per-player cap and the event budget. Its tools read only the sample calendar and reward policy.

## Set up Scout

Use Python 3.11 or later. If you are starting from GitHub, clone the repository. The commands below use a macOS or Linux shell.

```sh
git clone https://github.com/kivancfk/live-ops-event-readiness-assistant.git
cd live-ops-event-readiness-assistant
```

From the project directory, create a virtual environment and install Streamlit.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Set up either provider below, or both if you want to compare them.

### Ollama and local models

Install Ollama for your operating system. On macOS, drag Ollama into Applications, open it, and follow its prompt to install the command-line tool if needed. If Ollama's local server is stopped, run `ollama serve` in a separate terminal and leave it running. [Download Ollama](https://ollama.com/download) · [Ollama CLI reference](https://docs.ollama.com/cli)

Download the project's smaller default model, then check the installed model list.

```sh
ollama pull qwen2.5:1.5b-instruct
ollama list
```

For a larger local alternative, run `ollama pull qwen2.5:7b-instruct`. In Scout, select **Ollama (local)** and pick an installed tag from the **Model** dropdown. If a newly downloaded tag is missing, wait 30 seconds and reload Scout. [Qwen2.5 model tags](https://ollama.com/library/qwen2.5/tags)

### Save an OpenAI API key

Create a secret key in your OpenAI API project. [OpenAI API keys](https://platform.openai.com/api-keys)

From the project directory, create a private local copy of the environment template. The copy command preserves an existing `.env`.

```sh
cp -n .env.example .env
chmod 600 .env
```

Open `.env` in a text editor, for example with `nano .env`, and replace the empty `OPENAI_API_KEY` value with your key. Keep the quotes and the `export` keyword.

```sh
export OPENAI_API_KEY="your-key"
```

Save the file. In nano, press **Ctrl+O**, **Enter**, then **Ctrl+X**. The repository ignores `.env`. Keep your real key in that local file and share `.env.example` as the template. Load the key from the same terminal you will use to start Scout. Repeat this step in a new terminal.

```sh
source .env
```

In Scout, select **OpenAI** and choose a model. **GPT-6 Luna** (`gpt-6-luna`) is the default. The dropdown also offers GPT-5.4 mini and legacy GPT-4o mini. Cloud model dropdowns accept a custom model ID for tool-capable models available to your account. For Claude, set `ANTHROPIC_API_KEY` in `.env` and load the file before starting Scout to see Claude in the sidebar.

### Start the chat UI

With the virtual environment active and your chosen provider set up, run Streamlit from the project directory.

```sh
python -m streamlit run ui.py --server.address 127.0.0.1
```

Open the local URL printed in the terminal, usually [http://127.0.0.1:8501](http://127.0.0.1:8501). Choose a **Provider**, **Model**, and **Prompt variant** in the sidebar. Paste your message into the chat box at the bottom and press Enter.

## Prompts to try in Scout

The fictional calendar covers **14–20 December 2026** in Istanbul time. Use the dates below to test the supplied calendar and reward policy.

### Full review and reward follow-up

Start with this proposal.

> Review Meteor Convoy for 18 December 2026, 18:00 to 20:00 Istanbul time, with 30 gems per player and 50,000 eligible players.

Look for **Changes needed**, a Season Finale overlap, and a next available slot of **19:00–21:00**. The payout is **1,500,000 gems**, and the maximum reward for that audience is **16 gems per player**.

In the same chat, send this follow-up.

> Keep 20 gems per player. How many players can we afford under the current budget? Just check the rewards.

Scout should retain the audience of 50,000. At 20 gems each, that audience would cost **1,000,000 gems**. The **800,000-gem** budget can cover **40,000 players**.

### Missing player count

Select **New chat** and send this proposal.

> Review Supply Drop for 15 December 2026, 10:00 to 11:00 Istanbul time, with a reward of 10 gems per player.

Scout should ask how many players are eligible. Reply in the same chat.

> There are 60,000 eligible players. Please review the full proposal.

Check for **Ready for review** and a **600,000-gem** maximum payout.

### Schedule only in UTC

Select **New chat** and send this request.

> Check the schedule only. Can we run an event from 07:00 to 09:00 UTC on 16 December 2026?

The requested slot is **10:00–12:00 Istanbul time** and overlaps server maintenance. The next two-hour slot is **11:00–13:00 Istanbul time** (**08:00–10:00 UTC**).

## Compare the prompt variants in the UI

The **Prompt variant** dropdown controls Scout's instructions. The messages above are the producer's inputs, which you can reuse for each variant.

| Variant | What it adds |
| --- | --- |
| **baseline** | The studio context and basic review instructions |
| **structured** | More explicit rules for choosing tools and handling follow-ups |
| **few-shot** | The structured instructions plus worked examples |

1. Keep the **Provider** and **Model** fixed. Select **baseline**, click **New chat**, and send the two Meteor Convoy messages in order.
2. Open **Tool trace** to check which tools ran, what inputs Scout used, and what they returned. Open **Model reply** when shown to compare the model's wording with the verified summary.
3. Select **structured** and repeat the same two messages in the fresh chat. Repeat with **few-shot**.
4. Compare the verdict, retained player count, payout, and any skipped or redundant tool calls. Repeat with the missing-count and UTC cases to see how each variant handles those inputs.

## Use Scout from the terminal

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
