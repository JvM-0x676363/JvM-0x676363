"""Builds the profile SVG cards from live GitHub data.

Usage:
    python build.py

Writes assets/header.svg, assets/status.svg and assets/areas.svg. Needs the gh CLI.
"""
import base64
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
USER = "JvM-0x676363"
ROWS = 6

# Palette. LINE is the hex hidden in the handle (0x676363).
BG = "#0b0d10"
LINE = "#676363"
TEXT = "#e8e4dc"
MUTED = "#a8a3a3"
ACCENT = "#ffb000"  # amber phosphor: the handle, prompts and markers only
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
CARD_W, CARD_H = 440, 236


# ---------- data ----------

def gh(*args: str) -> str:
    return subprocess.run(["gh", "api", *args], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout


def gh_pages(*args: str) -> list:
    """Decodes gh --paginate output, which is one JSON value per page."""
    out, items, pos = gh(*args), [], 0
    dec = json.JSONDecoder()
    while pos < len(out):
        if out[pos].isspace():
            pos += 1
            continue
        page, pos = dec.raw_decode(out, pos)
        items.extend(page if isinstance(page, list) else [page])
    return items


CALENDAR_QUERY = """query($u:String!){user(login:$u){contributionsCollection{contributionCalendar{
totalContributions weeks{contributionDays{date contributionCount}}}}}}"""


def streaks(days: list[dict]) -> tuple[int, int]:
    """Returns (current, longest) streak of days with contributions.
    The current streak may end yesterday, since today can still be empty."""
    longest = run = 0
    for day in days:
        run = run + 1 if day["contributionCount"] > 0 else 0
        longest = max(longest, run)
    current = 0
    tail = days[:-1] if days and days[-1]["contributionCount"] == 0 else days
    for day in reversed(tail):
        if day["contributionCount"] == 0:
            break
        current += 1
    return current, longest


def fetch() -> dict:
    created = json.loads(gh(f"users/{USER}", "--jq", "{created_at}"))["created_at"]
    repos = gh_pages(f"users/{USER}/repos?per_page=100", "--paginate", "--jq", "[.[] | {name, fork}]")
    stars = gh_pages(f"users/{USER}/starred?per_page=100", "--paginate", "--jq", "[.[] | .full_name]")
    starred = {s.lower() for s in stars}
    try:
        raw = gh(f"repos/{USER}/nice-to-know/contents/categories.json", "--jq", ".content")
        cats = json.loads(base64.b64decode(raw))["categories"]
        areas = [(re.split(r",| & ", re.sub(r"^\W+", "", c["title"]).strip())[0],
                  sum(1 for r in c["repos"] if r.lower() in starred)) for c in cats]
    except (subprocess.CalledProcessError, KeyError, ValueError):
        areas = []
    cal = json.loads(gh("graphql", "-f", f"query={CALENDAR_QUERY}", "-f", f"u={USER}",
                        "--jq", ".data.user.contributionsCollection.contributionCalendar"))
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    current, longest = streaks(days)
    return {
        "since": created[:4],
        "own_count": sum(1 for r in repos if not r["fork"] and r["name"] != USER),
        "stars_total": len(stars),
        "areas": sorted(areas, key=lambda a: a[1], reverse=True),
        "contributions": cal["totalContributions"],
        "current_streak": current,
        "longest_streak": longest,
    }


# ---------- svg helpers ----------

def t(s: str) -> str:
    """Escapes third-party or dynamic text for SVG."""
    return escape(s or "", quote=True)


def clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def corners(w: int, h: int, s: int = 12, p: int = 7) -> str:
    """Bracket marks in each corner: the frame motif."""
    d = (f"M{p} {p + s}V{p}H{p + s} M{w - p - s} {p}H{w - p}V{p + s} "
         f"M{w - p} {h - p - s}V{h - p}H{w - p - s} M{p + s} {h - p}H{p}V{h - p - s}")
    return f'<path d="{d}" fill="none" stroke="{TEXT}" stroke-width="1.5" opacity=".7"/>'


def svg(w: int, h: int, body: str, title: str, extra_css: str = "") -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{t(title)}">
<title>{t(title)}</title>
<style>
text{{font-family:{MONO};fill:{TEXT}}}
.m{{fill:{MUTED}}} .a{{fill:{ACCENT}}} .b{{font-weight:700}}
.r{{opacity:0;animation:in .35s ease-out forwards}}
.bar{{transform-box:fill-box;transform-origin:left;transform:scaleX(0);animation:grow .7s ease-out forwards}}
@keyframes in{{from{{opacity:0;transform:translateX(-6px)}}to{{opacity:1;transform:none}}}}
@keyframes grow{{to{{transform:scaleX(1)}}}}
{extra_css}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important;opacity:1!important;transform:none!important}}}}
</style>
<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="6" fill="{BG}" stroke="{LINE}"/>
{corners(w, h)}
{body}
</svg>
"""


def d(i: int, base: float = 0.2, step: float = 0.12) -> str:
    return f'style="animation-delay:{base + i * step:.2f}s"'


def card(title: str, body: str, label: str) -> str:
    head = (f'<text x="26" y="36" font-size="11" class="m" letter-spacing="1">{t(title)}</text>'
            f'<line x1="26" y1="48" x2="{CARD_W - 26}" y2="48" stroke="{LINE}"/>')
    return svg(CARD_W, CARD_H, head + body, label)


def bars(rows: list[tuple[str, int]], total: int, unit: str) -> str:
    out = []
    max_v = max((v for _, v in rows), default=1) or 1
    for i, (name, v) in enumerate(rows):
        y = 76 + i * 26
        width = round(150 * v / max_v)
        right = f"{round(100 * v / total)}%" if unit == "%" else str(v)
        out.append(
            f'<text class="r" x="26" y="{y}" font-size="13" {d(i)}>{t(clip(name, 22))}</text>'
            f'<rect x="216" y="{y - 10}" width="150" height="8" fill="{LINE}" opacity=".35"/>'
            f'<rect class="bar" x="216" y="{y - 10}" width="{max(width, 2)}" height="8" fill="{TEXT}" {d(i, 0.3)}/>'
            f'<text class="r m" x="{CARD_W - 26}" y="{y}" font-size="12" text-anchor="end" {d(i)}>{t(right)}</text>')
    return "".join(out)


# ---------- components ----------

def header(now: datetime) -> str:
    w, h = 880, 104
    typing = (".type{clip-path:inset(0 100% 0 0);animation:type .9s steps(14,end) .15s forwards}"
              "@keyframes type{to{clip-path:inset(0 0 0 0)}}"
              "@media (prefers-reduced-motion:reduce){.type{clip-path:none!important}}")
    body = f"""
<g class="type"><text x="34" y="64" font-size="34" class="b"><tspan class="a">&gt; </tspan>JvM<tspan class="m">-0x676363</tspan></text></g>
<text class="r m" x="{w - 34}" y="46" font-size="12" text-anchor="end" letter-spacing="1" {d(0, 0.9)}>INFRASTRUCTURE · APPSEC · CYBERSECURITY</text>
<text class="r" x="{w - 34}" y="68" font-size="12" text-anchor="end" {d(1, 0.9)}><tspan class="m">sync</tspan> {now:%Y-%m-%d} UTC</text>
"""
    return svg(w, h, body, "JvM-0x676363", typing)


def status(data: dict) -> str:
    def days(n: int) -> str:
        return f"{n} day" + ("" if n == 1 else "s")
    rows = [
        ("projects online", str(data["own_count"])),
        ("repos starred", str(data["stars_total"])),
        ("contributions, last year", str(data["contributions"])),
        ("current streak", days(data["current_streak"])),
        ("longest streak", days(data["longest_streak"])),
        ("on github since", data["since"]),
    ]
    body = "".join(
        f'<text class="r" x="26" y="{76 + i * 26}" font-size="13" {d(i)}>'
        f'<tspan class="m">[</tspan>ok<tspan class="m">]</tspan> {t(k)}</text>'
        f'<text class="r" x="{CARD_W - 26}" y="{76 + i * 26}" font-size="13" text-anchor="end" {d(i)}>{t(v)}</text>'
        for i, (k, v) in enumerate(rows))
    return card("STATUS // 0x676363", body, "Profile status: " + ", ".join(f"{k} {v}" for k, v in rows))


def areas(data: dict) -> str:
    rows = data["areas"][:ROWS]
    label = "Top interest areas: " + ", ".join(f"{n} {v}" for n, v in rows)
    body = bars(rows, 0, "n") if rows else '<text x="26" y="76" font-size="13" class="m">No categories found.</text>'
    return card("INTEL MAP // TOP AREAS", body, label)


def main() -> int:
    data = fetch()
    now = datetime.now(timezone.utc)
    ASSETS.mkdir(exist_ok=True)
    for old in ("languages.svg", "feed.svg"):
        (ASSETS / old).unlink(missing_ok=True)
    files = {
        "header.svg": header(now),
        "status.svg": status(data),
        "areas.svg": areas(data),
    }
    for name, content in files.items():
        (ASSETS / name).write_text(content, encoding="utf-8")
    print(f"stars={data['stars_total']} contributions={data['contributions']} "
          f"streak={data['current_streak']}/{data['longest_streak']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
