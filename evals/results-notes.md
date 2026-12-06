## How these numbers are produced

- **Runtime.** Each plan is produced in the Claude app (Claude Code desktop): a fresh
  general-purpose agent receives only the scenario brief and the run rules printed by
  `python -m evals.ingest_app_run prompt --scenario <id> --mode <multi|mono>`. It follows
  `CLAUDE.md` and `.agents/`, launches the specialist sub-agents the orchestrator skills
  call for, and researches the live web. The session that wrote the grading grids never
  writes a graded plan.
- **Measures.** `evals/ingest_app_run.py` reads the run's transcripts (orchestrator and
  every descendant): exact model id, tokens per agent (input, output, cache writes, cache
  reads), active time (silences over 5 minutes excluded), sub-agents, handoffs, tool calls.
  The cost column is an **API list-price equivalent** (Sonnet 5.5: $2 / $10 per million
  input / output tokens, cache reads $0.10, cache writes 1.25x input, web search $10 per
  1,000); a subscription user pays a flat fee instead.
- **Grading.** Deterministic text checks only (`evals/run_output_evals.py`), no LLM judge.
  One run per scenario and configuration: live web research makes runs vary, so a
  difference of one or two checks on a single scenario is within noise.
- **Tools available to the agent.** The app session exposes the user's connectors. The
  Booking.com connector of claude.ai is allowed (it is part of a normal app session). The
  optional api-anything MCP server is excluded by the run prompt, except in the China
  run, which predates that rule: it made 5 api-anything calls and every data call failed
  (Google consent redirect, Google Flights internal error), so its plan uses no
  api-anything data.
- **Interrupted run.** The New Zealand run hit the 5-hour usage limit right after writing
  its plan; it was resumed with one message asking for that plan unchanged (43 s, no tool
  call). Its active time excludes the pause.

## Grid calibration (grid v1, frozen on 2026-12-06)

The grids were written before any agent output existed (grid v0, commit `67e03c5`). The
six baseline plans then exposed text formats that v0 misread. Each fix below is general
(it applies to every scenario), has its own test in `tests/test_output_scenarios.py`, and
was made before any score was published. Grid v1 is now frozen: the before/after and
mono/multi comparisons all use it.

| Fix | Why v0 was wrong |
|---|---|
| Day headings written as dates (`**Sam. 10 avril**`, `**Jeudi 7 :**`, `\| Mer 3 mars \|`) count as days, numbered from the brief's start date | The template does not require `Jour N` headings |
| A clock time before 05:00 after one past 20:00 is the next day | `22h10 ou 00h10` is not time going backwards |
| China entry accepts "passeports français" and French date formats | Too literal; the intent (nationality-specific, dated) was met |
| Budget tables that state their currency once (`## Budget (en euros)`) accept bare numbers | A valid table format |
| Exchange-rate lines (`655,957 XOF pour 1 €`) are not prices | A rate is not a price |
| One retrieval date for the whole source list dates every entry | The date is given |
| A cost row whose label mentions "par personne" is still an item | Only per-person summary rows restate totals |
| The budget cap is checked against the plan's stated total | A "remaining reserve" row is not spending; total/row consistency is the arithmetic check's job |
| Lisbon tram check accepts "trams 25 et 28" | Too literal |

Effect on the same six plans (checks passed):

| Scenario | Grid v0 | Grid v1 |
|---|---|---|
| lisbon-2-days | 9/16 | 13/16 |
| new-york-4-days | 10/15 | 13/15 |
| senegal-7-days | 10/16 | 15/16 |
| bolivia-10-days | 12/18 | 14/18 |
| china-15-days | 15/21 | 18/21 |
| new-zealand-30-days | 10/17 | 12/17 |
| **All** | **66/103** | **85/103** |

The 19-check difference measures the grader, not the agents.
