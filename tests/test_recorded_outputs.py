"""Non-regression on recorded agent plans. No LLM call: plans were recorded beforehand
(``evals/ingest_app_run.py``) and are only re-graded here."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.ingest_app_run import _HOME_PATH, _LOCAL_PATH, personal_data_findings
from evals.score_recorded import OUTPUTS, SCORES, collect

PUBLISHED = json.loads(SCORES.read_text(encoding="utf-8")) if SCORES.exists() else {}
CASES = [(label, sid) for label, rows in PUBLISHED.items() for sid in rows]


@pytest.fixture(scope="module")
def current() -> dict[str, dict[str, dict[str, object]]]:
    return collect()


@pytest.mark.parametrize(("label", "scenario_id"), CASES, ids=lambda v: str(v))
def test_recorded_plan_does_not_score_below_published(
    current: dict[str, dict[str, dict[str, object]]], label: str, scenario_id: str
) -> None:
    published = PUBLISHED[label][scenario_id]
    record = current[label][scenario_id]
    score = record["score"]
    assert isinstance(score, dict)
    assert score["passed"] >= published["passed"], (
        f"{label}/{scenario_id} fell from {published['passed']} to {score['passed']}"
    )
    for criterion, (passed, _total) in published["by_criterion"].items():
        assert score["by_criterion"][criterion][0] >= passed, criterion


def test_every_recorded_plan_is_published() -> None:
    recorded = {
        (p.parent.parent.name, p.parent.name)
        for p in OUTPUTS.glob("*/*/plan.md")
        if not p.parent.parent.name.startswith(".")
    }
    assert recorded <= set(CASES), "run `python -m evals.score_recorded --publish`"


@pytest.mark.parametrize("plan", sorted(OUTPUTS.glob("*/*/plan.md")), ids=lambda p: str(p.parent))
def test_recorded_outputs_hold_no_personal_data(plan: Path) -> None:
    files = [plan, plan.with_name("handoffs.json"), plan.with_name("meta.json")]
    for path in files:
        if path.exists():
            text = path.read_text(encoding="utf-8")
            assert not _LOCAL_PATH.search(text) and not _HOME_PATH.search(text), path
            assert not any("email" in f for f in personal_data_findings(text)), path
