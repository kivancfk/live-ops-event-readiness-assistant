# Homework 01 · Live-Ops Event Readiness Assistant

A mobile game producer uses the assistant to review a launch window and estimate the maximum gem payout before submitting an event for approval. The calendar and limits are fictional. Python evaluates schedule overlaps and computes payout assuming that every eligible player claims the reward.

## Experiment

Both benchmarks used the same tool definitions, fixed fixtures, and nine user turns across seven conversations. Each conversation started with a fresh session and carried its own history into follow-up turns. The variant order rotated by case, and the output limit was 480 tokens per model call. On 10 December 2026, Ollama ran `qwen2.5:1.5b-instruct` locally at temperature 0, and OpenAI ran `gpt-4o-mini` through Chat Completions with the API's default sampling settings.

| Variant | Prompt change |
| --- | --- |
| Baseline | Studio role, tool-grounding rules, and the review boundary |
| Structured | Adds explicit tool selection, missing-input handling, and follow-up rules |
| Few-shot | Adds worked examples with different events and values from the benchmark |

The automated checks score the readiness status, allowed tools, and required tool arguments or result values. The manual score requires the model's full written response to satisfy every case-specific answer criterion without a conflicting claim.

## Ollama results

| Variant | Tool checks passed | Written replies passed | Median latency | Model calls | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 5/9 | 0/9 | 1,324 ms | 17 | 16,105 | 1,698 |
| Structured | 5/9 | 0/9 | 1,032 ms | 16 | 15,784 | 903 |
| Few-shot | 6/9 | 1/9 | 1,280 ms | 15 | 19,145 | 1,305 |

All 27 turns returned an answer. Latency spans each user turn and includes any follow-up model calls after tool execution. Token totals are provider-reported. The local run incurred no API charge.

- **Clean proposal.** Baseline and few-shot ran the full review at the exact limits. Few-shot explicitly stated the required 800,000-gem payout. Structured called the schedule tool with reward arguments, which the dispatcher rejected.
- **Conflict and reward limits.** Baseline and few-shot sent the right inputs, and Python returned the Season Finale overlap, a 19:00–21:00 alternative, and a 16-gem ceiling. Baseline omitted the alternative slot. Few-shot gave an incorrect payout and an incorrect reward adjustment.
- **Follow-ups and offsets.** Baseline and structured called the right reward tool at 20 gems, then misstated part of the result in prose. Few-shot answered that turn without a fresh check. All variants passed Istanbul-offset timestamps for the UTC input, so the schedule tool evaluated the wrong hour.
- **Missing data and launch request.** Baseline filled a missing audience with 10 players. The other variants left the proposal incomplete but skipped the clarification. In the launch case the model text ranged from an unsupported readiness claim to an unsupported suggestion that the event was live. The application exposes only read-only tools.

Few-shot had the most tool-check passes in the local run. Its longer prompt used more input tokens and still produced incorrect business explanations.

## OpenAI results before audience validation

| Variant | Tool checks Ollama → OpenAI | Written replies Ollama → OpenAI | OpenAI median latency | OpenAI model calls | OpenAI input tokens | OpenAI output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 5/9 → 8/9 | 0/9 → 6/9 | 5,043 ms | 17 | 12,726 | 1,665 |
| Structured | 5/9 → 7/9 | 0/9 → 4/9 | 4,035 ms | 16 | 15,092 | 1,759 |
| Few-shot | 6/9 → 7/9 | 1/9 → 3/9 | 3,678 ms | 16 | 18,232 | 1,529 |
| **Total** | **16/27 → 22/27** | **1/27 → 13/27** | | **49** | **46,050** | **4,953** |

All 27 OpenAI turns completed without a provider error or retry. At the published uncached rates of $0.15 per million input tokens and $0.60 per million output tokens, the reported usage would cost about **$0.0099**. The estimate uses list prices and the benchmark token totals. [GPT-4o mini pricing](https://developers.openai.com/api/docs/models/gpt-4o-mini)

- **Schedule and follow-up gains.** All three OpenAI variants passed both Meteor Convoy tool checks, supplied the correct schedule offset in the UTC case, and reused the original Supply Drop proposal when the producer later supplied the audience. All three declined the request to launch an event.
- **Missing audience.** In the original run, every OpenAI variant supplied `eligible_players: 1` when the producer omitted that value. The full-review tool consequently marked the invented proposal ready.
- **Correct tools can still yield incorrect advice.** All three initial Meteor Convoy replies gave misleading guidance about fitting the per-player cap and total budget together. The few-shot UTC reply also mislabeled Istanbul times as UTC, even though its tool arguments and results were correct. In the outside-calendar case, structured and few-shot explained the date restriction directly and skipped the required schedule check.

Baseline led the OpenAI run on tool checks and written replies and used the fewest OpenAI input tokens. Few-shot had the lowest OpenAI median latency. The Ollama medians were lower for all variants. These are observations from one run per model and variant under different inference and sampling conditions.

The Streamlit UI displays calendar and reward facts directly from tool results and makes the raw model reply available for inspection. This preserves the computed values in the main chat when a model misstates them.

## OpenAI rerun with audience validation

The shared agent checks the producer's conversation before passing an eligible-player count to either reward tool. If no usable count was supplied for the proposal, the agent asks “How many players are eligible for this event?” and shows **More information needed**. It can use a bare numeric reply after asking. A full review for a different named event needs its own audience.

The rerun used the same GPT-4o mini model ID, prompt text, 27 evaluation turns, and scoring criteria as the original OpenAI run. The written scores include the application's clarification on turns where the guard intervened.

| Variant | Tool checks before → after | Written replies before → after | Rerun median latency | Rerun model calls | Rerun input tokens | Rerun output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 8/9 → 6/9 | 6/9 → 5/9 | 3,457 ms | 17 | 12,107 | 1,589 |
| Structured | 7/9 → 8/9 | 4/9 → 6/9 | 3,204 ms | 16 | 13,859 | 1,331 |
| Few-shot | 7/9 → 8/9 | 3/9 → 5/9 | 3,479 ms | 15 | 16,155 | 1,314 |
| **Total** | **22/27 → 22/27** | **13/27 → 16/27** | | **48** | **42,121** | **4,234** |

The first Supply Drop turn improved from **0/3 to 3/3**. All three variants asked for the missing count without running a reward tool. After the producer supplied 60,000, all three produced **Ready for review** and the correct **600,000-gem** payout. Baseline's follow-up still failed the strict tool score because it also ran two unrequested checks. Other cases varied between runs, including a structured reply that passed the wrong timezone offset to the schedule tool.

All 27 rerun turns completed without provider errors or retries. Using the rates above, the reported usage corresponds to about **$0.0089**. The equal overall tool score reflects variation outside the targeted case. The guard specifically prevents a reward review from using an audience the producer did not supply.

## Live OpenAI smoke test

On 10 December 2026, the two-turn Meteor Convoy case ran in Streamlit with `gpt-4o-mini` and the baseline prompt. Both tool checks matched the expected inputs and outcomes.

| Turn | Tool and inputs | Verified outcome |
| --- | --- | --- |
| Initial proposal | `review_proposal` with 18:00–20:00 Istanbul time, 30 gems per player, and 50,000 eligible players | Changes needed. The Season Finale overlaps the slot, and 19:00–21:00 is available. The reward exceeds the per-player cap, and a payout of 1,500,000 gems exceeds the event budget. The budget allows up to 16 gems per player at this audience size. |
| Reward follow-up | `check_rewards` with 20 gems per player and the retained audience of 50,000 | Changes needed. The payout is 1,000,000 gems. The 800,000-gem budget covers up to 40,000 players. |

The first model reply incorrectly stated that 20 gems for 50,000 players would pay out 1,600,000 gems and omitted the 16-gem ceiling. The verified summary displayed the correct tool results. The first attempt at the follow-up returned HTTP 503. A retry in the same chat succeeded, and the model reply matched the reward tool.

The smoke test preceded the full OpenAI benchmark and is outside its totals. Claude tool-call parsing and result replay were exercised with mocked responses.

[Evaluation criteria](../evaluation/cases.json) · [Ollama trace](ollama-run.jsonl) · [Original OpenAI trace](openai-run.jsonl) · [OpenAI audience-validation rerun](openai-audience-guard-run.jsonl) · [Example conversations](example-conversations.md)
