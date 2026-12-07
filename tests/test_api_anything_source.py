"""The optional api-anything source stays opt-in, pinned, local-only and read-only."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / ".agents" / "shared" / "source-api-anything.md").read_text(encoding="utf-8")
SKILLS = ROOT / ".agents" / "skills"


def test_source_is_off_unless_the_run_turns_it_on() -> None:
    assert "off by default" in SOURCE
    assert "do not call them" in SOURCE
    depth = (ROOT / ".agents" / "shared" / "planning-depth.md").read_text(encoding="utf-8")
    assert "api-anything source (`source-api-anything.md`) is off by default" in depth
    assert not (ROOT / ".mcp.json").exists(), "no project MCP config may start it by default"


def test_only_the_three_research_skills_use_it() -> None:
    routing = (ROOT / ".agents" / "shared" / "scenario-routing.md").read_text(encoding="utf-8")
    assert "[source-api-anything.md](source-api-anything.md)" in routing
    for skill in ("flight-search", "accommodation-research", "local-discovery"):
        assert "scenario-routing.md" in (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
        assert f"`{skill}`" in SOURCE


def test_operations_limits_and_china_exception_are_listed() -> None:
    for op in (
        "priceCalendar",
        "searchHotels",
        "getRooms",
        "getListing",
        "listHotels",
        "searchPlaces",
    ):
        assert op in SOURCE
    assert "**without prices or dates**" in SOURCE
    assert "**Not in mainland China**" in SOURCE


def test_values_are_labeled_observed_with_their_currency() -> None:
    assert "observé le JJ/MM/AAAA via api-anything, à vérifier sur le site officiel" in SOURCE
    assert "never `verified`" in SOURCE


def test_rate_limits_mean_no_retry_loop() -> None:
    assert "retryAfterMs" in SOURCE
    assert "No retry loops" in SOURCE
    assert "maxAgeMs" in SOURCE
    assert "Never call a write" in SOURCE
    assert "Terms of use" in SOURCE


def test_example_config_is_pinned_local_only_and_read_only() -> None:
    config = json.loads(
        (ROOT / "examples" / "mcp" / "api-anything.mcp.json").read_text(encoding="utf-8")
    )
    server = config["mcpServers"]["api-anything"]
    assert "api-anything@0.6.1" in server["args"]
    assert "--allow-writes" not in server["args"]
    assert server["env"]["API_ANYTHING_LOCAL_ONLY"] == "1"
