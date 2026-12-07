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
  optional api-anything MCP server is excluded by the run prompt, except in the
  multi-agent China run, which predates that rule: it made 5 api-anything calls and every data call failed
  (Google consent redirect, Google Flights internal error), so its plan uses no
  api-anything data.
- **Interrupted run.** The New Zealand run hit the 5-hour usage limit right after writing
  its plan; it was resumed with one message asking for that plan unchanged (43 s, no tool
  call). Its active time excludes the pause.

## Single agent vs multi-agent: what the comparison says

The mono runs use the same brief, model (Sonnet 5.5), tools and run rules as the multi
runs, plus one instruction: launch no sub-agent and do everything in one session. All six
mono runs launched 0 sub-agents. The table generated below gives the numbers.

- **Score: a tie.** 88/103 for the single agent, 85/103 for the orchestration (grid
  v2). Per scenario the gaps are one or two checks either way, within the noise of one
  run each.
- **Cost: the orchestration is about 3 times dearer.** It used about 3 times the tokens
  ($15.80 against $4.78 at API list price), mostly cache reads: every sub-agent
  re-reads the skills and shared references.
- **Time: the orchestration is not faster.** Its parallel sub-agents do not offset the
  extra hand-offs (27 min 39 s of wall-clock time over six scenarios, against
  21 min 23 s).
- **Where each wins.** The orchestration does better on feasibility (12/15 against
  10/15: daily travel times) and country checks. The single agent does better on the
  brief, sources and budget arithmetic. Both fail the same price-labelling check in all
  six scenarios.
- **Consequence for this project.** On these briefs the multi-agent layout buys no
  measurable quality for its cost. The step 5 fixes target the failure causes shared by
  both layouts, and the multi-agent layout is kept as the default only where the
  measures after step 5 justify it.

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

## Grid v2 (2026-12-06, before the step 5 fixes)

Sorting the baseline failures by cause turned up three more misreadings by the grader.
Two were fixed; the baselines were re-scored with the same grid v2, so every
before/after comparison is like for like.

| Fix | Why v1 was wrong |
|---|---|
| `Jour 1..3` sub-items inside a dated day (the days of a tour) no longer replace the date headings: the structure that covers more days wins | Mono Bolivia covered all 10 days but was read as 3 |
| Dated heading ranges (`**Mardi 6 au jeudi 8 juillet**`) cover every day in the range | Same plan |
| A single-value total may equal the sum of the rows' central values (`900 à 1 400 (central 1 200)`, else the midpoint) | Mono Senegal's totals were right |

Left as is: the price check also flags lines that restate the user's budget or a
threshold ("si le vol reste sous 1 100 €"). The step 5 template fix asks for a status on
every amount, which settles those lines without loosening the check.

Effect (checks passed, all six working scenarios): single agent 86 → 88/103, multi-agent
85 → 85/103.

## Step 5 results (partial run, 2026-12-07)

The four fixes (commits a678993, c638fc6, 05c7025, ba82e69) were measured on **5 of the
6 working scenarios, multi-agent layout only**. The Senegal multi run, the six
single-agent runs and the two held-out controls were stopped to save the subscription
quota: there is no held-out evidence yet, and the before/after table below covers the
five shared scenarios. China, Bolivia and New Zealand hit the usage limit mid-run and
were resumed with one message (their active time excludes the pause).

- **Total: flat.** 70/87 before, 71/87 after (grid v2). One run per scenario, so this is
  within noise.
- **Budget: fixed.** 1/5 → 5/5. Every plan built its table with `budget-total`, so the
  totals add up, and each plan now says when its high end goes over the cap (Bolivia,
  China, New Zealand) instead of hiding it.
- **Sources: fixed.** 14/16 → 16/16: every source line keeps its retrieval date.
- **Prices: better, not solved.** The check is all-or-nothing per plan and still fails
  5/5, but the share of amount lines without a status or date fell from 97/184 (53 %)
  to 44/172 (26 %). What remains is mostly the summary line restating the cap overrun
  and prices quoted in prose.
- **Feasibility: worse, partly a template/grid mismatch.** 10/13 → 8/13. The new
  template lets a flight day say `Trajets : en vol`, which grid v2 does not accept as a
  travel time (New Zealand days 1–2, Bolivia day 10). Two time-order failures read
  opening hours or a sunset time as a step back in the day. The grid was left frozen
  during the measure; the mismatch is reported, not patched.
- **Country: 20/20 → 18/20.** China lost the nationality wording on entry and the
  station security check; no fix targeted these, so this is run-to-run variance.
- **Cost: about 40 % higher** ($13.71 → $19.12, tokens 21.0M → 34.5M), driven by the
  three long runs that launched 8 to 10 sub-agents and were resumed after the limit.
  Lisbon and New York cost about the same as before.

Not done, and left as follow-ups: the after-fix single-agent runs, the Senegal multi run,
and the held-out controls before/after (a worktree at cfe2c73 gives the pre-fix skills).

## Optimizations (2026-12-07): single session by default + plan-check

Three changes, decided from the measures above:

1. `quick` and `standard` plans run in one session; only `exhaustive` launches
   sub-agents (commit eb043db).
2. `plan-check` (commit 2ab81c3): the agent runs the grid's common checks on its own
   draft and fixes what they list before handing back. The checks moved into the
   package and the grid imports them, so recorded scores did not change.
3. Flight days give a flight time instead of `en vol` alone (same commit).

Measured on two scenarios only (New York, Senegal), one run each, with the run prompt
leaving the single-session or sub-agent choice to the pack (`--mode default`; both
runs chose one session, 0 sub-agents, and called `budget-total` and `plan-check`):

- **Score:** 28/31, the same as the multi-agent baseline (28/31) and one check above the
  single-agent baseline (27/31).
- **Cost:** $1.44 against $4.44 for the multi-agent baseline (about 3 times less) and
  $1.24 for the single-agent baseline; tokens 3.1M against 6.8M.
- **Where it moved:** prices 0/2 → 2/2 and budget 1/2 → 2/2 (the first plans to pass the
  price check), but New York lost two country checks (tips, an official transit
  source) and retained no named hotel because the booking pages it tried were
  unreadable and it did not use the Booking connector.

Caveat: `plan-check` runs the same common checks that grade the plan, so their rise is
partly by construction. The evidence that does not depend on it is the cost and the
scenario-specific checks, which moved down by two on this small sample. Two runs are
not enough to claim a quality gain; they show the cost cut holds without a score loss.

### Follow-up fix: deferred connectors and local practicalities (commit 7a9c177)

The New York run above named no hotel and lost the tipping and official-transit checks.
Two general causes were fixed: tool routing now says to search the host's tool list for
deferred connectors before falling back to web pages, and the template asks for the
transit operator's official fare page and for payment, tipping and sales-tax customs.

One New York re-run (`optimized-v2`, one session, 0 sub-agents): **15/15**, the first
plan to pass every check, with three named hotels from the Booking connector, at $1.07
(against $0.74 for the first optimized run and $2.35 for the multi-agent baseline).
It also found that New York Comic Con falls on the trip dates and moved the base away
from Midtown West. One run on one scenario: a sign, not a measure.

## With the optional api-anything source (step 6, 2026-12-07)

The api-anything MCP server (pinned 0.6.1, local-only, read-only, off by default; see
`docs/api-anything.md`) was turned on for one run each of New York and Senegal, same
briefs, same model, default mode (commit a263d63). Compared with the latest run of each
scenario without it:

| | New York without → with | Senegal without → with |
|---|---|---|
| Score | 15/15 → 15/15 | 15/16 → 16/16 |
| Flight fares in the plan | none (`non coté`, "tarifs 2027 illisibles") → real fares per leg (Air France direct 538 USD, Aer Lingus via Dublin 429 USD, return 362 USD) | an Air France "dès 462 EUR" teaser for other dates → real fares for the exact dates (Vueling via Barcelona 241 USD, ITA return 423 USD, Air Senegal direct 592 USD) |
| Active time | 4 min 38 s → 4 min 18 s | 2 min 35 s → 5 min 52 s |
| Tokens | 2.37M → 3.47M | 1.46M → 3.68M |
| Est. cost (API list price) | $1.07 → $1.24 | $0.70 → $1.44 |
| api-anything calls | 0 → 7 | 0 → 10 |

What it changed: both plans now price the flights for the exact dates from Google
Flights, so the budget's largest line moved from an estimate to an observed value, and
Senegal stayed under the cap (the run without it overshot, `budget-within-cap`). The
Senegal run also used Google Maps for restaurant candidates. Booking rates still came
from the first-party Booking connector, which the routing puts first.

What it cost: about 1.2 to 2 times the tokens, mostly from reading operation lists and
results. Both runs also read the ECB exchange rate through api-anything, a site the
source note does not list; harmless (public reference rate), but outside the documented
scope. The plans label the fares `relevé le` rather than the longer
`observé le … via api-anything` wording, and name the source in the source list.

Caveats: one run per scenario; the Senegal run without the source predates the
connector fix (commit eb043db against 7a9c177), so part of its gain may come from that
fix. The score grid does not check whether a fare is for the exact dates, so the main
gain shows in the plans, not in the score. The two phone-like strings the ingest flags
in the Senegal plan are a date in a Google Flights URL and public map coordinates.
