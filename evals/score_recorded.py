"""Score recorded plans, publish the scores, and render ``evals/RESULTS.md``.

``evals/recorded-outputs/<label>/<scenario-id>/plan.md`` holds plans produced by real
runs (see ``ingest_app_run.py``). This script grades each one with the deterministic
grids, without any LLM call.

    python -m evals.score_recorded            # print scores
    python -m evals.score_recorded --publish  # write evals/scores.json and evals/RESULTS.md

``evals/scores.json`` is the last published score. ``tests/test_recorded_outputs.py``
re-grades the recorded plans and fails if any published score would go down.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

from evals.run_output_evals import CRITERIA, score_plan

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "evals" / "output-scenarios"
OUTPUTS = ROOT / "evals" / "recorded-outputs"
SCORES = ROOT / "evals" / "scores.json"
RESULTS = ROOT / "evals" / "RESULTS.md"
RESULTS_HEADER = ROOT / "evals" / "results-notes.md"


def scenario_paths() -> dict[str, Path]:
    paths: dict[str, Path] = {}
    for path in SCENARIOS.rglob("*.yaml"):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        paths[str(raw["id"])] = path
    return paths


def collect() -> dict[str, dict[str, dict[str, Any]]]:
    """``{label: {scenario_id: record}}`` for every recorded plan."""
    paths = scenario_paths()
    runs: dict[str, dict[str, dict[str, Any]]] = {}
    for plan_path in sorted(OUTPUTS.glob("*/*/plan.md")):
        label = plan_path.parent.parent.name
        scenario_id = plan_path.parent.name
        if label.startswith(".") or scenario_id not in paths:
            continue
        meta_path = plan_path.with_name("meta.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        score = score_plan(paths[scenario_id], plan_path.read_text(encoding="utf-8"))
        raw = yaml.safe_load(paths[scenario_id].read_text(encoding="utf-8"))
        runs.setdefault(label, {})[scenario_id] = {
            "score": score.to_dict(),
            "meta": meta,
            "role": raw.get("role", "working"),
        }
    return runs


def published_view(runs: dict[str, dict[str, dict[str, Any]]]) -> dict[str, Any]:
    view: dict[str, Any] = {}
    for label, scenarios in sorted(runs.items()):
        view[label] = {}
        for scenario_id, record in sorted(scenarios.items()):
            score = record["score"]
            meta = record["meta"]
            view[label][scenario_id] = {
                "role": record.get("role", "working"),
                "passed": score["passed"],
                "total": score["total"],
                "by_criterion": score["by_criterion"],
                "failed_checks": [r["check_id"] for r in score["results"] if not r["passed"]],
                "mode": meta.get("mode"),
                "models": meta.get("models"),
                "recorded_at": meta.get("recorded_at"),
                "tokens_total": (meta.get("tokens") or {}).get("total"),
                "active_duration_s": meta.get("active_duration_s"),
                "estimated_cost_usd": meta.get("estimated_cost_usd_api_list_price"),
                "subagents_launched": meta.get("subagents_launched"),
                "handoffs_exchanged": meta.get("handoffs_exchanged"),
                "web_searches": meta.get("web_searches"),
                "mcp_tools_used": meta.get("mcp_tools_used"),
            }
    return view


def _pct(passed: int, total: int) -> str:
    return f"{passed}/{total} ({100 * passed / total:.0f} %)" if total else "—"


def _fmt_int(value: Any) -> str:
    return f"{value:,}".replace(",", " ") if isinstance(value, int) else "—"


def _fmt_time(seconds: Any) -> str:
    if not isinstance(seconds, (int, float)):
        return "—"
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes} min {secs:02d} s"


# (section title, left label, right label[, scenarios]): rendered when both runs cover a
# scenario; the optional list keeps only those scenarios.
COMPARISONS: list[tuple[str, ...]] = [
    (
        "With the optional api-anything source (New York, default mode)",
        "optimized-v2",
        "api-anything",
        "new-york-4-days",
    ),
    (
        "With the optional api-anything source (Senegal, default mode)",
        "optimized",
        "api-anything",
        "senegal-7-days",
    ),
    (
        "Optimized default after the connector and practicalities fix (New York)",
        "optimized",
        "optimized-v2",
    ),
    (
        "Optimized default (single session + plan-check) vs the original multi-agent baseline",
        "baseline-multi",
        "optimized",
    ),
    ("Optimized default vs the original single-agent baseline", "baseline-mono", "optimized"),
    (
        "Before / after the step 5 fixes (multi-agent, default layout)",
        "baseline-multi",
        "fixed-multi",
    ),
    ("Before / after the step 5 fixes (single agent)", "baseline-mono", "fixed-mono"),
    ("Single agent vs multi-agent orchestration, after the fixes", "fixed-mono", "fixed-multi"),
    (
        "Single agent vs multi-agent orchestration, before the fixes",
        "baseline-mono",
        "baseline-multi",
    ),
]


def _sum(rows: list[dict[str, Any]], key: str) -> float:
    return sum(float(r[key]) for r in rows if isinstance(r.get(key), (int, float)))


def render_comparison(
    view: dict[str, Any], title: str, left: str, right: str, *only: str
) -> list[str]:
    if left not in view or right not in view:
        return []
    shared = sorted(set(view[left]) & set(view[right]) & (set(only) or set(view[left])))
    if not shared:
        return []
    lines = [
        f"## {title}",
        "",
        f"`{left}` against `{right}`: same briefs, same model, one run each.",
        "",
    ]
    roles = [
        ("working", "Working scenarios"),
        ("control", "Held-out controls (never read during the fixes)"),
    ]
    for role, heading in roles:
        ids = [s for s in shared if view[left][s].get("role", "working") == role]
        if not ids:
            continue
        lines += _comparison_tables(view, heading, left, right, ids)
    return lines


def _comparison_tables(
    view: dict[str, Any], heading: str, left: str, right: str, shared: list[str]
) -> list[str]:
    lines = [
        f"### {heading}",
        "",
        f"| Scenario | Score {left} | Score {right} | Tokens {left} | Tokens {right} "
        f"| Time {left} | Time {right} | Cost {left} | Cost {right} |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for scenario_id in shared:
        a, b = view[left][scenario_id], view[right][scenario_id]
        lines.append(
            f"| {scenario_id} | {_pct(a['passed'], a['total'])} | {_pct(b['passed'], b['total'])} "
            f"| {_fmt_int(a['tokens_total'])} | {_fmt_int(b['tokens_total'])} "
            f"| {_fmt_time(a['active_duration_s'])} | {_fmt_time(b['active_duration_s'])} "
            f"| {_fmt_cost(a['estimated_cost_usd'])} | {_fmt_cost(b['estimated_cost_usd'])} |"
        )
    rows_a = [view[left][s] for s in shared]
    rows_b = [view[right][s] for s in shared]
    lines.append(
        f"| **All** | **{_pct(int(_sum(rows_a, 'passed')), int(_sum(rows_a, 'total')))}** "
        f"| **{_pct(int(_sum(rows_b, 'passed')), int(_sum(rows_b, 'total')))}** "
        f"| **{_fmt_int(int(_sum(rows_a, 'tokens_total')))}** "
        f"| **{_fmt_int(int(_sum(rows_b, 'tokens_total')))}** "
        f"| **{_fmt_time(_sum(rows_a, 'active_duration_s'))}** "
        f"| **{_fmt_time(_sum(rows_b, 'active_duration_s'))}** "
        f"| **{_fmt_cost(_sum(rows_a, 'estimated_cost_usd'))}** "
        f"| **{_fmt_cost(_sum(rows_b, 'estimated_cost_usd'))}** |"
    )
    lines.append("")
    lines += ["Per criterion (checks passed / checks):", ""]
    lines += ["| Criterion | " + left + " | " + right + " |", "|---|---|---|"]
    for criterion in CRITERIA:
        totals = []
        for rows in (rows_a, rows_b):
            pairs = [r["by_criterion"][criterion] for r in rows if criterion in r["by_criterion"]]
            totals.append(
                f"{sum(p[0] for p in pairs)}/{sum(p[1] for p in pairs)}" if pairs else "—"
            )
        lines.append(f"| {criterion} | {totals[0]} | {totals[1]} |")
    lines.append("")
    return lines


def _fmt_cost(value: Any) -> str:
    return f"${value:.2f}" if isinstance(value, (int, float)) else "—"


def render_results(view: dict[str, Any]) -> str:
    lines = [
        "# Evaluation results",
        "",
        "Generated by `python -m evals.score_recorded --publish` from the plans recorded in",
        "`evals/recorded-outputs/`. Do not edit the tables by hand.",
        "",
    ]
    if RESULTS_HEADER.exists():
        lines += [RESULTS_HEADER.read_text(encoding="utf-8").strip(), ""]
    for title, left, right, *only in COMPARISONS:
        lines += render_comparison(view, title, left, right, *only)
    for label, scenarios in view.items():
        lines += [f"## Run `{label}`", ""]
        lines += [
            "| Scenario | Score | Tokens | Active time | Est. cost (API list price) "
            "| Sub-agents | Web searches |",
            "|---|---|---|---|---|---|---|",
        ]
        total_passed = total_checks = 0
        for scenario_id, row in scenarios.items():
            total_passed += row["passed"]
            total_checks += row["total"]
            cost = row["estimated_cost_usd"]
            lines.append(
                f"| {scenario_id} | {_pct(row['passed'], row['total'])} "
                f"| {_fmt_int(row['tokens_total'])} | {_fmt_time(row['active_duration_s'])} "
                f"| {'$' + format(cost, '.2f') if isinstance(cost, (int, float)) else '—'} "
                f"| {row['subagents_launched'] if row['subagents_launched'] is not None else '—'} "
                f"| {row['web_searches'] if row['web_searches'] is not None else '—'} |"
            )
        lines += [f"| **All** | **{_pct(total_passed, total_checks)}** | | | | | |", ""]
        lines += ["Per criterion (checks passed / checks):", ""]
        header = "| Scenario | " + " | ".join(CRITERIA) + " |"
        lines += [header, "|---" * (len(CRITERIA) + 1) + "|"]
        for scenario_id, row in scenarios.items():
            cells = []
            for criterion in CRITERIA:
                pair = row["by_criterion"].get(criterion)
                cells.append(f"{pair[0]}/{pair[1]}" if pair else "—")
            lines.append(f"| {scenario_id} | " + " | ".join(cells) + " |")
        lines.append("")
        failed = {s: r["failed_checks"] for s, r in scenarios.items() if r["failed_checks"]}
        if failed:
            lines += ["Failed checks:", ""]
            lines += [
                f"- `{s}`: {', '.join(f'`{c}`' for c in checks)}" for s, checks in failed.items()
            ]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Score recorded plans")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    view = published_view(collect())
    if args.publish:
        SCORES.write_text(json.dumps(view, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        RESULTS.write_text(render_results(view), encoding="utf-8")
    for label, scenarios in view.items():
        for scenario_id, row in scenarios.items():
            print(
                f"{label}/{scenario_id}: {row['passed']}/{row['total']} failed={row['failed_checks']}"
            )


if __name__ == "__main__":
    main()
