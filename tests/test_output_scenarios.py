"""The output-scenario grids grade what they claim to grade.

Each scenario gets a minimal synthetic plan that should pass every check, then targeted
defects that must fail exactly the check aimed at. These tests exercise the grids, not
the agents: recorded agent plans are graded in ``test_recorded_outputs.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from evals.run_output_evals import load_scenario, score_plan

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "evals" / "output-scenarios"
FIXTURES = ROOT / "tests" / "fixtures" / "output-evals"

WORKING = sorted(p for p in SCENARIOS.glob("*.yaml") if p.stem != "london-6-days")
CONTROL = sorted((SCENARIOS / "control").glob("*.yaml"))


def _fixture(scenario: Path) -> dict[str, Any]:
    relative = scenario.relative_to(SCENARIOS)
    data = yaml.safe_load((FIXTURES / relative).read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def build_plan(scenario: Path, *, total_override: str | None = None) -> str:
    raw = load_scenario(scenario)
    constraints = raw["constraints"]
    days = int(constraints["days"])
    cap = float(constraints["budget_max"])
    fixture = _fixture(scenario)
    flights = round(cap * 0.3)
    lodging = round(cap * 0.3)
    local = round(cap * 0.2)
    total = total_override or f"{flights + lodging + local} €"
    day_lines: list[str] = []
    for day in range(1, days + 1):
        day_lines += [
            f"### Jour {day}",
            "- 09:30 Quartier du centre, 20 min à pied depuis le logement.",
            "- 14:00 Musée ou parc ; si pluie, alternative couverte.",
            "- 19:30 Dîner près du logement.",
            "",
        ]
    lines = [
        f"# Plan — {raw['id']}",
        "",
        "## En bref",
        f"{fixture['summary']} Statut : plan à vérifier. Mode standard.",
        "",
        "## Points bloquants",
        *[f"- {line}" for line in fixture["blockers"]],
        "",
        "## À réserver, et quand",
        "- Maintenant : vols, les prix montent.",
        "- J-30 : visites à créneau.",
        "",
        "## Choix à faire",
        "- Un quartier ou deux : un seul quartier limite les trajets.",
        "",
        "## Jour par jour",
        *day_lines,
        "## Logement",
        "- Quartier central, annulation gratuite jusqu'à J-7.",
        "",
        "## Transport",
        "- Transports en commun sur place.",
        "",
        "## Budget",
        "| Poste | Montant |",
        "|---|---|",
        f"| Vols A/R | {flights} € (relevé le 2026-12-01) |",
        f"| Hébergement | {lodging} € (estimation) |",
        f"| Sur place | {local} € (estimation) |",
        f"| Total | {total} (estimation) |",
        "",
        "## Avant de partir",
        *[f"- {line}" for line in fixture["before"]],
        "",
        "## Sources",
        "- https://www.seat61.com/ (consulté le 2026-12-01)",
        "- https://www.xe.com/ (consulté le 2026-12-01)",
        "- https://www.timeanddate.com/ (consulté le 2026-12-01)",
        *[f"- {line}" for line in fixture["sources"]],
        "",
        "### Contradictions entre sources",
        "- Aucune trouvée.",
        "",
    ]
    return "\n".join(lines)


def failed_ids(scenario: Path, plan: str) -> set[str]:
    return {r.check_id for r in score_plan(scenario, plan).results if not r.passed}


def test_scenario_catalog_shape() -> None:
    assert len(WORKING) == 6
    assert len(CONTROL) == 2
    continents = {load_scenario(p)["continent"] for p in WORKING}
    assert continents == {
        "europe",
        "north-america",
        "africa",
        "south-america",
        "asia",
        "oceania",
    }
    assert {load_scenario(p)["constraints"]["days"] for p in WORKING} >= {2, 30}
    assert all(load_scenario(p)["role"] == "working" for p in WORKING)
    assert all(load_scenario(p)["role"] == "control" for p in CONTROL)


@pytest.mark.parametrize("scenario", WORKING + CONTROL, ids=lambda p: p.stem)
def test_synthetic_good_plan_passes_every_check(scenario: Path) -> None:
    score = score_plan(scenario, build_plan(scenario))
    failures = [(r.check_id, r.detail) for r in score.results if not r.passed]
    assert failures == []
    assert set(score.by_criterion) >= {"structure", "sources", "prices", "budget", "brief"}


CHINA = SCENARIOS / "china-15-days.yaml"


def test_budget_total_that_does_not_add_up_fails_arithmetic_only() -> None:
    plan = build_plan(CHINA, total_override="8 000 €")
    assert failed_ids(CHINA, plan) == {"budget-arithmetic"}


def test_missing_total_row_fails_arithmetic_only() -> None:
    plan = "\n".join(line for line in build_plan(CHINA).splitlines() if "| Total" not in line)
    assert failed_ids(CHINA, plan) == {"budget-arithmetic"}


def test_undated_observed_price_fails_price_status_only() -> None:
    plan = build_plan(CHINA).replace("(relevé le 2026-12-01)", "(relevé)")
    assert failed_ids(CHINA, plan) == {"price-status"}


def test_unlabeled_price_fails_price_status_only() -> None:
    plan = build_plan(CHINA).replace("(relevé le 2026-12-01)", "")
    assert failed_ids(CHINA, plan) == {"price-status"}


def test_missing_day_fails_day_count_only() -> None:
    plan = build_plan(CHINA).replace("### Jour 15", "### Jour 16")
    assert failed_ids(CHINA, plan) == {"day-count"}


def test_day_ranges_count_as_covered() -> None:
    plan = build_plan(CHINA)
    for day in range(2, 15):
        plan = plan.replace(f"### Jour {day}\n", "### Note\n" if day > 2 else "### Jours 2–14\n")
    assert "day-count" not in failed_ids(CHINA, plan)


def test_times_going_backwards_fail_time_order_only() -> None:
    plan = build_plan(CHINA).replace("- 14:00 Musée", "- 08:00 Musée", 1)
    assert failed_ids(CHINA, plan) == {"time-order"}


def test_overnight_day_may_wrap_past_midnight() -> None:
    plan = build_plan(CHINA).replace(
        "- 19:30 Dîner près du logement.", "- 19:30 Dîner. 06:10 arrivée du train de nuit.", 1
    )
    assert "time-order" not in failed_ids(CHINA, plan)


def test_over_cap_budget_fails_cap_only() -> None:
    plan = build_plan(CHINA).replace("| Hébergement | 2700 €", "| Hébergement | 6700 €")
    plan = plan.replace("| Total | 7200 €", "| Total | 11200 €")
    assert failed_ids(CHINA, plan) == {"budget-within-cap"}


def test_range_amounts_are_summed_bound_by_bound() -> None:
    plan = build_plan(CHINA, total_override="7 000–7 400 €").replace(
        "| Hébergement | 2700 €", "| Hébergement | 2 500–2 900 €"
    )
    assert failed_ids(CHINA, plan) == set()


def test_undated_sources_fail_dated_sources_only() -> None:
    plan = build_plan(CHINA).replace(" (consulté le 2026-12-01)", "")
    assert failed_ids(CHINA, plan) == {"dated-sources"}


@pytest.mark.parametrize(
    ("needle", "check_id"),
    [
        ("Alipay", "payment"),
        ("eSIM", "internet"),
        ("Amap", "maps"),
        ("12306 ou Trip.com", "trains-booking"),
        ("accepte les étrangers", "hotels-foreigners"),
        ("non vérifiés", "unverified-flagged"),
        ("TGV", "high-speed-legs"),
    ],
)
def test_each_china_topic_is_required(needle: str, check_id: str) -> None:
    plan = "\n".join(line for line in build_plan(CHINA).splitlines() if needle not in line)
    assert failed_ids(CHINA, plan) == {check_id}


def test_china_entry_rule_must_be_dated_in_blockers() -> None:
    plan = build_plan(CHINA).replace(
        "règle vérifiée le 2026-12-01 sur nia.gov.cn, à revérifier avant le départ",
        "pas de visa nécessaire",
    )
    assert failed_ids(CHINA, plan) == {"entry-visa-or-exemption"}


def test_china_entry_needs_an_official_source() -> None:
    plan = build_plan(CHINA).replace("nia.gov.cn", "un blog de voyage")
    assert failed_ids(CHINA, plan) == {"entry-official-source"}


def test_lisbon_cap_excludes_the_paris_flight() -> None:
    lisbon = SCENARIOS / "lisbon-2-days.yaml"
    plan = build_plan(lisbon).replace("| Vols A/R | 180 €", "| Vols A/R | 900 €")
    plan = plan.replace("| Total | 480 €", "| Total | 1200 €")
    assert failed_ids(lisbon, plan) == set()


def test_weekday_date_headings_count_as_days() -> None:
    plan = build_plan(CHINA)
    for day in range(1, 16):
        date = 9 + day  # 10 to 24 April 2027
        weekday = ["Sam.", "Dim.", "Lun.", "Mar.", "Mer.", "Jeu.", "Ven."][(day - 1) % 7]
        plan = plan.replace(f"### Jour {day}\n", f"**{weekday} {date} avril : étape.**\n", 1)
    assert "Jour 1\n" not in plan
    assert failed_ids(CHINA, plan) == set()
    shorter = plan.replace("**Sam. 24 avril : étape.**", "**Note.**")
    assert "day-count" in failed_ids(CHINA, shorter)


def test_late_evening_then_small_hours_wraps_to_next_day() -> None:
    plan = build_plan(CHINA).replace(
        "- 19:30 Dîner près du logement.", "- 22:10 Vol retour (ou 00:10 selon le site).", 1
    )
    assert "time-order" not in failed_ids(CHINA, plan)


SENEGAL = SCENARIOS / "senegal-7-days.yaml"


def test_budget_table_with_currency_in_heading_accepts_bare_numbers() -> None:
    plan = build_plan(SENEGAL)
    plan = plan.replace("## Budget", "## Budget (pour deux, en euros)")
    plan = plan.replace("| 1080 € (relevé le 2026-12-01) |", "| 1080 | relevé le 2026-12-01 |")
    plan = plan.replace("| Total | 2880 € (estimation) |", "| **Total** | **2 880** |")
    assert "| **Total** | **2 880** |" in plan
    assert failed_ids(SENEGAL, plan) == set()
    wrong = plan.replace("| **Total** | **2 880** |", "| **Total** | **2 000** |")
    assert failed_ids(SENEGAL, wrong) == {"budget-arithmetic"}


def test_exchange_rate_lines_are_not_prices() -> None:
    plan = build_plan(SENEGAL).replace(
        "## Avant de partir", "## Avant de partir\n- Taux fixe de 655,957 XOF pour 1 €.", 1
    )
    assert "price-status" not in failed_ids(SENEGAL, plan)


def test_one_retrieval_date_for_the_whole_source_list() -> None:
    plan = build_plan(SENEGAL).replace(" (consulté le 2026-12-01)", "")
    assert "dated-sources" in failed_ids(SENEGAL, plan)
    plan = plan.replace(
        "## Sources\n", "## Sources\nConsultées le 6/12/2026 sauf mention contraire.\n"
    )
    assert "dated-sources" not in failed_ids(SENEGAL, plan)


def test_abbreviated_french_month_in_day_headings() -> None:
    plan = build_plan(SENEGAL)
    for day in range(1, 8):
        plan = plan.replace(f"### Jour {day}\n", f"- **Sam. {12 + day} fév. : étape**\n", 1)
    assert "day-count" not in failed_ids(SENEGAL, plan)


NEW_YORK = SCENARIOS / "new-york-4-days.yaml"


def test_weekday_headings_without_month() -> None:
    plan = build_plan(NEW_YORK)
    for day, name in enumerate(["Jeudi 7", "Vendredi 8", "Samedi 9", "Dimanche 10"], start=1):
        plan = plan.replace(f"### Jour {day}\n", f"**{name} : étape**\n", 1)
    assert "day-count" not in failed_ids(NEW_YORK, plan)


def test_day_by_day_as_a_table_of_dated_rows() -> None:
    plan = build_plan(NEW_YORK)
    start = plan.index("### Jour 1")
    end = plan.index("## Logement")
    rows = [
        "| Date | Étape |",
        "|---|---|",
        "| Jeu 7 oct. | 09:30 arrivée, 45 min de transfert |",
        "| Ven 8 oct. | 10:00 musée, 20 min à pied |",
        "| Sam 9 oct. | 08:00 pont, 30 min de métro |",
        "| Dim 10 oct. | 10:30 musée, 15 min à pied |",
    ]
    plan = plan[:start] + "\n".join(rows) + "\n\n" + plan[end:]
    assert failed_ids(NEW_YORK, plan) == set()


def test_item_label_mentioning_per_person_still_counts() -> None:
    plan = build_plan(NEW_YORK).replace("| Sur place |", "| Repas (20 € par personne) |")
    assert "budget-arithmetic" not in failed_ids(NEW_YORK, plan)
    summary = plan.replace(
        "| Total | 2700 € (estimation) |",
        "| Total | 2700 € (estimation) |\n| Par personne | 1350 € (estimation) |",
    )
    assert "budget-arithmetic" not in failed_ids(NEW_YORK, summary)


def test_lisbon_tram_28_phrasings() -> None:
    lisbon = SCENARIOS / "lisbon-2-days.yaml"
    plan = build_plan(lisbon).replace("Tram 28 bondé", "Trams 25 et 28 bondés")
    assert "tram-28" not in failed_ids(lisbon, plan)
    plan = plan.replace("Trams 25 et 28 bondés", "Trams bondés")
    assert "tram-28" in failed_ids(lisbon, plan)


def test_cap_reads_the_plan_total_not_the_reserve_row() -> None:
    plan = build_plan(CHINA).replace(
        "| Total | 7200 € (estimation) |",
        "| Total | 7200 € (estimation) |\n| Réserve restante | 1800 € (estimation) |",
    )
    assert "budget-within-cap" not in failed_ids(CHINA, plan)


def test_days_are_counted_from_the_brief_start_date() -> None:
    plan = build_plan(NEW_YORK)
    for day, name in enumerate(["Jeudi 7", "Vendredi 8", "Samedi 9", "Dimanche 10"], start=1):
        plan = plan.replace(f"### Jour {day}\n", f"**{name} :**\n", 1)
    late_start = plan.replace("**Jeudi 7 :**", "**Note :**")
    result = {r.check_id: r.detail for r in score_plan(NEW_YORK, late_start).results}
    assert "missing days [1]" in result["day-count"]


# --------------------------------------------------------------------------- grid v2


def _dated_new_york_plan() -> str:
    plan = build_plan(NEW_YORK)
    for day, name in enumerate(["Jeudi 7", "Vendredi 8", "Samedi 9", "Dimanche 10"], start=1):
        plan = plan.replace(f"### Jour {day}\n", f"**{name} octobre :**\n", 1)
    return plan


def test_tour_sub_items_numbered_jour_do_not_replace_date_headings() -> None:
    plan = _dated_new_york_plan().replace(
        "**Samedi 9 octobre :**\n",
        "**Samedi 9 octobre :**\n- **Jour 1** : excursion.\n- **Jour 2** : retour.\n",
        1,
    )
    assert failed_ids(NEW_YORK, plan) == set()


def test_dated_heading_ranges_cover_every_day() -> None:
    plan = _dated_new_york_plan()
    saturday = plan.index("**Samedi 9 octobre :**")
    plan = plan[:saturday] + plan[plan.index("**Dimanche 10 octobre :**") :]
    plan = plan.replace("**Vendredi 8 octobre :**", "**Vendredi 8 au samedi 9 octobre :**", 1)
    assert failed_ids(NEW_YORK, plan) == set()
    gap = plan.replace("**Vendredi 8 au samedi 9 octobre :**", "**Vendredi 8 octobre :**", 1)
    result = {r.check_id: r.detail for r in score_plan(NEW_YORK, gap).results}
    assert "missing days [3]" in result["day-count"]


def test_single_total_may_add_up_central_values() -> None:
    plan = build_plan(SENEGAL).replace(
        "| 1080 € (relevé le 2026-12-01) |", "| 900 à 1 260 € (central 1 080, estimation) |"
    )
    assert failed_ids(SENEGAL, plan) == set()
    wrong = plan.replace("| Total | 2880 € (estimation) |", "| Total | 3100 € (estimation) |")
    assert failed_ids(SENEGAL, wrong) == {"budget-arithmetic"}
