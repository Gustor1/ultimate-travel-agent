"""Score a user-facing trip plan against a golden output scenario.

Usage:
    python -m evals.run_output_evals evals/output-scenarios/london-6-days.yaml plan.md
    python -m evals.run_output_evals evals/output-scenarios/china-15-days.yaml plan.md --json

The checks are deterministic text proxies for the skills' output contract. They catch
missing sections, forgotten entry requirements, unlabeled or undated prices, budget
tables that do not add up, impossible day sequences, and undated sources. They do not
judge whether the recommendations are good, and a passing plan still needs human review.

Rule types (one per check):

- ``all_of``: every regex must match.
- ``any_of``: at least one regex must match.
- ``none_of``: no regex may match.
- ``price_lines_labeled``: every line carrying a currency amount carries a status label;
  with ``dated: true`` a ``vérifié``/``relevé``-style label must also carry a date.
- ``day_count``: the day-by-day section covers days 1..N exactly (ranges such as
  ``Jours 3–5`` count).
- ``budget_arithmetic``: in the budget table, the running sum of item rows equals each
  ``Total`` row (ranges compared bound by bound).
- ``budget_within``: the high end of the item rows stays under the brief's cap.
- ``time_order``: inside each day block, clock times never go backwards unless the block
  says the day crosses midnight.
- ``each_day_matches``: every day block matches a regex (for example a travel time).
- ``dated_sources``: the sources section lists at least N entries carrying a date.

Any rule may add ``section: <heading regex>`` to look only inside that section.
Each check names a ``criterion``; the score is reported per criterion and overall.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from ultimate_travel_agent.plan_checks import (
    _CLOCK as _CLOCK,
)
from ultimate_travel_agent.plan_checks import (
    _DATED_DAY_MARKER as _DATED_DAY_MARKER,
)
from ultimate_travel_agent.plan_checks import (
    _DAY_MARKER as _DAY_MARKER,
)
from ultimate_travel_agent.plan_checks import (
    _EXCHANGE_RATE as _EXCHANGE_RATE,
)
from ultimate_travel_agent.plan_checks import (
    _MIDNIGHT as _MIDNIGHT,
)

# The generic checks live in the package so the agent can run them on its draft
# (``ultimate-travel-agent plan-check``); the grid adds scenario-specific checks on top.
from ultimate_travel_agent.plan_checks import (
    CRITERIA as CRITERIA,
)
from ultimate_travel_agent.plan_checks import (
    DATE_RE as DATE_RE,
)
from ultimate_travel_agent.plan_checks import (
    DATED_LABELS as DATED_LABELS,
)
from ultimate_travel_agent.plan_checks import (
    DEFAULT_PRICE_CURRENCY as DEFAULT_PRICE_CURRENCY,
)
from ultimate_travel_agent.plan_checks import (
    DEFAULT_PRICE_LABELS as DEFAULT_PRICE_LABELS,
)
from ultimate_travel_agent.plan_checks import (
    CheckResult as CheckResult,
)
from ultimate_travel_agent.plan_checks import (
    _check_price_lines as _check_price_lines,
)
from ultimate_travel_agent.plan_checks import (
    _dated_day_blocks as _dated_day_blocks,
)
from ultimate_travel_agent.plan_checks import (
    _run_check as _run_check,
)
from ultimate_travel_agent.plan_checks import (
    amount_in as amount_in,
)
from ultimate_travel_agent.plan_checks import (
    budget_rows as budget_rows,
)
from ultimate_travel_agent.plan_checks import (
    common_checks as common_checks,
)
from ultimate_travel_agent.plan_checks import (
    day_blocks as day_blocks,
)
from ultimate_travel_agent.plan_checks import (
    extract_section as extract_section,
)
from ultimate_travel_agent.plan_checks import (
    parse_number as parse_number,
)
from ultimate_travel_agent.plan_checks import (
    row_amount as row_amount,
)


@dataclass(frozen=True)
class ScenarioScore:
    scenario_id: str
    passed: int
    total: int
    by_criterion: dict[str, tuple[int, int]]
    results: list[CheckResult]

    @property
    def ratio(self) -> float:
        return self.passed / self.total if self.total else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "passed": self.passed,
            "total": self.total,
            "score": round(self.ratio, 4),
            "by_criterion": {k: list(v) for k, v in self.by_criterion.items()},
            "results": [asdict(r) for r in self.results],
        }


# --------------------------------------------------------------------------- loading


def load_scenario(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("checks"), list):
        raise ValueError("output scenario must contain a checks list")
    checks: list[dict[str, Any]] = list(raw["checks"])
    if raw.get("common_checks"):
        checks = common_checks(raw) + checks
    ids = [str(c["id"]) for c in checks]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"duplicate check ids: {sorted(duplicates)}")
    for check in checks:
        criterion = check.get("criterion", "country")
        if criterion not in CRITERIA:
            raise ValueError(f"check {check['id']} has unknown criterion {criterion!r}")
    raw["checks"] = checks
    return raw


# --------------------------------------------------------------------------- scoring


def evaluate_plan(scenario_path: Path, plan: str) -> list[CheckResult]:
    scenario = load_scenario(scenario_path)
    return [_run_check(check, plan) for check in scenario["checks"]]


def score_plan(scenario_path: Path, plan: str) -> ScenarioScore:
    scenario = load_scenario(scenario_path)
    results = [_run_check(check, plan) for check in scenario["checks"]]
    by_criterion: dict[str, tuple[int, int]] = {}
    for result in results:
        passed, total = by_criterion.get(result.criterion, (0, 0))
        by_criterion[result.criterion] = (passed + int(result.passed), total + 1)
    return ScenarioScore(
        scenario_id=str(scenario.get("id", scenario_path.stem)),
        passed=sum(r.passed for r in results),
        total=len(results),
        by_criterion=by_criterion,
        results=results,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Score a trip plan against an output scenario")
    parser.add_argument("scenario", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--json", action="store_true", help="print the score as JSON")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    score = score_plan(args.scenario, args.plan.read_text(encoding="utf-8"))
    if args.json:
        print(json.dumps(score.to_dict(), ensure_ascii=False, indent=2))
    else:
        for result in score.results:
            status = "OK" if result.passed else "FAIL"
            print(f"[{status}] {result.criterion}/{result.check_id}: {result.detail}")
        print(f"{score.passed}/{score.total} checks passed")
    if score.passed != score.total:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
