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
    for label in ("(vérifié le JJ/MM/AAAA)", "(relevé le JJ/MM/AAAA)", "(estimation)", "(non coté)"):
        assert label in TEMPLATE
    assert "does not date the lines below it" in TEMPLATE
    assert "each amount carries its own label and date" in EVIDENCE


def test_every_date_of_the_brief_gets_a_block_with_its_moves() -> None:
    assert "one block per calendar day of the brief" in TEMPLATE
    assert "travel days included" in TEMPLATE
    assert "never skip a date" in TEMPLATE
    assert "`Trajets :` line" in TEMPLATE
