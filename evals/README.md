# Skill routing evals

`skill-routing-cases.yaml` contains positive, negative, edge, and overlap prompts for
the nine highest-priority skills. Run the deterministic, API-free baseline with:

```bash
python -m evals.run_skill_evals
```

The baseline deliberately measures routing boundaries only. It does not grade research
quality or claim that regex routing is the production host's selection algorithm. A
future optional LLM judge may consume the same corpus, but it must remain outside the
default test suite, record model/version/settings, and never replace these deterministic
regressions.

# Output-quality scenarios

`output-scenarios/` holds deterministic grading grids for full trip plans, scored by
`run_output_evals.py` (`python -m evals.run_output_evals <scenario.yaml> <plan.md> [--json]`).

| Scenario | Role | Continent | Days | Travelers | Cap (EUR) |
|---|---|---|---|---|---|
| `london-6-days` | legacy example | Europe | 6 | 2 | — |
| `lisbon-2-days` | working | Europe | 2 | 2 | 600 (excl. Paris flight) |
| `new-york-4-days` | working | North America | 4 | 2 | 5,000 |
| `senegal-7-days` | working | Africa | 7 | 2 | 3,600 |
| `bolivia-10-days` | working | South America | 10 | 2 | 4,400 |
| `china-15-days` | working | Asia | 15 | 3 (incl. child) | 9,000 |
| `new-zealand-30-days` | working | Oceania | 30 | 2 | 12,000 |
| `control/japan-5-days` | held-out control | Asia | 5 | 1 | 2,000 |
| `control/uzbekistan-8-days` | held-out control | Asia | 8 | 2 | 3,200 |

Every non-legacy scenario sets `common_checks: true`, which adds the shared grid:
template sections, readiness label, labeled and dated prices, budget arithmetic, the
brief's budget cap, exact day count, non-decreasing clock times per day, a travel time
per day, dated sources, and the source-conflicts block. Each scenario then adds its
traveler, country and official-source checks. Every check belongs to one criterion
(`structure`, `sources`, `prices`, `budget`, `feasibility`, `brief`, `country`) and the
score is reported per criterion.

The control scenarios are held out: they are not run or inspected while fixing skills,
only at the end to check that fixes generalize.

`tests/test_output_scenarios.py` proves each grid: a minimal synthetic plan passes, and
each targeted defect fails exactly the check it targets. These checks are text proxies:
a passing plan can still be a poor plan, and a strong plan can fail on phrasing.

# Recorded plans and non-regression

Plans are produced the way a user produces them: in a Claude Code session of the Claude
app, a fresh agent receives the prompt printed by
`python -m evals.ingest_app_run prompt --scenario <id> [--mode mono] [--api-anything]`
and orchestrates the run. After it finishes:

```bash
python -m evals.ingest_app_run ingest --session-dir <~/.claude/projects/.../<session>> \
    --agent-id <id> --scenario <id> --label baseline-multi --mode multi
python -m evals.score_recorded --publish   # writes evals/scores.json and evals/RESULTS.md
```

`tests/test_recorded_outputs.py` re-grades every recorded plan with no LLM call and fails
if any score falls below `evals/scores.json`, or if a recorded file holds a local path or
a non-government email address. See `evals/RESULTS.md` for the method, the grid
calibration log and the numbers.
