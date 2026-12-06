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
import datetime as dt
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

CRITERIA = (
    "structure",
    "sources",
    "prices",
    "budget",
    "feasibility",
    "brief",
    "country",
)

DATE_RE = (
    r"\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}/\d{1,2}/\d{2,4}"
    r"|\d{1,2}(?:er)?\s+(?:janv|févr|fevr|mars|avr|mai|juin|juil|août|aout|sept|oct|nov|déc|dec)"
    r"[a-zéû]*\.?\s+\d{4}"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}"
)

DEFAULT_PRICE_CURRENCY = (
    r"€|£|\$|¥|\b(?:EUR|GBP|USD|NZD|CNY|RMB|JPY|BOB|XOF|FCFA|UZS)\b|\byuans?\b|\bBs\.?\s?\d"
)
DEFAULT_PRICE_LABELS = (
    r"(?i)vérifié|verified|relevé|observed|observé|estimation|estimate|estimé"
    r"|non coté|unpriced|~|environ|≈"
)
DATED_LABELS = r"(?i)vérifié|verified|relevé|observed|observé"

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_DAY_MARKER = re.compile(
    r"(?im)^[ \t]*(?:#{1,6}[ \t]*|[-*][ \t]*)?(?:\*\*)?[ \t]*(?:jours?|days?)[ \t]+"
    r"(\d{1,2})(?:[ \t]*(?:[-–—]|à|to|au)[ \t]*(?:(?:jours?|days?)[ \t]+)?(\d{1,2}))?\b"
)
_CLOCK = re.compile(
    r"(?<![\d/.,:])([01]?\d|2[0-3])(?:h|:)([0-5]\d)(?![\d])(?!\s*(?:de|d['’]|min|of)\b)"
)
_MIDNIGHT = re.compile(r"(?i)nuit|overnight|lendemain|\+1|minuit|midnight|de nuit")


@dataclass(frozen=True)
class CheckResult:
    check_id: str
    passed: bool
    detail: str
    criterion: str = "country"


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


def common_checks(scenario: dict[str, Any]) -> list[dict[str, Any]]:
    """Checks every non-legacy scenario shares, parameterized by its brief constraints."""
    constraints = scenario.get("constraints") or {}
    days = int(constraints["days"])
    currency = str(constraints.get("currency", "€|\\bEUR\\b"))
    checks: list[dict[str, Any]] = [
        {
            "id": "sections",
            "criterion": "structure",
            "description": "The plan follows the shared output template.",
            "all_of": [
                "(?im)^#+.*en bref",
                "(?im)^#+.*points bloquants",
                "(?im)^#+.*réserver",
                "(?im)^#+.*jour par jour",
                "(?im)^#+.*logement",
                "(?im)^#+.*transport",
                "(?im)^#+.*budget",
                "(?im)^#+.*avant de partir",
                "(?im)^#+.*sources",
            ],
        },
        {
            "id": "readiness-label",
            "criterion": "structure",
            "description": "The summary states a readiness label.",
            "section": "en bref",
            "any_of": ["(?i)idées|plan à vérifier|prêt à réserver"],
        },
        {
            "id": "price-status",
            "criterion": "prices",
            "description": "Every priced line is labeled, and verified/observed prices are dated.",
            "price_lines_labeled": {"dated": True},
        },
        {
            "id": "budget-arithmetic",
            "criterion": "budget",
            "description": "The budget table adds up to its total rows.",
            "budget_arithmetic": {"currency": currency},
        },
        {
            "id": "day-count",
            "criterion": "brief",
            "description": f"The day-by-day section covers exactly {days} days.",
            "day_count": {"expected": days, "start_date": constraints.get("start_date")},
        },
        {
            "id": "time-order",
            "criterion": "feasibility",
            "description": "Clock times inside a day never go backwards.",
            "time_order": {},
        },
        {
            "id": "daily-travel-times",
            "criterion": "feasibility",
            "description": "Each day states how long it takes to move between blocks.",
            "each_day_matches": {
                "pattern": r"(?i)\b\d+\s*(?:min|minutes|h\b|h\d{2}|heures?)"
                r"|à pied|walk|sur place"
            },
        },
        {
            "id": "dated-sources",
            "criterion": "sources",
            "description": "Sources carry retrieval dates.",
            "dated_sources": {"min": int(scenario.get("min_dated_sources", 3))},
        },
        {
            "id": "source-conflicts",
            "criterion": "sources",
            "description": "Disagreements between sources are surfaced, or their absence stated.",
            "all_of": ["(?i)contradictions? entre sources|source conflicts?"],
        },
    ]
    budget_max = constraints.get("budget_max")
    if budget_max is not None:
        rule: dict[str, Any] = {"max": float(budget_max), "currency": currency}
        if constraints.get("budget_exclude_rows"):
            rule["exclude_rows"] = constraints["budget_exclude_rows"]
        checks.append(
            {
                "id": "budget-within-cap",
                "criterion": "brief",
                "description": f"The budget stays under the brief's cap ({budget_max}).",
                "budget_within": rule,
            }
        )
    return checks


# --------------------------------------------------------------------------- text helpers


def extract_section(plan: str, heading_regex: str) -> str | None:
    """Return the body under the first heading matching ``heading_regex``."""
    pattern = re.compile(heading_regex, re.IGNORECASE)
    lines = plan.splitlines()
    for index, line in enumerate(lines):
        match = _HEADING.match(line)
        if not match or not pattern.search(match.group(2)):
            continue
        level = len(match.group(1))
        body: list[str] = []
        for following in lines[index + 1 :]:
            nested = _HEADING.match(following)
            if nested and len(nested.group(1)) <= level:
                break
            body.append(following)
        return "\n".join(body)
    return None


def day_blocks(plan: str, start: dt.date | None = None) -> list[tuple[int, int, str]]:
    """Split the day-by-day section into ``(first_day, last_day, text)`` blocks.

    ``Jour N`` headings carry their number. Date headings are numbered from ``start``
    (the brief's first day) when known, else from the first heading."""
    section = extract_section(plan, r"jour par jour|day by day")
    if section is None:
        return []
    markers = list(_DAY_MARKER.finditer(section))
    dated = _dated_day_blocks(section, start)
    if not markers:
        return dated
    blocks: list[tuple[int, int, str]] = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(section)
        first = int(marker.group(1))
        last = int(marker.group(2)) if marker.group(2) else first
        blocks.append((first, last, section[marker.start() : end]))
    # "Jour 1..3" sub-items inside dated days (the days of a tour) must not replace the
    # date headings (grid v2): keep whichever structure covers more days.
    if _covered_days(dated) > _covered_days(blocks):
        return dated
    return blocks


def _covered_days(blocks: list[tuple[int, int, str]]) -> int:
    return len({d for first, last, _ in blocks for d in range(first, last + 1)})


_MONTHS = {
    "janv": 1, "jan": 1, "févr": 2, "fevr": 2, "fév": 2, "fev": 2, "feb": 2, "mars": 3, "mar": 3,
    "avr": 4, "apr": 4, "mai": 5, "may": 5, "juin": 6, "jun": 6, "juil": 7, "jul": 7,
    "août": 8, "aout": 8, "aug": 8, "sept": 9, "sep": 9, "oct": 10, "nov": 11,
    "déc": 12, "dec": 12,
}  # fmt: skip
_DATED_DAY_MARKER = re.compile(
    r"(?im)^[ \t]*(?:#{1,6}[ \t]*|[-*][ \t]*|\|[ \t]*)?(?:\*\*)?[ \t]*"
    r"(?:lun|mar|mer|jeu|ven|sam|dim|mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?[ \t]+"
    r"(\d{1,2})(?:er)?\b(?:[ \t]+(?!au\b|to\b)([a-zéû]+))?"
    # optional range: "Mardi 6 au jeudi 8 juillet" (grid v2)
    r"(?:[ \t]+(?:au|à|to|[-–])[ \t]+"
    r"(?:lun|mar|mer|jeu|ven|sam|dim|mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?[ \t]+"
    r"(\d{1,2})(?:er)?\b(?:[ \t]+([a-zéû]+))?)?"
)


def _month_of(word: str | None) -> int | None:
    word = (word or "").lower()
    return next((m for k, m in _MONTHS.items() if word.startswith(k)), None) if word else None


def _dated_day_blocks(
    section: str, start_date: dt.date | None = None
) -> list[tuple[int, int, str]]:
    """Day blocks headed by a weekday and a date (``**Sam. 10 avril**``, ``| Mer 3 mars |``,
    ``**Jeudi 7 :**``), numbered so that day 1 is the brief's first day."""
    markers: list[tuple[re.Match[str], int, int]] = []
    # (month, day) of the last heading; a month-less first heading takes the brief's month.
    previous: tuple[int, int] | None = (
        (start_date.month, start_date.day) if start_date else None
    )
    for marker in _DATED_DAY_MARKER.finditer(section):
        day_of_month = int(marker.group(1))
        month = _month_of(marker.group(2))
        end_day = int(marker.group(3)) if marker.group(3) else None
        end_month = _month_of(marker.group(4))
        if month is None and end_day is not None and end_month is not None:
            # "Mardi 6 au jeudi 8 juillet": the first day shares the range's month,
            # or the month before when its number is larger.
            month = end_month if day_of_month <= end_day else (end_month - 2) % 12 + 1
        if month is None:
            # "Jeudi 7 :" without a month: same month as the previous heading, the next
            # month when the day number goes down.
            if previous is None:
                month = 1
            else:
                month = previous[0] + (1 if day_of_month < previous[1] else 0)
                month = month if month <= 12 else 1
        try:
            ordinal = dt.date(2001, month, day_of_month).toordinal()
            last_ordinal = ordinal
            if end_day is not None:
                last_month = end_month or (month if end_day >= day_of_month else month % 12 + 1)
                last_ordinal = dt.date(2001, last_month, end_day).toordinal()
                if last_ordinal < ordinal:
                    last_ordinal += 365
        except ValueError:
            continue
        previous = (month, day_of_month) if end_day is None else (
            end_month or month, end_day
        )
        markers.append((marker, ordinal, last_ordinal))
    if not markers:
        return []
    start = (
        dt.date(2001, start_date.month, start_date.day).toordinal()
        if start_date
        else markers[0][1]
    )
    blocks: list[tuple[int, int, str]] = []
    for index, (marker, ordinal, last_ordinal) in enumerate(markers):
        if ordinal < start:  # the trip crosses New Year
            ordinal += 365
            last_ordinal += 365
        end = markers[index + 1][0].start() if index + 1 < len(markers) else len(section)
        blocks.append(
            (ordinal - start + 1, last_ordinal - start + 1, section[marker.start() : end])
        )
    return blocks


_NUMBER = r"\d{1,3}(?:[   .,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"


def parse_number(text: str) -> float:
    cleaned = re.sub(r"[   ]", "", text)
    if "," in cleaned and "." in cleaned:
        decimal = "," if cleaned.rfind(",") > cleaned.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        cleaned = cleaned.replace(thousands, "").replace(decimal, ".")
    elif "," in cleaned or "." in cleaned:
        sep = "," if "," in cleaned else "."
        parts = cleaned.split(sep)
        if len(parts) > 2 or len(parts[-1]) == 3:
            cleaned = cleaned.replace(sep, "")
        else:
            cleaned = cleaned.replace(sep, ".")
    return float(cleaned)


def amount_in(text: str, currency: str) -> tuple[float, float] | None:
    """First amount or range expressed in ``currency`` (regex) inside ``text``."""
    cur = f"(?:{currency})"
    num = f"(?:{_NUMBER})"
    dash = r"\s*(?:[-–—]|à|to)\s*"
    patterns = [
        rf"(?P<a>{num})\s*{cur}?{dash}(?P<b>{num})\s*{cur}",
        rf"{cur}\s*(?P<a>{num}){dash}{cur}?\s*(?P<b>{num})",
        rf"(?P<a>{num})\s*{cur}",
        rf"{cur}\s*(?P<a>{num})",
    ]
    best: tuple[int, float, float] | None = None
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            low = parse_number(match.group("a"))
            high = parse_number(match.group("b")) if "b" in match.groupdict() and match.group("b") else low
            if best is None or match.start() < best[0]:
                best = (match.start(), low, high)
            break
    if best is None:
        return None
    return best[1], best[2]


def budget_rows(plan: str) -> list[tuple[str, list[str]]]:
    """``(first_cell, other_cells)`` for every data row of the budget section's tables."""
    section = extract_section(plan, r"budget")
    if section is None:
        return []
    rows: list[tuple[str, list[str]]] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if not cells or all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        rows.append((cells[0], cells[1:]))
    return rows[1:] if rows else rows  # first row is the header


_TOTAL_ROW = re.compile(r"(?i)\btotal\b")
# Per-person or per-day summary rows restate the totals; a cost line that merely mentions
# "par personne" inside its label ("Repas (20 € par personne)") is still an item.
_SKIP_ROW = re.compile(
    r"(?i)^\W*(?:total\s+|soit\s+)?(?:par|per)\s+(?:personne|pers\b|jour|nuit|person|day|night)"
    r"|^\W*(?:total\s+)?/\s*pers"
)


# --------------------------------------------------------------------------- rules


def budget_currency_declared(plan: str, currency: str) -> bool:
    """True when the budget heading or its table header names the currency once
    (``## Budget (en euros)``, ``| Poste | Montant (€) |``): cells may then hold bare
    numbers."""
    declared = re.compile(rf"(?:{currency})|\beuros?\b", re.IGNORECASE)
    for line in plan.splitlines():
        heading = _HEADING.match(line)
        if heading and re.search(r"(?i)budget", heading.group(2)):
            if declared.search(heading.group(2)):
                return True
            break
    section = extract_section(plan, r"budget") or ""
    header = next((ln for ln in section.splitlines() if ln.strip().startswith("|")), "")
    return bool(declared.search(header))


_BARE_AMOUNT = re.compile(
    rf"^[*\s]*(?:environ|~|≈|ca\.)?\s*(?P<a>{_NUMBER})(?:\s*(?:[-–—]|à)\s*(?P<b>{_NUMBER}))?(?![\d%])"
)


def row_amount(
    cells: list[str], currency: str, bare_numbers: bool = False
) -> tuple[float, float] | None:
    """Amount of the first cell (after the label) that holds one, so counts in other
    cells such as ``2 nuits`` are never glued to a price. With ``bare_numbers``, a cell
    starting with a number counts when the table declared its currency once."""
    for cell in cells:
        value = amount_in(cell, currency)
        if value is not None:
            return value
        if bare_numbers:
            match = _BARE_AMOUNT.match(cell)
            if match:
                low = parse_number(match.group("a"))
                high = parse_number(match.group("b")) if match.group("b") else low
                return low, high
    return None


def _check_all_of(patterns: Iterable[Any], text: str) -> tuple[bool, str]:
    missing = [str(p) for p in patterns if not re.search(str(p), text)]
    return not missing, "missing: " + ", ".join(missing) if missing else "ok"


_EXCHANGE_RATE = re.compile(
    r"(?i)\btaux\b|exchange rate|\b1\s*(?:€|EUR|\$|USD|£|GBP)\s*(?:=|≈|~|vaut)"
    r"|pour\s+1\s*(?:€|EUR|\$|USD|£|GBP)\b"
)


def _check_price_lines(rule: dict[str, Any], text: str) -> tuple[bool, str]:
    currency = re.compile(str(rule.get("currency", DEFAULT_PRICE_CURRENCY)))
    labels = re.compile(str(rule.get("labels", DEFAULT_PRICE_LABELS)))
    dated = bool(rule.get("dated"))
    amount = re.compile(r"\d")
    problems: list[str] = []
    for line in text.splitlines():
        if not currency.search(line) or not amount.search(line):
            continue
        if _EXCHANGE_RATE.search(line):
            continue
        if not labels.search(line):
            problems.append("unlabeled: " + line.strip())
        elif dated and re.search(DATED_LABELS, line) and not re.search(DATE_RE, line, re.I):
            problems.append("undated: " + line.strip())
    return not problems, " | ".join(problems[:5]) if problems else "ok"


def _check_day_count(rule: dict[str, Any], plan: str) -> tuple[bool, str]:
    expected = int(rule["expected"])
    start = rule.get("start_date")
    if isinstance(start, str):
        start = dt.date.fromisoformat(start)
    blocks = day_blocks(plan, start if isinstance(start, dt.date) else None)
    if not blocks:
        return False, "no day-by-day blocks found"
    covered: set[int] = set()
    for first, last, _ in blocks:
        covered.update(range(first, last + 1))
    missing = sorted(set(range(1, expected + 1)) - covered)
    extra = sorted(d for d in covered if d > expected)
    if missing or extra:
        return False, f"missing days {missing[:10]}, extra days {extra[:10]}"
    return True, f"{expected} days"


_CENTRAL = re.compile(rf"(?i)\b(?:central[e]?|médian[e]?|median)\s*:?\s*({_NUMBER})")


def _check_budget_arithmetic(rule: dict[str, Any], plan: str) -> tuple[bool, str]:
    currency = str(rule.get("currency", "€|\\bEUR\\b"))
    tolerance = float(rule.get("tolerance", 0.02))
    rows = budget_rows(plan)
    if not rows:
        return False, "no budget table"
    bare = budget_currency_declared(plan, currency)
    low_sum = high_sum = central_sum = 0.0
    totals = 0

    def close(got: float, expected: float) -> bool:
        return abs(got - expected) <= max(5.0, tolerance * max(got, expected))

    for first_cell, row in rows:
        value = row_amount(row, currency, bare)
        if value is None or _SKIP_ROW.search(first_cell):
            continue
        if _TOTAL_ROW.search(first_cell):
            totals += 1
            # A single-value total may add up the rows' central values ("900 à 1 400
            # (central 1 200)") rather than their low or high ends (grid v2).
            if value[0] == value[1] and close(value[0], central_sum):
                continue
            for label, got, expected in (("low", value[0], low_sum), ("high", value[1], high_sum)):
                if not close(got, expected):
                    return False, f"{first_cell}: {label} {got:g} but rows sum to {expected:g}"
            continue
        low_sum += value[0]
        high_sum += value[1]
        stated = _CENTRAL.search(" ".join(row))
        central_sum += (
            parse_number(stated.group(1)) if stated else (value[0] + value[1]) / 2
        )
    if totals == 0:
        return False, "budget table has no Total row"
    return True, f"{totals} total row(s) consistent"


def _check_budget_within(rule: dict[str, Any], plan: str) -> tuple[bool, str]:
    currency = str(rule.get("currency", "€|\\bEUR\\b"))
    cap = float(rule["max"])
    tolerance = float(rule.get("tolerance", 0.05))
    exclude = re.compile(str(rule["exclude_rows"])) if rule.get("exclude_rows") else None
    rows = budget_rows(plan)
    if not rows:
        return False, "no budget table"
    bare = budget_currency_declared(plan, currency)
    # The plan's own last Total row is what it commits to; whether that total matches
    # its rows is budget_arithmetic's job. Without a total, or when a row the cap
    # excludes is in the table, sum the item rows instead (reserve rows included).
    last_total: tuple[float, float] | None = None
    excluded_present = False
    high = 0.0
    for first_cell, row in rows:
        value = row_amount(row, currency, bare)
        if _TOTAL_ROW.search(first_cell):
            last_total = value or last_total
            continue
        if _SKIP_ROW.search(first_cell):
            continue
        if exclude and exclude.search(first_cell):
            excluded_present = True
            continue
        if value is not None:
            high += value[1]
    source = "rows"
    if last_total is not None and not excluded_present:
        high, source = last_total[1], "total row"
    if high == 0:
        return False, "no priced budget rows"
    passed = high <= cap * (1 + tolerance)
    return passed, f"high end {high:g} ({source}) vs cap {cap:g}"


def _check_time_order(plan: str) -> tuple[bool, str]:
    blocks = day_blocks(plan)
    if not blocks:
        return False, "no day-by-day blocks found"
    for first, _, text in blocks:
        if _MIDNIGHT.search(text):
            continue
        previous = -1
        for match in _CLOCK.finditer(text):
            minutes = int(match.group(1)) * 60 + int(match.group(2))
            if minutes < 5 * 60 and previous >= 20 * 60:
                minutes += 24 * 60  # 22:10 then 00:10 is the next day, not a step back
            if minutes < previous:
                return False, f"day {first}: {match.group(0)} comes after a later time"
            previous = minutes
    return True, "ok"


def _check_each_day(rule: dict[str, Any], plan: str) -> tuple[bool, str]:
    pattern = re.compile(str(rule["pattern"]))
    blocks = day_blocks(plan)
    if not blocks:
        return False, "no day-by-day blocks found"
    failing = [first for first, _, text in blocks if not pattern.search(text)]
    return not failing, f"days without match: {failing[:10]}" if failing else "ok"


def _check_dated_sources(rule: dict[str, Any], plan: str) -> tuple[bool, str]:
    section = extract_section(plan, r"^sources") or extract_section(plan, r"sources")
    if section is None:
        return False, "no sources section"
    entries = [
        line
        for line in section.splitlines()
        if re.match(r"\s*(?:[-*]|\d+\.|\|)", line)
        and re.search(r"https?://|\b[\w-]+\.(?:[a-z]{2,}|gouv\.fr)\b", line)
    ]
    dated = [line for line in entries if re.search(DATE_RE, line, re.I)]
    # One retrieval date stated for the whole list ("Consultées le 06/12/2026") dates
    # every entry it introduces.
    blanket = re.search(
        r"(?im)^(?![ \t]*(?:[-*]|\d+\.|\|)).*(?:consulté|retrieved|accessed|relevé)"
        r"[^\n]{0,40}(?:" + DATE_RE + ")",
        section,
    )
    if blanket:
        dated = entries
    needed = int(rule.get("min", 3))
    return len(dated) >= needed, f"{len(dated)} dated of {len(entries)} source entries"


def _run_check(check: dict[str, Any], plan: str) -> CheckResult:
    check_id = str(check["id"])
    criterion = str(check.get("criterion", "country"))
    text = plan
    if check.get("section"):
        found = extract_section(plan, str(check["section"]))
        if found is None:
            return CheckResult(check_id, False, f"section {check['section']!r} not found", criterion)
        text = found

    if isinstance(check.get("all_of"), list):
        passed, detail = _check_all_of(check["all_of"], text)
    elif isinstance(check.get("any_of"), list):
        hit = any(re.search(str(p), text) for p in check["any_of"])
        passed, detail = hit, "ok" if hit else "none of: " + ", ".join(map(str, check["any_of"]))
    elif isinstance(check.get("none_of"), list):
        found_patterns = [str(p) for p in check["none_of"] if re.search(str(p), text)]
        passed = not found_patterns
        detail = "forbidden: " + ", ".join(found_patterns) if found_patterns else "ok"
    elif isinstance(check.get("price_lines_labeled"), dict):
        passed, detail = _check_price_lines(check["price_lines_labeled"], text)
    elif isinstance(check.get("day_count"), dict):
        passed, detail = _check_day_count(check["day_count"], plan)
    elif isinstance(check.get("budget_arithmetic"), dict):
        passed, detail = _check_budget_arithmetic(check["budget_arithmetic"], plan)
    elif isinstance(check.get("budget_within"), dict):
        passed, detail = _check_budget_within(check["budget_within"], plan)
    elif isinstance(check.get("time_order"), dict):
        passed, detail = _check_time_order(plan)
    elif isinstance(check.get("each_day_matches"), dict):
        passed, detail = _check_each_day(check["each_day_matches"], plan)
    elif isinstance(check.get("dated_sources"), dict):
        passed, detail = _check_dated_sources(check["dated_sources"], plan)
    else:
        raise ValueError(f"check {check_id} has no supported rule")
    return CheckResult(check_id, passed, detail, criterion)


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
