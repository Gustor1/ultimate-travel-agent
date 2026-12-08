# Ultimate Travel Agent

**English** · [Français](README.fr.md)

[![M8ven Score](https://m8ven.ai/badge/mcp/gustor1-ultimate-travel-agent-dboc4d?v=67c79fb9bddeb27e2f85b347c35535cb)](https://m8ven.ai/mcp/gustor1-ultimate-travel-agent-dboc4d)

A portable pack of agent skills that plans real trips: one orchestrator routes a brief to 15 travel specialists (flights, lodging, transport, safety, budget…), single-session or multi-agent.
Deterministic Python tools do the arithmetic and check the draft, and an optional MCP server exposes them to any agent.
Plan quality is measured, not claimed: real recorded runs are graded by a deterministic grid, and every fix is scored before and after.

> [!IMPORTANT]
> The pack prepares and checks travel decisions. It never buys a ticket or books a room, and it does not replace a final check on official sources.

![Recorded multi-agent run: China, 15 days, family of three](docs/assets/demo-china.gif)

*A real recorded run, replayed from its transcript (`python -m evals.render_demo_gif`): brief, specialists dispatched, plan handed back, grid score.*

## Architecture

```mermaid
flowchart LR
    B[Traveller's brief] --> O[travel-orchestrator]
    O --> D{Depth mode}
    D -- quick / standard --> S[One session applies<br/>the specialist skills]
    D -- exhaustive --> M[multi-agent-orchestration<br/>sub-agents + compact-handoff/v2]
    S & M --> R[Research specialists<br/>flight-search · transport-research<br/>accommodation-research · activity-curator<br/>local-discovery · travel-safety]
    R -. live sources .-> W[(Web, connectors,<br/>optional api-anything)]
    R --> C[Deterministic CLI<br/>budget-total · plan-check<br/>hotel-compare · route-optimize …]
    C --> P[Plan in 10 sections<br/>trip-output-template]
    P --> G[evals: deterministic grid<br/>no LLM judge]
```

| Directory | Contents |
| --- | --- |
| `.agents/skills/` | 15 travel skills, the single source of truth for agent behaviour |
| `.agents/shared/` | Protocols, evidence policy, depth modes, output template, conditional scenario and regional references |
| `.agents/agents/`, `.agents/workflows/` | 12 specialist definitions, 9 ready-made workflows |
| `src/ultimate_travel_agent/` | CLI, contracts, validators and deterministic calculations (`budget-total`, `plan-check`, …) |
| `src/ultimate_travel_agent/mcp/` | Optional stdio MCP adapter, 32 tools with safety annotations |
| `evals/` | Output scenarios, recorded runs, the grading grid and the published results |

Design choices backed by the measures below: `quick` and `standard` plans run in **one session** and only `exhaustive` plans (multi-country, separate tickets, high altitude…) dispatch sub-agents; amounts are added by `budget-total`, never by the model; the agent runs `plan-check` on its own draft before handing it back.

## Results

Plans come from real runs in the Claude app (Sonnet 5.5, live web, one run per scenario and configuration), recorded with their transcripts in [`evals/recorded-outputs/`](evals/recorded-outputs/). A deterministic grid checks structure, sources, prices, budget, feasibility, brief fit and country rules. Costs are API list-price equivalents. Full tables and caveats: [`evals/RESULTS.md`](evals/RESULTS.md).

**Single agent vs multi-agent** (6 scenarios, before any fix)

| | Score | Tokens | Est. cost |
|---|---|---|---|
| Multi-agent (sub-agent per specialist) | 85/103 (83 %) | 24.0M | $15.80 |
| Single session | 88/103 (85 %) | 8.0M | $4.78 |

One session matched the multi-agent score at a third of the cost, so it became the default for `quick` and `standard`.

**Before / after the fixes** (multi-agent, 5 scenarios, same briefs)

| Criterion | Before | After |
|---|---|---|
| Budget arithmetic and cap | 1/5 | 5/5 |
| Dated sources | 14/16 | 16/16 |
| Priced lines labeled and dated | 0/5 (53 % of lines failing) | 0/5 (26 % failing) |
| Feasibility | 10/13 | 8/13 |
| **Total** | **70/87** | **71/87** |

The targeted criteria moved; the total barely did, and two criteria went down. That is why the next change was structural rather than more instructions.

**Optimized default** (one session + `plan-check` + deterministic budget, New York and Senegal)

| | Score | Est. cost |
|---|---|---|
| Multi-agent baseline | 28/31 | $4.44 |
| Single-session baseline | 27/31 | $1.24 |
| Optimized default | 28/31 | $1.44 |
| Optimized + connector fix (New York only) | 15/15 | $1.07 |

**With the optional api-anything source** (same briefs, default mode)

| | New York | Senegal |
|---|---|---|
| Score without → with | 15/15 → 15/15 | 15/16 → 16/16 |
| Flight fares in the plan | not priced → real fares for the exact dates | other-date teaser → real fares for the exact dates |
| Est. cost without → with | $1.07 → $1.24 | $0.70 → $1.44 |

Honest limits: one run per configuration, so a one- or two-check gap on one scenario is noise; `plan-check` shares the grid's common checks, so part of their rise is by construction; the held-out control scenarios (Japan, Uzbekistan) have not been run yet.

## Quick start

Requires Python 3.10 or later.

```bash
git clone https://github.com/Gustor1/ultimate-travel-agent.git
cd ultimate-travel-agent
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,mcp]"
pytest -q
```

Then open the folder in Claude Code, Codex or another compatible agent and give it a trip brief. `CLAUDE.md`, `AGENTS.md` and `.agents/` route the agent to the right skills.

### Install the pack in another project

```bash
python -m pip install ultimate-travel-agent
ultimate-travel-agent install-skills --target /path/to/project --include-agents --include-workflows
ultimate-travel-agent uninstall-skills --target /path/to/project   # keeps files you edited
```

### CLI

```bash
ultimate-travel-agent budget-total --currency EUR --reserve-percent 10 --cap 5000 \
  --line "Flights|1456-1657|relevé" --line "Hotel|1261-1450|relevé"
ultimate-travel-agent plan-check plan.md --days 4 --start-date 2027-10-07 --cap 5000
ultimate-travel-agent --help   # validators, search plans, hotel and door-to-door comparisons, routing…
```

### MCP server

```bash
python -m pip install "ultimate-travel-agent[mcp]"
ultimate-travel-agent-mcp
```

File operations stay inside the current directory unless `ULTIMATE_TRAVEL_AGENT_MCP_ROOT` names another root. Nothing is bought or booked; secrets come only from environment variables and are never returned or logged.

### Optional data source: api-anything

Off by default. When a run turns it on, flight, lodging and local-discovery research can read Google Flights, Booking.com, Airbnb, Trip.com and Google Maps through the [api-anything](https://www.npmjs.com/package/api-anything) MCP server (pinned, local-only, read-only). Setup, per-site limits and terms of use: [`docs/api-anything.md`](docs/api-anything.md).

## Evaluate it yourself

```bash
python -m evals.run_skill_evals                       # skill routing, 41 cases
python -m evals.score_recorded                        # re-grade every recorded plan
python -m evals.ingest_app_run prompt --scenario china-15-days --mode default
```

Run the printed prompt in a fresh agent, then record it with `python -m evals.ingest_app_run ingest …` and publish with `python -m evals.score_recorded --publish`. `tests/test_recorded_outputs.py` fails if a published score would go down.

## Documentation

- [Getting started](docs/getting-started.md) · [Travel workflow](docs/travel-workflow.md) · [Architecture](docs/architecture.md)
- [Skills catalog](docs/skills-catalog.md) · [Token efficiency](docs/token-efficiency.md) · [Source verification policy](docs/source-verification.md)
- [TravelDossier v1](docs/travel-dossier-v1.md) · [MCP tool annotations](docs/mcp-tool-annotations.md) · [Known limitations](docs/known-limitations.md)
- [Evaluation results](evals/RESULTS.md) · [Brief templates](examples/)

## Development

```bash
python -m pip install -e ".[dev,mcp]"
pytest -q
ruff check src tests
ruff format --check src tests
mypy src/ultimate_travel_agent
python -m evals.run_skill_evals
```

Tests and Python code check the pack's contracts, safety, coverage and arithmetic; they are never injected into travel prompts.
