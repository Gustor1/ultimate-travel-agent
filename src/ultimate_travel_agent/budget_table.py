"""Deterministic budget table for the user-facing plan.

The output evals found plan totals computed by the model that did not match their own
rows (7300 stated for rows adding up to 7095). This module adds the rows, the reserve
and the cap check, and renders the table the plan template asks for, so no total is
ever written from mental arithmetic.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Lang = Literal["fr", "en"]

_LABELS: dict[Lang, dict[str, str]] = {
    "fr": {
        "item": "Poste",
        "amount": "Montant",
        "status": "Statut",
        "subtotal": "Sous-total",
        "reserve": "Réserve",
        "total": "Total",
        "computed": "calculé",
        "estimate": "estimation",
        "within": "Plafond de {cap} {cur} tenu : marge de {margin} {cur} au haut de la fourchette (estimation).",
        "over": "Plafond de {cap} {cur} dépassé de {excess} {cur} au haut de la fourchette (estimation).",
        "over_low": "Plafond de {cap} {cur} dépassé même au bas de la fourchette ({excess} {cur}, estimation).",
    },
    "en": {
        "item": "Item",
        "amount": "Amount",
        "status": "Status",
        "subtotal": "Subtotal",
        "reserve": "Reserve",
        "total": "Total",
        "computed": "computed",
        "estimate": "estimate",
        "within": "Cap of {cap} {cur} kept: {margin} {cur} left at the high end of the range (estimate).",
        "over": "Cap of {cap} {cur} exceeded by {excess} {cur} at the high end of the range (estimate).",
        "over_low": "Cap of {cap} {cur} exceeded even at the low end ({excess} {cur}, estimate).",
    },
}


class BudgetLine(BaseModel):
    """One budget category: a single amount or a low–high range, with its status."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    low: Decimal = Field(ge=0)
    high: Decimal | None = Field(default=None, ge=0)
    status: str = Field(
        min_length=1,
        description="`vérifié le <date>`, `relevé le <date>`, `estimation` or `non coté`",
    )

    @model_validator(mode="after")
    def ordered_range(self) -> BudgetLine:
        if self.high is not None and self.high < self.low:
            raise ValueError(f"{self.label}: high end is below low end")
        return self

    @property
    def upper(self) -> Decimal:
        return self.high if self.high is not None else self.low


class BudgetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str = Field(min_length=1, max_length=8)
    lines: list[BudgetLine] = Field(min_length=1)
    reserve_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    cap: Decimal | None = Field(default=None, gt=0)
    lang: Lang = "fr"


class BudgetSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str
    lines: list[BudgetLine]
    subtotal_low: Decimal
    subtotal_high: Decimal
    reserve_percent: Decimal
    reserve_low: Decimal
    reserve_high: Decimal
    total_low: Decimal
    total_high: Decimal
    cap: Decimal | None
    within_cap: bool | None
    cap_margin_at_high_end: Decimal | None
    markdown: str


def _round(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_amount(value: Decimal) -> str:
    """``1800`` -> ``1 800``; cents kept only when present (``8,60``)."""
    value = _round(value)
    whole = int(value)
    cents = int((value - whole) * 100)
    text = f"{whole:,}".replace(",", " ")
    return f"{text},{cents:02d}" if cents else text


def _range(low: Decimal, high: Decimal) -> str:
    if _round(low) == _round(high):
        return format_amount(low)
    return f"{format_amount(low)} – {format_amount(high)}"


def _cell(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("|", "/")).strip()


def build_budget_table(request: BudgetRequest) -> BudgetSummary:
    labels = _LABELS[request.lang]
    subtotal_low = sum((line.low for line in request.lines), Decimal("0"))
    subtotal_high = sum((line.upper for line in request.lines), Decimal("0"))
    share = request.reserve_percent / Decimal("100")
    reserve_low = _round(subtotal_low * share)
    reserve_high = _round(subtotal_high * share)
    total_low = subtotal_low + reserve_low
    total_high = subtotal_high + reserve_high

    cur = request.currency
    rows = [
        f"| {labels['item']} | {labels['amount']} ({cur}) | {labels['status']} |",
        "|---|---|---|",
    ]
    rows += [
        f"| {_cell(line.label)} | {_range(line.low, line.upper)} | {_cell(line.status)} |"
        for line in request.lines
    ]
    if request.reserve_percent:
        rows.append(
            f"| **{labels['subtotal']}** | **{_range(subtotal_low, subtotal_high)}** "
            f"| {labels['computed']} |"
        )
        percent = format_amount(request.reserve_percent)
        rows.append(
            f"| {labels['reserve']} ({percent} %) | {_range(reserve_low, reserve_high)} "
            f"| {labels['estimate']} |"
        )
    rows.append(
        f"| **{labels['total']}** | **{_range(total_low, total_high)}** | {labels['computed']} |"
    )

    within: bool | None = None
    margin: Decimal | None = None
    if request.cap is not None:
        margin = request.cap - total_high
        within = margin >= 0
        if within:
            verdict = labels["within"].format(
                cap=format_amount(request.cap), cur=cur, margin=format_amount(margin)
            )
        elif total_low > request.cap:
            verdict = labels["over_low"].format(
                cap=format_amount(request.cap),
                cur=cur,
                excess=format_amount(total_low - request.cap),
            )
        else:
            verdict = labels["over"].format(
                cap=format_amount(request.cap), cur=cur, excess=format_amount(-margin)
            )
        rows += ["", verdict]

    return BudgetSummary(
        currency=cur,
        lines=request.lines,
        subtotal_low=subtotal_low,
        subtotal_high=subtotal_high,
        reserve_percent=request.reserve_percent,
        reserve_low=reserve_low,
        reserve_high=reserve_high,
        total_low=total_low,
        total_high=total_high,
        cap=request.cap,
        within_cap=within,
        cap_margin_at_high_end=margin,
        markdown="\n".join(rows) + "\n",
    )


_AMOUNT = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(?:[-–]\s*(\d+(?:[.,]\d+)?))?\s*$")


def parse_line_spec(spec: str) -> BudgetLine:
    """``"Vols A/R|1800-2400|relevé le 06/12/2026"`` -> :class:`BudgetLine`."""
    parts = [part.strip() for part in spec.split("|")]
    if len(parts) != 3:
        raise ValueError(f"expected 'label|amount or low-high|status', got {spec!r}")
    label, amount, status = parts
    match = _AMOUNT.match(amount.replace(" ", ""))
    if not match:
        raise ValueError(f"{label}: amount must be a number or low-high range, got {amount!r}")
    low = Decimal(match.group(1).replace(",", "."))
    high = Decimal(match.group(2).replace(",", ".")) if match.group(2) else None
    return BudgetLine(label=label, low=low, high=high, status=status)
