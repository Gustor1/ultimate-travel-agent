"""plan-check: the agent runs the grid's common checks on its own draft."""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
from pathlib import Path

from evals.run_output_evals import score_plan
from tests.test_output_scenarios import NEW_YORK, SENEGAL, build_plan
from ultimate_travel_agent.plan_checks import (
    PlanCheckRequest,
    check_plan,
    currency_pattern,
    run_plan_check,
)

ROOT = Path(__file__).resolve().parents[1]
RECORDED = ROOT / "evals" / "recorded-outputs"


def test_good_plan_passes_and_matches_the_grid_common_checks() -> None:
    plan = build_plan(SENEGAL)
    report = run_plan_check(
        PlanCheckRequest(plan=plan, days=7, start_date=dt.date(2027, 2, 13), budget_max=3600)
    )
    assert report.failures == []
    assert report.passed == report.total == 10


def test_findings_name_what_to_fix() -> None:
    plan = build_plan(SENEGAL).replace("(estimation) |\n| Sur place", "|\n| Sur place", 1)
    report = run_plan_check(PlanCheckRequest(plan=plan, days=7, budget_max=3600))
    assert [f.check_id for f in report.failures] == ["price-status"]
    assert "unlabeled" in report.failures[0].detail


def test_same_verdicts_as_the_grid_on_every_recorded_plan() -> None:
    """plan-check and the eval grid share one implementation of the common checks."""
    import yaml

    scenarios = {p.stem: p for p in (ROOT / "evals" / "output-scenarios").glob("*.yaml")}
    plans = sorted(RECORDED.glob("*/*/plan.md"))
    assert plans
    for plan_path in plans:
        scenario = scenarios[plan_path.parent.name]
        constraints = yaml.safe_load(scenario.read_text(encoding="utf-8"))["constraints"]
        text = plan_path.read_text(encoding="utf-8")
        mine = {
            r.check_id: r.passed
            for r in check_plan(
                text,
                days=int(constraints["days"]),
                start_date=constraints["start_date"],
                budget_max=float(constraints["budget_max"]),
                currency=constraints["currency"],
                budget_exclude_rows=constraints.get("budget_exclude_rows"),
                min_dated_sources=int(
                    yaml.safe_load(scenario.read_text(encoding="utf-8")).get("min_dated_sources", 3)
                ),
            )
        }
        grid = {r.check_id: r.passed for r in score_plan(scenario, text).results}
        assert all(grid[k] == v for k, v in mine.items()), plan_path


def test_currency_codes() -> None:
    assert currency_pattern("eur") == r"€|\bEUR\b|\beuros?\b"
    assert currency_pattern("NZD") == r"\bNZD\b"


def test_cli_reads_stdin_and_exits_1_on_findings() -> None:
    plan = build_plan(NEW_YORK)
    ok = subprocess.run(
        [sys.executable, "-m", "ultimate_travel_agent.cli", "plan-check", "--days", "4",
         "--cap", "5000"],
        input=plan.encode("utf-8"), capture_output=True, cwd=ROOT,
    )  # fmt: skip
    assert ok.returncode == 0, ok.stdout
    assert b"10/10 plan checks passed" in ok.stdout
    bad = subprocess.run(
        [sys.executable, "-m", "ultimate_travel_agent.cli", "plan-check", "--days", "5"],
        input=plan.encode("utf-8"), capture_output=True, cwd=ROOT,
    )  # fmt: skip
    assert bad.returncode == 1
    assert "[FIX] day-count" in bad.stdout.decode("utf-8")
