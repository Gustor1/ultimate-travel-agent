"""The plan template keeps the rules that fixed the failure causes measured in evals/.

Each rule answers a cause found by the output evals (see evals/results-notes.md); these
tests keep a later edit from silently dropping it.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = (ROOT / ".agents" / "shared" / "trip-output-template.md").read_text(encoding="utf-8")
EVIDENCE = (ROOT / ".agents" / "shared" / "evidence-policy.md").read_text(encoding="utf-8")


def test_every_amount_carries_its_own_status_and_date() -> None:
    assert "Every amount, in every section, carries its status on its own line" in TEMPLATE
    for label in (
        "(vérifié le JJ/MM/AAAA)",
        "(relevé le JJ/MM/AAAA)",
        "(estimation)",
        "(non coté)",
    ):
        assert label in TEMPLATE
    assert "does not date the lines below it" in TEMPLATE
    assert "each amount carries its own label and date" in EVIDENCE


def test_every_date_of_the_brief_gets_a_block_with_its_moves() -> None:
    assert "one block per calendar day of the brief" in TEMPLATE
    assert "travel days included" in TEMPLATE
    assert "never skip a date" in TEMPLATE
    assert "`Trajets :` line" in TEMPLATE


def test_budget_totals_come_from_the_deterministic_command() -> None:
    assert "ultimate-travel-agent budget-total" in TEMPLATE
    assert "never add up a total yourself" in TEMPLATE
    tools = (ROOT / ".agents" / "shared" / "deterministic-tools.md").read_text(encoding="utf-8")
    assert "`budget-total`" in tools
    skill = ROOT / ".agents" / "skills" / "budget-and-booking-checker" / "SKILL.md"
    assert "budget-total" in skill.read_text(encoding="utf-8")


def test_every_source_line_keeps_its_retrieval_date_through_synthesis() -> None:
    assert "(consulté le JJ/MM/AAAA)" in TEMPLATE
    assert "Every line carries its own date" in TEMPLATE
    orchestrator = ROOT / ".agents" / "skills" / "travel-orchestrator" / "SKILL.md"
    assert "retrieval date from the handoffs" in orchestrator.read_text(encoding="utf-8")


def test_flight_days_give_a_duration() -> None:
    assert "never `en vol` alone" in TEMPLATE


def test_the_draft_is_checked_before_hand_back() -> None:
    assert "ultimate-travel-agent plan-check --days" in TEMPLATE
    tools = (ROOT / ".agents" / "shared" / "deterministic-tools.md").read_text(encoding="utf-8")
    assert "`plan-check`" in tools
    orchestrator = ROOT / ".agents" / "skills" / "travel-orchestrator" / "SKILL.md"
    assert "Run `plan-check` on the draft" in orchestrator.read_text(encoding="utf-8")


def test_standard_plans_run_in_one_session() -> None:
    depth = (ROOT / ".agents" / "shared" / "planning-depth.md").read_text(encoding="utf-8")
    assert "`quick` and `standard` run in one session" in depth
    assert "Only `exhaustive` dispatches specialists as sub-agents" in depth
    orchestrator = ROOT / ".agents" / "skills" / "travel-orchestrator" / "SKILL.md"
    assert "launch sub-agents only in `exhaustive`" in orchestrator.read_text(encoding="utf-8")


def test_deferred_connectors_are_searched_before_web_fallback() -> None:
    depth = (ROOT / ".agents" / "shared" / "planning-depth.md").read_text(encoding="utf-8")
    assert "Connector tools are often deferred" in depth
    assert "must say which sources were tried" in depth


def test_local_practicalities_are_covered() -> None:
    assert "official page for fares and passes" in TEMPLATE
    assert "tipping and sales-tax customs" in TEMPLATE
