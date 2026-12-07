"""Render the README demo GIF from a recorded run, without any model call.

    python -m evals.render_demo_gif   # writes docs/assets/demo-china.gif

Every number and plan line comes from ``evals/recorded-outputs/<label>/<scenario>/`` and
``evals/scores.json``; the only hand-written text is the one-line summary of what each
specialist handed back (``SPECIALISTS``), checked against ``handoffs.json``.
"""

from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
LABEL = "baseline-multi"
SCENARIO = "china-15-days"
RUN = ROOT / "evals" / "recorded-outputs" / LABEL / SCENARIO
OUT = ROOT / "docs" / "assets" / "demo-china.gif"

W, H = 960, 540
BG = (15, 23, 42)
PANEL = (30, 41, 59)
TEXT = (226, 232, 240)
MUTED = (148, 163, 184)
ACCENT = (56, 189, 248)
OK = (74, 222, 128)
FAIL = (248, 113, 113)

# Specialist dispatched by the orchestrator in this run -> (skill, what came back).
SPECIALISTS = [
    ("Entrée Chine et sécurité", "travel-safety", "visa-free 30 days, arrival card, scams"),
    ("Vols Paris-Chine", "flight-search", "no April 2027 fare readable: non coté"),
    ("Trains et transports chinois", "transport-research", "12306 opens ~15 days before"),
    ("Activités famille Chine", "activity-curator", "named tickets, Mon closures"),
    ("Hébergement Chine famille", "accommodation-research", "Booking connector, family rooms"),
]


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = ["consolab.ttf", "DejaVuSansMono-Bold.ttf"] if bold else ["consola.ttf"]
    names += ["DejaVuSansMono.ttf"]
    for name in names:
        for folder in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu")):
            if (folder / name).exists():
                return ImageFont.truetype(str(folder / name), size)
    return ImageFont.load_default()


F_TITLE = _font(26, bold=True)
F_BODY = _font(18)
F_BOLD = _font(18, bold=True)
F_SMALL = _font(15)


def _frame(title: str, step: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, W, 48), fill=PANEL)
    draw.text((20, 12), "ultimate-travel-agent", font=F_BOLD, fill=ACCENT)
    draw.text((W - 20, 14), step, font=F_SMALL, fill=MUTED, anchor="ra")
    draw.text((20, 66), title, font=F_TITLE, fill=TEXT)
    return img, draw


def _plain(line: str) -> str:
    line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
    return line.replace("**", "").replace("`", "").strip()


def _wrap(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, width: int, **kw: object) -> int:
    for part in textwrap.wrap(text, width) or [""]:
        draw.text((x, y), part, **kw)  # type: ignore[arg-type]
        y += 24
    return y


def _fmt_time(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes} min {secs:02d} s"


def frames() -> list[tuple[Image.Image, int]]:
    meta = json.loads((RUN / "meta.json").read_text(encoding="utf-8"))
    score = json.loads((ROOT / "evals" / "scores.json").read_text(encoding="utf-8"))[LABEL][
        SCENARIO
    ]
    scenario = yaml.safe_load(
        (ROOT / "evals" / "output-scenarios" / f"{SCENARIO}.yaml").read_text(encoding="utf-8")
    )
    brief = str(scenario["brief"]["prompt"]).strip()
    handoffs = json.loads((RUN / "handoffs.json").read_text(encoding="utf-8"))
    dispatched = {h.get("description") for h in handoffs}
    assert all(name in dispatched for name, _, _ in SPECIALISTS), "specialists out of date"
    plan = (RUN / "plan.md").read_text(encoding="utf-8")
    summary = plan.split("## 1. En bref", 1)[1].split("## 2.", 1)[0]
    bullets = [_plain(b[2:]) for b in summary.strip().splitlines() if b.startswith("- ")]

    out: list[tuple[Image.Image, int]] = []

    # 1. The brief, typed in.
    words = brief.split()
    for n in range(4, len(words) + 1, 6):
        img, draw = _frame("1. The traveller's brief (French)", "recorded run, 2026-12-06")
        _wrap(draw, 30, 120, " ".join(words[:n]), 80, font=F_BODY, fill=TEXT)
        out.append((img, 120))
    out.append((out[-1][0], 1800))

    # 2. The orchestrator fans out to specialists.
    for shown in range(len(SPECIALISTS) + 1):
        img, draw = _frame("2. travel-orchestrator dispatches specialists", "multi-agent mode")
        draw.text(
            (30, 116),
            "brief -> depth mode, scenarios (China, family) -> sub-agents:",
            font=F_BODY,
            fill=MUTED,
        )
        y = 160
        for i, (_, skill, result) in enumerate(SPECIALISTS):
            if i < shown:
                draw.text((40, y), f"-> {skill}", font=F_BOLD, fill=ACCENT)
                draw.text((330, y), f"handback: {result}", font=F_SMALL, fill=TEXT)
            y += 44
        out.append((img, 700))
    out.append((out[-1][0], 2200))

    # 3. The plan the user receives.
    img, draw = _frame("3. The plan handed back (excerpt of 1. En bref)", "10 sections")
    y = 116
    for bullet in bullets[:4]:
        y = _wrap(draw, 30, y, "- " + bullet, 84, font=F_SMALL, fill=TEXT) + 8
    out.append((img, 5000))

    # 4. The deterministic grid.
    img, draw = _frame("4. Graded by a deterministic grid (no LLM judge)", "evals/RESULTS.md")
    y = 120
    for criterion, (passed, total) in score["by_criterion"].items():
        draw.text((40, y), f"{criterion:<12}", font=F_BODY, fill=TEXT)
        for k in range(total):
            colour = OK if k < passed else FAIL
            draw.rectangle((200 + k * 34, y + 2, 228 + k * 34, y + 20), fill=colour)
        draw.text((420, y), f"{passed}/{total}", font=F_BODY, fill=MUTED)
        y += 34
    draw.text((560, 120), f"Score {score['passed']}/{score['total']}", font=F_TITLE, fill=OK)
    stats = [
        f"{meta['subagents_launched']} sub-agents",
        f"{meta['web_searches']} web searches",
        f"{meta['tokens']['total'] / 1e6:.1f}M tokens",
        f"{_fmt_time(meta['active_duration_s'])} active",
        f"${meta['estimated_cost_usd_api_list_price']:.2f} at API list price",
    ]
    for i, line in enumerate(stats):
        draw.text((560, 170 + i * 30), line, font=F_BODY, fill=TEXT)
    failed = ", ".join(score["failed_checks"])
    _wrap(draw, 40, y + 16, f"Failed: {failed}", 80, font=F_SMALL, fill=FAIL)
    out.append((img, 5000))
    return out


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    rendered = frames()
    images = [im.convert("P", palette=Image.Palette.ADAPTIVE, colors=64) for im, _ in rendered]
    images[0].save(
        OUT,
        save_all=True,
        append_images=images[1:],
        duration=[d for _, d in rendered],
        loop=0,
        optimize=True,
    )
    print(f"{OUT.relative_to(ROOT)}: {len(images)} frames, {OUT.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    main()
