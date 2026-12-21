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

## OpenAI timezone comparison

We compared two tool designs with the saved instructor run on `gpt-4o-mini`. Each design used the same three v1 system prompts, model settings, calendar and user messages. Each variant saw two UTC cases and one Istanbul control in fresh chats. Both experimental designs used the same Python conversion. The field design took the original clock times and a source timezone on the scheduling tool. The converter design exposed a separate tool that returned timestamps for the model to pass to the scheduling tool.

| Design | Season Finale UTC | UTC across midnight | Istanbul control | Total business checks | Tool calls | Model calls |
|---|---:|---:|---:|---:|---:|---:|
| Submitted v1 | 0/3 | 0/3 | 3/3 | 3/9 | 12 | 17 |
| Timezone field | 0/3 | 0/3 | 1/3 | 1/9 | 12 | 18 |
| Separate converter | 1/3 | 1/3 | 3/3 | 5/9 | 17 | 26 |
| Converter with explicit UTC validation | 3/3 | 3/3 | 3/3 | 9/9 | 17 | 26 |

The business score checks the requested slot, verdict and permitted tools. The converter can also call its helper. A separate workflow check asks whether a passing converter turn actually passed the helper's timestamps to the business tool. Four of its five passing turns did so. The few-shot prompt handled the Istanbul control correctly with a direct review. The field design also checked the correct Istanbul slot in all three control turns, but two variants split the full proposal into separate schedule and reward checks and missed the required review verdict.

On both UTC cases, only the baseline prompt with the separate converter passed. It supplied `UTC`, found the 17:00–19:00 Istanbul conflict with Season Finale, and identified the other slot as outside the planning window. Its midnight reply gave the correct verdict but omitted the local end time of 00:30 on December 21. In submitted v1, the baseline prompt also described the Season Finale conflict correctly, but made an additional schedule check at the wrong time. The field design supplied `Europe/Istanbul` on all six UTC turns. The structured and few-shot prompts made the same source-zone error on all four of their UTC turns with the converter.

In the initial comparison, the separate converter missed four of six explicit UTC requests and used eight more model calls than the field design over nine turns. We then tested whether checking the producer's stated zone in Python could recover those four turns.

[Saved v1 trace](openai-instructor-v1.jsonl) · [Timezone field trace](openai-timezone-field.jsonl) · [Conversion tool trace](openai-timezone-converter.jsonl)

### Validating an explicit UTC source

We ran nine fresh OpenAI turns using the same three v1 prompts and converter schema. When the producer labels the input time range as UTC, Python gives that source zone precedence over the model's converter argument. The trace retains the original arguments and the corrected arguments. This run tested a single interval per message and one observation per case and prompt.

| Prompt | UTC checks before → after | Istanbul control before → after | Source zones corrected | Used converter output in passing turns, after |
|---|---:|---:|---:|---:|
| Baseline | 2/2 → 2/2 | 1/1 → 1/1 | 0 | 3/3 |
| Structured | 0/2 → 2/2 | 1/1 → 1/1 | 2 | 3/3 |
| Few-shot | 0/2 → 2/2 | 1/1 → 1/1 | 2 | 2/3 |

All three prompts found the Season Finale overlap at 17:00–19:00 Istanbul time and recognized that the midnight case ended outside the window at 00:30 Istanbul time on December 21. On both UTC cases, structured and few-shot supplied `Europe/Istanbul` to the converter and Python replaced it with `UTC`. Baseline supplied `UTC` itself. All three Istanbul controls passed without a correction. Few-shot called the review tool directly on that control, giving eight of nine turns that both passed and used the converter output. Both converter runs used 17 tool calls and 26 model calls.

The automated score covers tool results and readiness. In the structured midnight reply, the model correctly rejected the slot but described the planning cutoff as midnight UTC. The fixture cutoff is midnight **Istanbul time**, equivalent to 21:00 UTC on December 20. [Validated converter trace](openai-timezone-validated-converter.jsonl)

## Player-count follow-ups

The v2 prompts ask for an unknown count and tell the model to send `null` if it calls a reward tool before the producer answers. The schema allows that value, and Python holds the reward calculation until it has a positive count tied to the producer's proposal. Python handles grouped numbers and scaled amounts such as “2.5 million.” When the direct parser misses a phrase, the guard accepts a model-proposed count only if the current message corroborates it in audience-related wording.

The Streamlit and terminal chats use the validated converter and v2 prompts by default. The OpenAI comparison reuses the instructor's nine conversations and all three prompt variants. The strict tool score still requires a full review on the follow-up and flags extra reward checks. The allowed tools include `convert_slot` on turns that permit schedule checks.

| Prompt | Full follow-up reviews with correct counts and payouts, v1 → v2 | Strict follow-up passes, v1 → v2 | Strict suite passes, v1 → v2 |
|---|---:|---:|---:|
| Baseline | 1/6 → 6/6 | 0/6 → 2/6 | 7/15 → 10/15 |
| Structured | 1/6 → 6/6 | 1/6 → 1/6 | 8/15 → 10/15 |
| Few-shot | 1/6 → 6/6 | 1/6 → 3/6 | 8/15 → 12/15 |
| **Total** | **3/18 → 18/18** | **2/18 → 6/18** | **23/45 → 32/45** |

In the final v2 run, all 18 initial turns asked for the missing count and all 18 follow-ups completed a full review without a repeated question. The 50,000-player replies gave a 500,000-gem payout. All three “2.5 million players” replies produced a 25,000,000-gem payout and flagged the budget violation. The two UTC cases and the Istanbul control had the expected calendar results across all three prompts. All 13 strict failures came from an extra `check_rewards` call alongside a successful full review. There were no provider errors. [Final v2 OpenAI trace](openai-instructor-v2.jsonl)

## Live OpenAI smoke test

On 10 December 2026, the two-turn Meteor Convoy case ran in Streamlit with `gpt-4o-mini` and the baseline prompt. Both tool checks matched the expected inputs and outcomes.

| Turn | Tool and inputs | Verified outcome |
| --- | --- | --- |
| Initial proposal | `review_proposal` with 18:00–20:00 Istanbul time, 30 gems per player, and 50,000 eligible players | Changes needed. The Season Finale overlaps the slot, and 19:00–21:00 is available. The reward exceeds the per-player cap, and a payout of 1,500,000 gems exceeds the event budget. The budget allows up to 16 gems per player at this audience size. |
| Reward follow-up | `check_rewards` with 20 gems per player and the retained audience of 50,000 | Changes needed. The payout is 1,000,000 gems. The 800,000-gem budget covers up to 40,000 players. |

The first model reply incorrectly stated that 20 gems for 50,000 players would pay out 1,600,000 gems and omitted the 16-gem ceiling. The verified summary displayed the correct tool results. The first attempt at the follow-up returned HTTP 503. A retry in the same chat succeeded, and the model reply matched the reward tool.

The smoke test preceded the full OpenAI benchmark and is outside its totals.

## Provider diagnostics and Claude output budget

Provider errors now distinguish rejected credentials, model access, billing and usage limits, rate limits, timeouts, temporary outages, and requests that exceed the conversation context. The app uses HTTP status and known structured error codes to select its message. The messages shown in Streamlit and the terminal omit the raw provider response. Local Ollama connection failures point to its local server. [OpenAI error codes](https://developers.openai.com/api/docs/guides/error-codes) · [Claude API errors](https://platform.claude.com/docs/en/api/errors) · [Ollama API errors](https://docs.ollama.com/api/errors)

Claude's per-call output limit increased from 480 to 4,096 tokens. Adaptive thinking in Haiku 5.5 uses part of that budget. Claude output truncation and context exhaustion now produce separate messages. OpenAI and Ollama use 480 tokens per call. Tests cover the mapped failures and the new request limit. [Haiku 5.5 migration guide](https://platform.claude.com/docs/en/models/haiku-5-5/migration-guide) · [Claude stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons)

### Live Claude smoke test in Streamlit

The two Meteor Convoy messages ran in one Streamlit chat through Streamlit's test interface, using live calls to `claude-haiku-5-5`, the v2 baseline prompt, the validated converter, and a 4,096-token output limit per model call. Both turns passed the tool checks and displayed the verified summaries. Claude completed all five API calls without truncation or a provider error.

| Turn | Tool sequence | Verified outcome | Model calls | Output tokens across calls |
|---|---|---|---:|---:|
| Initial proposal | `convert_slot` → `review_proposal` | **Changes needed.** 18:00–20:00 Istanbul time overlaps Season Finale. The next slot is 19:00–21:00. At 30 gems for 50,000 players, the 1,500,000-gem payout breaks both limits. At that audience size, the maximum reward is 16 gems per player. | 3 | 910 |
| Reward follow-up | `check_rewards` | **Changes needed.** Claude kept the audience at 50,000 and checked 20 gems per player. The 1,000,000-gem payout exceeds the 800,000-gem budget. At 20 gems, the budget covers 40,000 players. | 2 | 477 |

Claude correctly explained both verdicts. Its first model reply also suggested keeping the 30-gem reward and reducing the audience to 26,666. That would meet the total budget and still exceed the 20-gem per-player cap. Streamlit's verified summary showed both limits and the valid 16-gem option. The erroneous suggestion appeared in the **Model reply** panel. [Live Claude trace](claude-meteor-convoy-streamlit.jsonl)

## OpenAI model replacement

OpenAI lists January 14, 2027 as the shutdown date for `gpt-4o-mini` and recommends `gpt-6-luna` as its replacement. The comparison uses Chat Completions, the same three v2 prompts, the validated converter, and a 480-token limit per call. Luna uses `reasoning_effort: "none"`, as required for function calling on this endpoint. The original suite has 27 turns and the instructor suite has 45 turns per model. The GPT-4o mini instructor run comes from the saved v2 trace. [Deprecation schedule](https://developers.openai.com/api/docs/deprecations) · [GPT-6 Luna API reference](https://developers.openai.com/api/docs/models/gpt-6-luna)

| v2 prompt | Original strict checks, mini → Luna | Instructor strict checks, mini → Luna |
|---|---:|---:|
| Baseline | 5/9 → 8/9 | 10/15 → 15/15 |
| Structured | 6/9 → 8/9 | 10/15 → 15/15 |
| Few-shot | 6/9 → 9/9 | 12/15 → 15/15 |
| **Total** | **17/27 → 25/27** | **32/45 → 45/45** |

| Model | Expected outcomes | Strict checks | Median turn latency | Model calls | Input tokens | Output tokens | Estimated cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| GPT-4o mini | 68/72 | 49/72 | 5.50 s | 151 | 180,962 | 13,166 | $0.0350 |
| GPT-6 Luna | 70/72 | 70/72 | 3.52 s | 169 | 213,185 | 9,962 | $0.0263 |

Both models completed 72 turns without provider errors or truncation. An expected outcome matches the readiness and required tool evidence. The strict score also checks that every tool used was permitted for the case. The cost estimate applies standard uncached token rates and is about 25% lower for Luna. The median was about 36% lower for Luna in these runs. Each prompt and case was run once per model, and the mini instructor comparison uses an earlier run, so the latency difference describes these samples. [GPT-4o mini pricing](https://developers.openai.com/api/docs/models/gpt-4o-mini) · [GPT-6 Luna pricing](https://developers.openai.com/api/docs/models/gpt-6-luna)

Luna passed all six explicit UTC checks and all 18 player-count follow-ups in the instructor suite. Its three midnight replies stated the December 21 local end date. In the original suite, its structured reply described the overlap as 10:00–11:00, the portion of the maintenance window inside the requested slot. The verified calendar showed the full maintenance window of 09:00–11:00. In the Meteor Convoy review, the mini few-shot reply misstated a payout figure. Luna's three replies correctly stated the 1,500,000-gem payout, the 16-gem ceiling for 50,000 players, and the next slot.

Luna's two strict misses were the baseline and structured Meteor Convoy follow-ups. Both supplied `null` instead of the earlier 50,000-player count. Python rejected those calls. The written replies gave the right capacity of 40,000 players, but the app lacked a verified reward result. The follow-up guard now supplies the previously validated count when a reward-only call explicitly sends `null`. When the producer has supplied no count, the app still asks for one. The trace shows both the original and executed arguments.

In a fresh Meteor Convoy rerun with the updated guard, Luna passed **6/6** turns across the three prompts. The few-shot follow-up sent `null`, and Python supplied 50,000. All three follow-ups verified the 1,000,000-gem payout and 40,000-player capacity. Mini passed **5/6** in the same rerun. The guard recovered two of its follow-ups, and its baseline prompt skipped the full initial review. These targeted results are separate from the full-suite totals above.

Luna is the OpenAI default in Streamlit, the terminal and the benchmark. It outscored mini in both suites and across all three variants, and the rerun verified the previously failing reward workflow. [Meteor Convoy rerun trace](openai-meteor-carryover-v2.jsonl)

[Mini original trace](openai-mini-original-v2.jsonl) · [Mini instructor trace](openai-instructor-v2.jsonl) · [Luna original trace](openai-luna-original-v2.jsonl) · [Luna instructor trace](openai-luna-instructor-v2.jsonl)

[Evaluation criteria](../evaluation/cases.json) · [Ollama trace](ollama-run.jsonl) · [Original OpenAI trace](openai-run.jsonl) · [OpenAI audience-validation rerun](openai-audience-guard-run.jsonl) · [Example conversations](example-conversations.md)
