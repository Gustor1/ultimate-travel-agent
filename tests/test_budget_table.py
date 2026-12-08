"""budget-total: deterministic budget rows, reserve and cap check (output evals cause 3)."""

from __future__ import annotations

import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from evals.run_output_evals import score_plan
from ultimate_travel_agent.budget_table import (
    BudgetLine,
    BudgetRequest,
    build_budget_table,
    format_amount,
    parse_line_spec,
)

ROOT = Path(__file__).resolve().parents[1]


def _request(**overrides: object) -> BudgetRequest:
    data: dict[str, object] = {
        "currency": "EUR",
        "lines": [
            BudgetLine(
                label="Vols",
                low=Decimal("1800"),
                high=Decimal("2400"),
                status="relevé le 06/12/2026",
            ),
            BudgetLine(label="Hôtels", low=Decimal("350"), status="estimation"),
            BudgetLine(label="Métro", low=Decimal("8.6"), status="estimation"),
        ],
        "reserve_percent": Decimal("10"),
        "cap": Decimal("4400"),
    }
    data.update(overrides)
    return BudgetRequest.model_validate(data)


def test_rows_reserve_and_total_add_up() -> None:
    result = build_budget_table(_request())
    assert result.subtotal_low == Decimal("2158.6")
    assert result.subtotal_high == Decimal("2758.6")
    assert result.reserve_low == Decimal("215.86")
    assert result.total_high == Decimal("3034.46")
    assert result.within_cap is True
    assert "| **Total** | **2 374,46 – 3 034,46** | calculé |" in result.markdown
    assert "| Réserve (10 %) | 215,86 – 275,86 | estimation |" in result.markdown


def test_cap_exceeded_at_high_end_is_said() -> None:
    result = build_budget_table(_request(cap=Decimal("2800")))
    assert result.within_cap is False
    assert "dépassé de 234,46 EUR au haut de la fourchette" in result.markdown


def test_cap_exceeded_even_at_low_end() -> None:
    result = build_budget_table(_request(cap=Decimal("2000"), lang="en"))
    assert "exceeded even at the low end (374,46 EUR, estimate)" in result.markdown


def test_no_reserve_means_no_subtotal_row() -> None:
    result = build_budget_table(_request(reserve_percent=Decimal("0"), cap=None))
    assert "Sous-total" not in result.markdown
    assert result.within_cap is None


def test_inverted_range_is_rejected() -> None:
    with pytest.raises(ValueError):
        BudgetLine(label="Vols", low=Decimal("2"), high=Decimal("1"), status="estimation")


@pytest.mark.parametrize(
    ("spec", "low", "high"),
    [
        ("Vols|1800-2400|relevé le 06/12/2026", "1800", "2400"),
        ("Taxe|16|estimation", "16", None),
        ("Métro|8,60|estimation", "8.60", None),
        ("Vols|1 800 – 2 400|estimation", "1800", "2400"),
    ],
)
def test_line_specs(spec: str, low: str, high: str | None) -> None:
    line = parse_line_spec(spec)
    assert line.low == Decimal(low)
    assert line.high == (Decimal(high) if high else None)


@pytest.mark.parametrize("spec", ["Vols|1800", "Vols|beaucoup|estimation"])
def test_bad_line_specs(spec: str) -> None:
    with pytest.raises(ValueError):
        parse_line_spec(spec)


def test_format_amount() -> None:
    assert format_amount(Decimal("12000")) == "12 000"
    assert format_amount(Decimal("8.6")) == "8,60"


def test_rendered_table_passes_the_grid_arithmetic() -> None:
    """The table the command prints is read the same way by the output evals."""
    from tests.test_output_scenarios import SENEGAL, build_plan

    plan = build_plan(SENEGAL)
    start = plan.index("## Budget")
    end = plan.index("## Avant de partir")
    table = build_budget_table(
        BudgetRequest(
            currency="EUR",
            lines=[
                parse_line_spec("Vols A/R|900-1260|relevé le 01/12/2026"),
                parse_line_spec("Hébergement|1080|estimation"),
                parse_line_spec("Sur place|720|estimation"),
            ],
            reserve_percent=Decimal("10"),
            cap=Decimal("3600"),
        )
    ).markdown
    plan = plan[:start] + "## Budget\n" + table + "\n" + plan[end:]
    failed = {r.check_id for r in score_plan(SENEGAL, plan).results if not r.passed}
    assert "budget-arithmetic" not in failed
    assert "budget-within-cap" not in failed


def test_cli_prints_the_table() -> None:
    completed = subprocess.run(
        [
            sys.executable, "-m", "ultimate_travel_agent.cli", "budget-total",
            "--currency", "EUR", "--cap", "600",
            "--line", "Logement|185-196|relevé le 06/12/2026",
            "--line", "Repas|200|estimation",
        ],
        capture_output=True, check=True, cwd=ROOT,
    )  # fmt: skip
    out = completed.stdout.decode("utf-8")
    assert "| **Total** | **385 – 396** | calculé |" in out
    assert "marge de 204 EUR" in out


def test_cli_rejects_a_bad_line() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "ultimate_travel_agent.cli", "budget-total", "--currency", "EUR",
         "--line", "Vols|x|estimation"],
        capture_output=True, cwd=ROOT,
    )  # fmt: skip
    assert completed.returncode == 2
