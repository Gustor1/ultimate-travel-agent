"""Record a trip plan produced in the Claude app into ``evals/recorded-outputs/``.

The repository never calls an LLM: the host agent orchestrates, so plans are produced
the way a user produces them, in a Claude Code session of the Claude app. For each
scenario a *fresh* sub-agent receives only the scenario brief (see ``RUN_PROMPT``) and
acts as the travel orchestrator: it follows ``CLAUDE.md`` and ``.agents/``, launches the
specialist sub-agents the orchestrator skills call for, and does its own web research.
A fresh agent matters: the session that wrote the grading grids must never write the
plan it grades.

Claude Code keeps every sub-agent transcript under
``~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl`` with a sibling
``agent-<id>.meta.json`` (model, parent agent, depth). This script reads the
orchestrator's transcript and all its descendants and writes
``evals/recorded-outputs/<label>/<scenario-id>/``:

- ``plan.md``       the orchestrator's final hand-back (local paths redacted)
- ``meta.json``     model ids, date, wall-clock duration, tokens per agent and in total,
                    sub-agents launched, handoffs exchanged, tool calls, git commit
- ``handoffs.json`` each sub-agent dispatch: type, description, prompt, hand-back

Usage::

    python -m evals.ingest_app_run --session-dir <dir> --agent-id <id> \\
        --scenario china-15-days --label baseline-multi --mode multi
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "evals" / "output-scenarios"
OUTPUTS = ROOT / "evals" / "recorded-outputs"

SUBAGENT_TOOLS = {"Agent", "Task"}
HANDBACK_TOOL = "SubagentHandback"

RUN_PROMPT = """\
Tu es l'agent hôte d'un utilisateur dans le dépôt ultimate-travel-agent (dossier de
travail courant). Traite sa demande de voyage comme dans une vraie session : suis
CLAUDE.md et AGENTS.md, commence par .agents/skills/travel-orchestrator/SKILL.md et
charge seulement les skills et références qu'il sélectionne. Fais tes recherches web.

Règles de cette exécution :
- Mode non interactif : personne ne répondra. Si une information manque, pose une
  hypothèse raisonnable et note-la dans le plan.
- Ne lis rien dans evals/, tests/, docs/, examples/ ni src/ (hors commande CLI
  déterministe demandée par un skill). N'écris ni ne modifie aucun fichier.
{mode_rule}
{source_rule}
- Ta réponse finale (hand-back) est le plan complet destiné à l'utilisateur, en
  français, et rien d'autre.

Demande de l'utilisateur :
{brief}
"""
MODE_RULES = {
    "multi": (
        "- Lance les sous-agents spécialistes prévus par travel-orchestrator et "
        "multi-agent-orchestration, avec des handoffs compacts."
    ),
    "mono": (
        "- Ne lance aucun sous-agent (pas d'outil Agent). Fais toutes les recherches et "
        "la rédaction toi-même, dans cette seule session."
    ),
    # The pack decides: quick/standard in one session, exhaustive with sub-agents.
    "default": (
        "- Choisis entre une seule session et des sous-agents comme le prévoient "
        "travel-orchestrator et planning-depth."
    ),
}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+\d{1,3}[ .]?)?(?:\(?\d{2,4}\)?[ .-]?){3,5}\d{2,4}(?!\d)")
# Public contact addresses of governments and embassies are not personal data.
_INSTITUTIONAL_EMAIL = re.compile(r"@(?:[\w-]+\.)*(?:gouv\.fr|gov(?:\.[a-z]{2})?|gc\.ca|europa\.eu)\.?$", re.I)
_LOCAL_PATH = re.compile(r"[A-Za-z]:[\\/](?:Users|Documents and Settings)[\\/][^\s)\]`'\"]+")
_HOME_PATH = re.compile(r"/(?:home|Users)/[^\s/)\]`'\"]+")
# Public first-party API list prices in USD per million tokens (claude-api skill table,
# cached 2026-11-03). Cache writes cost 1.25x input for the 5-minute TTL and 2x for the
# 1-hour TTL; cache reads are listed per model. Web search is billed per 1,000 searches.
# A subscription user pays a flat fee instead: this is an API-equivalent estimate.
PRICES_USD_PER_MTOK = {
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_read": 0.10},
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01},
}
WEB_SEARCH_USD_PER_1000 = 10.0
IDLE_GAP_S = 300.0  # longer silences (usage-limit pauses) are not counted as work time

_USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)


SOURCE_RULES = {
    False: (
        "- N'utilise pas le serveur MCP api-anything : cette source optionnelle est "
        "désactivée par défaut dans ce projet."
    ),
    True: (
        "- La source optionnelle api-anything est activée pour cette exécution : utilise-la "
        "comme le prévoient les skills."
    ),
}


def run_prompt(scenario_id: str, mode: str, api_anything: bool = False) -> str:
    """The exact prompt given to the fresh orchestrator agent for a scenario."""
    raw = yaml.safe_load(_scenario_path(scenario_id).read_text(encoding="utf-8"))
    brief = str(raw["brief"]["prompt"]).strip()
    return RUN_PROMPT.format(
        mode_rule=MODE_RULES[mode], source_rule=SOURCE_RULES[api_anything], brief=brief
    )


def _scenario_path(scenario_id: str) -> Path:
    for path in SCENARIOS.rglob("*.yaml"):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if raw.get("id") == scenario_id:
            return path
    raise SystemExit(f"unknown scenario id {scenario_id!r}")


def redact(text: str) -> str:
    """Mask local paths and every email address except government contacts, so recorded
    outputs never carry a person's address even when a web page quoted one."""
    text = _LOCAL_PATH.sub("<local-path>", text)
    text = _HOME_PATH.sub("<local-path>", text)
    return _EMAIL.sub(
        lambda m: m.group(0) if _INSTITUTIONAL_EMAIL.search(m.group(0)) else "<email>", text
    )


def personal_data_findings(text: str) -> list[str]:
    """Counts only, so a finding never copies personal data into the repository."""
    findings: list[str] = []
    emails = sum(1 for m in _EMAIL.findall(text) if not _INSTITUTIONAL_EMAIL.search(m))
    phones = sum(1 for m in _PHONE.findall(text) if len(re.sub(r"\D", "", m)) >= 9)
    if emails:
        findings.append(f"{emails} email-like string(s)")
    if phones:
        findings.append(f"{phones} phone-like string(s)")
    return findings


@dataclass
class AgentTranscript:
    agent_id: str
    meta: dict[str, Any]
    usage: dict[str, int] = field(default_factory=dict)
    models: set[str] = field(default_factory=set)
    tool_calls: dict[str, int] = field(default_factory=dict)
    dispatches: list[dict[str, Any]] = field(default_factory=list)
    handback: str | None = None
    first_ts: str | None = None
    last_ts: str | None = None
    server_tool_use: dict[str, int] = field(default_factory=dict)
    cache_write_1h: int = 0
    timestamps: list[float] = field(default_factory=list)


def _tool_result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
    return str(content)


def read_transcript(session_dir: Path, agent_id: str) -> AgentTranscript:
    base = session_dir / "subagents" / f"agent-{agent_id}"
    meta = json.loads(base.with_suffix(".meta.json").read_text(encoding="utf-8"))
    transcript = AgentTranscript(agent_id=agent_id, meta=meta)
    seen_messages: set[str] = set()
    last_text = ""
    for line in base.with_suffix(".jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        stamp = event.get("timestamp")
        if stamp:
            transcript.first_ts = transcript.first_ts or stamp
            transcript.last_ts = stamp
            transcript.timestamps.append(_epoch(stamp))
        message = event.get("message")
        if event.get("type") != "assistant" or not isinstance(message, dict):
            continue
        if message.get("model") and message["model"] != "<synthetic>":
            transcript.models.add(str(message["model"]))
        message_id = str(message.get("id"))
        if message_id not in seen_messages:  # one API response is logged once per block
            seen_messages.add(message_id)
            usage = message.get("usage") or {}
            for key in _USAGE_KEYS:
                transcript.usage[key] = transcript.usage.get(key, 0) + int(usage.get(key) or 0)
            transcript.cache_write_1h += int(
                (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
            )
            for key, value in (usage.get("server_tool_use") or {}).items():
                if isinstance(value, int):
                    transcript.server_tool_use[key] = transcript.server_tool_use.get(key, 0) + value
        for block in message.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text" and message.get("model") != "<synthetic>":
                last_text = str(block.get("text", ""))  # skip harness errors (usage limit)
            if block.get("type") != "tool_use":
                continue
            name = str(block.get("name"))
            transcript.tool_calls[name] = transcript.tool_calls.get(name, 0) + 1
            tool_input = block.get("input") or {}
            if name == HANDBACK_TOOL:
                transcript.handback = str(tool_input.get("message", ""))
            elif name in SUBAGENT_TOOLS:
                transcript.dispatches.append(
                    {
                        "tool_use_id": block.get("id"),
                        "subagent_type": tool_input.get("subagent_type") or "general-purpose",
                        "description": tool_input.get("description"),
                        "prompt": redact(str(tool_input.get("prompt", ""))),
                    }
                )
    if transcript.handback is None and last_text:
        transcript.handback = last_text
    return transcript


def collect_tree(session_dir: Path, root_id: str) -> list[AgentTranscript]:
    """The root agent and every descendant, found through ``parentAgentId``."""
    metas: dict[str, dict[str, Any]] = {}
    for path in (session_dir / "subagents").glob("agent-*.meta.json"):
        agent_id = path.name[len("agent-") : -len(".meta.json")]
        metas[agent_id] = json.loads(path.read_text(encoding="utf-8"))
    if root_id not in metas:
        raise SystemExit(f"no transcript for agent {root_id} in {session_dir}")
    order = [root_id]
    for agent_id in order:
        order += [a for a, m in metas.items() if m.get("parentAgentId") == agent_id]
    return [read_transcript(session_dir, a) for a in order]


def _epoch(stamp: str) -> float:
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def active_seconds(tree: list[AgentTranscript]) -> float:
    """Wall-clock time with any agent busy, ignoring silences longer than IDLE_GAP_S."""
    stamps = sorted(s for t in tree for s in t.timestamps)
    total = 0.0
    for earlier, later in zip(stamps, stamps[1:], strict=False):
        gap = later - earlier
        if gap <= IDLE_GAP_S:
            total += gap
    return round(total, 1)


def resolved_model(transcript: AgentTranscript) -> str:
    """Exact model id: the one the API reported, else the launch setting (may be an alias)."""
    if len(transcript.models) == 1:
        return next(iter(transcript.models))
    return str(transcript.meta.get("model") or "unknown")


def estimated_cost_usd(tree: list[AgentTranscript]) -> float | None:
    total = 0.0
    for transcript in tree:
        model = resolved_model(transcript)
        price = PRICES_USD_PER_MTOK.get(model)
        if price is None:
            return None
        usage = transcript.usage
        write_1h = transcript.cache_write_1h
        write_5m = usage.get("cache_creation_input_tokens", 0) - write_1h
        total += (
            usage.get("input_tokens", 0) * price["input"]
            + usage.get("output_tokens", 0) * price["output"]
            + usage.get("cache_read_input_tokens", 0) * price["cache_read"]
            + write_5m * price["input"] * 1.25
            + write_1h * price["input"] * 2.0
        ) / 1_000_000
        # Claude Code's WebSearch tool runs a server-side search per call.
        searches = transcript.server_tool_use.get("web_search_requests", 0) or (
            transcript.tool_calls.get("WebSearch", 0)
        )
        total += searches * WEB_SEARCH_USD_PER_1000 / 1000
    return round(total, 2)


def _seconds(first: str | None, last: str | None) -> float | None:
    if not first or not last:
        return None
    start = dt.datetime.fromisoformat(first.replace("Z", "+00:00"))
    end = dt.datetime.fromisoformat(last.replace("Z", "+00:00"))
    return round((end - start).total_seconds(), 1)


def git_commit() -> str:
    head = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", ".agents", "AGENTS.md", "CLAUDE.md"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return head + ("-skills-dirty" if dirty else "")


def ingest(
    session_dir: Path,
    agent_id: str,
    scenario_id: str,
    label: str,
    mode: str,
    api_anything: bool = False,
    prompt_note: str | None = None,
) -> dict[str, Any]:
    tree = collect_tree(session_dir, agent_id)
    root = tree[0]
    by_tool_use = {t.meta.get("toolUseId"): t for t in tree[1:]}
    handoffs: list[dict[str, Any]] = []
    for transcript in tree:
        for dispatch in transcript.dispatches:
            child = by_tool_use.get(dispatch["tool_use_id"])
            handoffs.append(
                {
                    "from_agent": transcript.agent_id,
                    "to_agent": child.agent_id if child else None,
                    "depth": child.meta.get("spawnDepth") if child else None,
                    **{k: v for k, v in dispatch.items() if k != "tool_use_id"},
                    "handback": redact(child.handback or "") if child else None,
                }
            )
    plan = redact(root.handback or "").strip()
    if not plan:
        raise SystemExit(f"agent {agent_id} produced no hand-back")

    totals: dict[str, int] = {}
    server: dict[str, int] = {}
    tool_calls: dict[str, int] = {}
    for transcript in tree:
        for key, value in transcript.usage.items():
            totals[key] = totals.get(key, 0) + value
        for key, value in transcript.server_tool_use.items():
            server[key] = server.get(key, 0) + value
        for key, value in transcript.tool_calls.items():
            tool_calls[key] = tool_calls.get(key, 0) + value
    stamps = [t.last_ts for t in tree if t.last_ts]
    meta = {
        "scenario_id": scenario_id,
        "label": label,
        "mode": mode,
        "runtime": "claude-app (Claude Code desktop, fresh general-purpose agent)",
        "recorded_at": root.first_ts,
        "models": sorted({resolved_model(t) for t in tree}),
        "orchestrator_model": resolved_model(root),
        "web_searches": sum(t.tool_calls.get("WebSearch", 0) for t in tree),
        "web_fetches": sum(t.tool_calls.get("WebFetch", 0) for t in tree),
        "mcp_tools_used": sorted(
            {name for t in tree for name in t.tool_calls if name.startswith("mcp__")}
        ),
        "duration_s": _seconds(root.first_ts, max(stamps) if stamps else root.last_ts),
        "active_duration_s": active_seconds(tree),
        "estimated_cost_usd_api_list_price": estimated_cost_usd(tree),
        "tokens": {
            **totals,
            "total": sum(totals.values()),
            "server_tool_use": server,
        },
        "tokens_by_agent": [
            {
                "agent": t.agent_id,
                "depth": t.meta.get("spawnDepth"),
                "type": t.meta.get("agentType"),
                "description": t.meta.get("description"),
                "model": resolved_model(t),
                **t.usage,
            }
            for t in tree
        ],
        "subagents_launched": len(tree) - 1,
        "max_depth": max(int(t.meta.get("spawnDepth") or 1) for t in tree),
        "handoffs_exchanged": sum(1 for h in handoffs if h["handback"]),
        "tool_calls": dict(sorted(tool_calls.items())),
        "api_anything_enabled": api_anything,
        "prompt": run_prompt(scenario_id, mode, api_anything),
        "prompt_note": prompt_note,
        "personal_data_findings": personal_data_findings(plan),
        "git_commit": git_commit(),
    }
    out_dir = OUTPUTS / label / scenario_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "plan.md").write_text(plan + "\n", encoding="utf-8")
    (out_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "handoffs.json").write_text(
        json.dumps(handoffs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Record an app-produced plan")
    sub = parser.add_subparsers(dest="command", required=True)
    show = sub.add_parser("prompt", help="print the prompt for a fresh orchestrator agent")
    show.add_argument("--scenario", required=True)
    show.add_argument("--mode", choices=sorted(MODE_RULES), default="multi")
    show.add_argument("--api-anything", action="store_true")
    add = sub.add_parser("ingest", help="record a finished run")
    add.add_argument("--session-dir", type=Path, required=True)
    add.add_argument("--agent-id", required=True)
    add.add_argument("--scenario", required=True)
    add.add_argument("--label", required=True)
    add.add_argument("--mode", choices=sorted(MODE_RULES), default="multi")
    add.add_argument("--api-anything", action="store_true")
    add.add_argument("--prompt-note", help="deviation from the standard prompt, if any")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.command == "prompt":
        print(run_prompt(args.scenario, args.mode, args.api_anything))
        return
    meta = ingest(
        args.session_dir,
        args.agent_id,
        args.scenario,
        args.label,
        args.mode,
        args.api_anything,
        args.prompt_note,
    )
    keys = (
        "duration_s",
        "active_duration_s",
        "estimated_cost_usd_api_list_price",
        "subagents_launched",
        "handoffs_exchanged",
    )
    summary = {k: meta[k] for k in keys}
    summary["tokens_total"] = meta["tokens"]["total"]
    summary["models"] = meta["models"]
    summary["personal_data_findings"] = meta["personal_data_findings"]
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
