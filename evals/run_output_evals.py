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
            "day_count": {"expected": days},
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


def day_blocks(plan: str) -> list[tuple[int, int, str]]:
    """Split the day-by-day section into ``(first_day, last_day, text)`` blocks."""
    section = extract_section(plan, r"jour par jour|day by day")
    if section is None:
        return []
    markers = list(_DAY_MARKER.finditer(section))
    blocks: list[tuple[int, int, str]] = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(section)
        first = int(marker.group(1))
        last = int(marker.group(2)) if marker.group(2) else first
        blocks.append((first, last, section[marker.start() : end]))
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
_SKIP_ROW = re.compile(r"(?i)par (?:personne|pers\b|jour|nuit)|/\s*pers|per (?:person|day|night)")


# --------------------------------------------------------------------------- rules


def row_amount(cells: list[str], currency: str) -> tuple[float, float] | None:
    """Amount of the first cell (after the label) that holds one, so counts in other
    cells such as ``2 nuits`` are never glued to a price."""
    for cell in cells:
        value = amount_in(cell, currency)
        if value is not None:
            return value
    return None


def _check_all_of(patterns: Iterable[Any], text: str) -> tuple[bool, str]:
    missing = [str(p) for p in patterns if not re.search(str(p), text)]
    return not missing, "missing: " + ", ".join(missing) if missing else "ok"


def _check_price_lines(rule: dict[str, Any], text: str) -> tuple[bool, str]:
    currency = re.compile(str(rule.get("currency", DEFAULT_PRICE_CURRENCY)))
    labels = re.compile(str(rule.get("labels", DEFAULT_PRICE_LABELS)))
    dated = bool(rule.get("dated"))
    amount = re.compile(r"\d")
    problems: list[str] = []
    for line in text.splitlines():
        if not currency.search(line) or not amount.search(line):
            continue
        if not labels.search(line):
            problems.append("unlabeled: " + line.strip())
        elif dated and re.search(DATED_LABELS, line) and not re.search(DATE_RE, line, re.I):
            problems.append("undated: " + line.strip())
    return not problems, " | ".join(problems[:5]) if problems else "ok"


def _check_day_count(rule: dict[str, Any], plan: str) -> tuple[bool, str]:
    expected = int(rule["expected"])
    blocks = day_blocks(plan)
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


def _check_budget_arithmetic(rule: dict[str, Any], plan: str) -> tuple[bool, str]:
    currency = str(rule.get("currency", "€|\\bEUR\\b"))
    tolerance = float(rule.get("tolerance", 0.02))
    rows = budget_rows(plan)
    if not rows:
        return False, "no budget table"
    low_sum = high_sum = 0.0
    totals = 0
    for first_cell, row in rows:
        value = row_amount(row, currency)
        if value is None or _SKIP_ROW.search(first_cell):
            continue
        if _TOTAL_ROW.search(first_cell):
            totals += 1
            for label, got, expected in (("low", value[0], low_sum), ("high", value[1], high_sum)):
                if abs(got - expected) > max(5.0, tolerance * max(got, expected)):
                    return False, f"{first_cell}: {label} {got:g} but rows sum to {expected:g}"
            continue
        low_sum += value[0]
        high_sum += value[1]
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
    high = 0.0
    for first_cell, row in rows:
        if _TOTAL_ROW.search(first_cell) or _SKIP_ROW.search(first_cell):
            continue
        if exclude and exclude.search(first_cell):
            continue
        value = row_amount(row, currency)
        if value is not None:
            high += value[1]
    if high == 0:
        return False, "no priced budget rows"
    passed = high <= cap * (1 + tolerance)
    return passed, f"high end {high:g} vs cap {cap:g}"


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
