#!/usr/bin/env python3
"""
Generates the animated SVG cards used by the profile README.

  python scripts/generate.py            # fetch live data (needs GITHUB_TOKEN), then render
  python scripts/generate.py --offline  # render from data/snapshot.json only

Standard library only, so the GitHub Action needs no installs.
Content you may want to edit lives in profile.config.json, not here.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import random
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "profile.config.json"
SNAPSHOT_PATH = ROOT / "data" / "snapshot.json"
ASSETS = ROOT / "assets"

# ----------------------------------------------------------------------------
# Theme
# ----------------------------------------------------------------------------
BG = "#060a14"
PANEL = "#0a1020"
BORDER = "#1b2640"
TEXT = "#e8eefa"
MUTED = "#93a3c0"
DIM = "#56658a"
BLUE = "#60a5fa"
VIOLET = "#a78bfa"
GREEN = "#34d399"
GOLD = "#fbbf24"

SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace"

BASE_CSS = f"""
.sans{{font-family:{SANS}}}
.mono{{font-family:{MONO}}}
@keyframes fadeUp{{from{{opacity:0;transform:translateY(10px)}}to{{opacity:1;transform:translateY(0)}}}}
@keyframes fadeIn{{from{{opacity:0}}to{{opacity:1}}}}
@keyframes pulse{{0%,100%{{opacity:.35}}50%{{opacity:1}}}}
@keyframes twinkle{{0%,100%{{opacity:.25}}50%{{opacity:1}}}}
@keyframes spin{{to{{transform:rotate(360deg)}}}}
@keyframes spinR{{to{{transform:rotate(-360deg)}}}}
@keyframes sweep{{0%{{transform:translateX(-40%)}}100%{{transform:translateX(140%)}}}}
.fu{{animation:fadeUp .9s cubic-bezier(.2,.7,.2,1) both}}
.fi{{animation:fadeIn 1.2s ease both}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
"""


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def fmt_int(n: int) -> str:
    return f"{n:,}"


def text_w(s: str, size: float, mono: bool = False, bold: bool = False) -> float:
    """Rough rendered width; SVG in <img> cannot measure text, so we estimate."""
    if mono:
        return len(s) * size * 0.6
    w = 0.0
    for ch in s:
        if ch in " .,:;'|!il":
            w += 0.28
        elif ch.isupper() or ch in "mwMW@%":
            w += 0.7
        elif ch.isdigit():
            w += 0.56
        else:
            w += 0.52
    return w * size * (1.06 if bold else 1.0)


def wrap(s: str, max_chars: int, max_lines: int) -> list[str]:
    words, lines, cur = s.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if len(trial) <= max_chars:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while len(last) + 1 > max_chars and " " in last:
            last = last.rsplit(" ", 1)[0]
        lines[-1] = last.rstrip(",.;:") + "…"
    return lines


def svg_open(w: int, h: int, title: str, extra_css: str = "", defs: str = "") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{esc(title)}">\n<title>{esc(title)}</title>\n'
        f"<style>{BASE_CSS}{extra_css}</style>\n<defs>{defs}</defs>\n"
    )


def frame_defs(w: int, h: int, glow_x: float = 0.85, glow_y: float = 0.1) -> str:
    return f"""
<linearGradient id="stroke" x1="0" y1="0" x2="1" y2="1">
  <stop offset="0" stop-color="{BLUE}" stop-opacity=".55"/>
  <stop offset=".5" stop-color="{BORDER}" stop-opacity="1"/>
  <stop offset="1" stop-color="{VIOLET}" stop-opacity=".55"/>
</linearGradient>
<radialGradient id="glow" cx="{glow_x}" cy="{glow_y}" r=".8">
  <stop offset="0" stop-color="#1d3b7a" stop-opacity=".55"/>
  <stop offset="1" stop-color="{BG}" stop-opacity="0"/>
</radialGradient>
<pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">
  <path d="M32 0H0V32" fill="none" stroke="#ffffff" stroke-opacity=".035"/>
</pattern>
<clipPath id="card"><rect x="1" y="1" width="{w-2}" height="{h-2}" rx="22"/></clipPath>
"""


def frame(w: int, h: int, label: str, title: str, updated: str, sample: bool) -> str:
    out = [
        f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="22" fill="{BG}"/>',
        f'<g clip-path="url(#card)"><rect width="{w}" height="{h}" fill="url(#glow)"/>'
        f'<rect width="{w}" height="{h}" fill="url(#grid)"/></g>',
        f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="22" fill="none" stroke="url(#stroke)" stroke-width="1.5"/>',
    ]
    if label:
        out.append(
            f'<text x="48" y="58" class="mono fi" font-size="13" letter-spacing="4" fill="{MUTED}">{esc(label.upper())}</text>'
        )
    if title:
        out.append(f'<text x="48" y="98" class="mono fu" font-size="27" fill="{TEXT}">{esc(title)}</text>')
        out.append(
            f'<line x1="48" y1="124" x2="{w-48}" y2="124" stroke="{BORDER}" stroke-dasharray="10 12"/>'
        )
    if not updated:
        return "\n".join(out)
    note = ("preview data · " if sample else "") + f"updated {updated}"
    out.append(
        f'<text x="{w-40}" y="{h-24}" text-anchor="end" class="mono" font-size="11" fill="{DIM}">{esc(note)}</text>'
    )
    return "\n".join(out)


# ----------------------------------------------------------------------------
# Data
# ----------------------------------------------------------------------------
GQL = """
query($login:String!){
  user(login:$login){
    name
    followers{ totalCount }
    repositories(ownerAffiliations:OWNER, privacy:PUBLIC, first:100,
                 orderBy:{field:PUSHED_AT, direction:DESC}){
      totalCount
      nodes{
        name description url isFork stargazerCount pushedAt
        primaryLanguage{ name color }
        languages(first:12, orderBy:{field:SIZE, direction:DESC}){ edges{ size node{ name color } } }
        repositoryTopics(first:6){ nodes{ topic{ name } } }
      }
    }
    contributionsCollection{
      contributionCalendar{ totalContributions weeks{ contributionDays{ date contributionCount } } }
    }
  }
}"""


def http_json(url: str, payload: dict | None = None, token: str | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("User-Agent", "profile-card-generator")
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def normalize_github(resp: dict) -> dict:
    """Turn a GraphQL response into the snapshot format used by the renderers."""
    if resp.get("errors"):
        raise RuntimeError(f"GraphQL errors: {resp['errors']}")
    u = resp["data"]["user"]
    repos, lang_bytes, lang_color, stars = {}, {}, {}, 0
    for n in u["repositories"]["nodes"]:
        stars += n["stargazerCount"]
        pl = n.get("primaryLanguage") or {}
        repos[n["name"]] = {
            "description": n.get("description") or "",
            "url": n["url"],
            "fork": n["isFork"],
            "stars": n["stargazerCount"],
            "pushed_at": n["pushedAt"],
            "language": pl.get("name"),
            "color": pl.get("color"),
            "topics": [t["topic"]["name"] for t in n["repositoryTopics"]["nodes"]],
        }
        if n["isFork"]:
            continue
        for e in n["languages"]["edges"]:
            name = e["node"]["name"]
            lang_bytes[name] = lang_bytes.get(name, 0) + e["size"]
            lang_color[name] = e["node"].get("color") or "#8b949e"
    cal = u["contributionsCollection"]["contributionCalendar"]
    weeks = [[{"date": d["date"], "count": d["contributionCount"]} for d in w["contributionDays"]] for w in cal["weeks"]]
    langs = sorted(
        ({"name": k, "color": lang_color[k], "bytes": v} for k, v in lang_bytes.items()),
        key=lambda x: -x["bytes"],
    )
    return {
        "sample": False,
        "name": u.get("name"),
        "followers": u["followers"]["totalCount"],
        "repo_count": u["repositories"]["totalCount"],
        "stars": stars,
        "languages": langs,
        "repos": repos,
        "weeks": weeks,
        "total_contributions": cal["totalContributions"],
    }


def fetch_codeforces(handle: str) -> dict | None:
    try:
        r = http_json(f"https://codeforces.com/api/user.info?handles={handle}")
        if r.get("status") == "OK":
            u = r["result"][0]
            return {"rating": u.get("rating"), "max_rating": u.get("maxRating"), "rank": u.get("rank")}
    except Exception as e:  # network trouble must not break the whole render
        print(f"codeforces fetch failed: {e}", file=sys.stderr)
    return None


def load_data(cfg: dict, offline: bool) -> dict:
    token = os.environ.get("GITHUB_TOKEN")
    snap = json.loads(SNAPSHOT_PATH.read_text()) if SNAPSHOT_PATH.exists() else None
    if not offline and token:
        resp = http_json("https://api.github.com/graphql", {"query": GQL, "variables": {"login": cfg["username"]}}, token)
        data = normalize_github(resp)
        handle = cfg.get("competitive", {}).get("codeforces_handle")
        if handle:
            data["codeforces"] = fetch_codeforces(handle) or (snap or {}).get("codeforces")
        data["generated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT_PATH.write_text(json.dumps(data, indent=1))
        return data
    if snap is None:
        sys.exit("No GITHUB_TOKEN and no data/snapshot.json: nothing to render from.")
    if not offline:
        print("GITHUB_TOKEN not set: rendering from data/snapshot.json", file=sys.stderr)
    return snap


# ----------------------------------------------------------------------------
# Metrics
# ----------------------------------------------------------------------------
def calendar_metrics(weeks: list[list[dict]]) -> dict:
    days = [d for w in weeks for d in w]
    counts = [d["count"] for d in days]
    active = sum(1 for c in counts if c > 0)
    longest = run = 0
    for c in counts:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    # current streak: today may still be empty, so allow it to be 0
    i = len(counts) - 1
    if i >= 0 and counts[i] == 0:
        i -= 1
    cur = 0
    while i >= 0 and counts[i] > 0:
        cur += 1
        i -= 1
    best = max(days, key=lambda d: d["count"]) if days else {"date": "", "count": 0}
    weekly = [sum(d["count"] for d in w) for w in weeks]
    return {
        "total": sum(counts),
        "active": active,
        "longest": longest,
        "current": cur,
        "best_day": best,
        "weekly": weekly,
    }


def nice_date(iso: str) -> str:
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.day} {d.strftime('%b %Y')}"


# ----------------------------------------------------------------------------
# Cards
# ----------------------------------------------------------------------------
def card_hero(cfg: dict, data: dict, langs: list[dict], updated: str) -> str:
    W, H = 1200, 440
    rnd = random.Random(cfg["username"])
    css = """
.orb1{transform-origin:950px 220px;animation:spin 38s linear infinite}
.orb2{transform-origin:950px 220px;animation:spinR 60s linear infinite}
.orb3{transform-origin:950px 220px;animation:spin 90s linear infinite}
.core{transform-origin:950px 220px;animation:pulse 4s ease-in-out infinite}
.tw{animation:twinkle 3s ease-in-out infinite}
.dot{animation:pulse 2s ease-in-out infinite}
.blink{animation:pulse 1s steps(2,start) infinite}
"""
    defs = frame_defs(W, H, 0.8, 0.45) + f"""
<linearGradient id="nameGrad" x1="0" x2="1">
  <stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#bcd4ff"/>
</linearGradient>
<radialGradient id="coreGrad">
  <stop offset="0" stop-color="{BLUE}" stop-opacity=".9"/>
  <stop offset=".6" stop-color="#2546a8" stop-opacity=".35"/>
  <stop offset="1" stop-color="{BG}" stop-opacity="0"/>
</radialGradient>
<linearGradient id="scan" x1="0" x2="1">
  <stop offset="0" stop-color="{BLUE}" stop-opacity="0"/>
  <stop offset=".5" stop-color="{BLUE}" stop-opacity=".8"/>
  <stop offset="1" stop-color="{BLUE}" stop-opacity="0"/>
</linearGradient>
<clipPath id="orbClip"><circle cx="950" cy="220" r="196"/></clipPath>
"""
    o = [svg_open(W, H, f"{cfg['name']} — profile banner", css, defs), frame(W, H, "", "", "", False)]

    # --- left column
    o.append(
        f'<g class="fi"><circle cx="54" cy="72" r="5" fill="{GREEN}" class="dot"/>'
        f'<text x="70" y="77" class="mono" font-size="14" letter-spacing="4" fill="{MUTED}">'
        f'{esc(cfg["location"].upper())}  ·  {esc(cfg.get("timezone_label", ""))}</text></g>'
    )
    name = cfg["name"]
    size = 60
    while text_w(name, size, bold=True) > 660 and size > 36:
        size -= 2
    o.append(
        f'<text x="48" y="158" class="sans fu" font-size="{size}" font-weight="700" fill="url(#nameGrad)" '
        f'letter-spacing="-1">{esc(name)}</text>'
    )

    # typing roles (SMIL so it works in every browser that renders the <img>)
    roles = cfg.get("roles", [])[:5]
    n = max(len(roles), 1)
    period = 4.0 * n
    tx, ty, fs = 82, 222, 26
    o.append(f'<text x="48" y="{ty}" class="mono" font-size="{fs}" fill="{GREEN}">&gt;</text>')
    for i, r in enumerate(roles):
        wfull = text_w(r, fs, mono=True) + 4
        a = i / n
        b = a + (1.3 / period)
        c = a + (3.3 / period)
        d = a + (3.7 / period)
        kt = ";".join(f"{k:.4f}" for k in [0, max(a, 0.0001), b, c, d, 1])
        vals = f"0;0;{wfull:.0f};{wfull:.0f};0;0"
        xs = f"{tx};{tx};{tx + wfull:.0f};{tx + wfull:.0f};{tx};{tx}"
        o.append(
            f'<clipPath id="role{i}"><rect x="{tx}" y="{ty - fs}" height="{fs + 10}" width="0">'
            f'<animate attributeName="width" values="{vals}" keyTimes="{kt}" dur="{period}s" repeatCount="indefinite"/>'
            f"</rect></clipPath>"
            f'<text x="{tx}" y="{ty}" class="mono" font-size="{fs}" fill="{BLUE}" clip-path="url(#role{i})">{esc(r)}</text>'
            f'<rect y="{ty - fs + 4}" width="13" height="{fs}" fill="{BLUE}" opacity="0">'
            f'<animate attributeName="x" values="{xs}" keyTimes="{kt}" dur="{period}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;1;1;1;0;0" keyTimes="{kt}" dur="{period}s" '
            f'calcMode="discrete" repeatCount="indefinite"/></rect>'
        )

    for j, line in enumerate(wrap(cfg.get("headline", ""), 58, 2)):
        o.append(
            f'<text x="48" y="{282 + j * 30}" class="sans fu" style="animation-delay:{.25 + j * .1:.2f}s" '
            f'font-size="20" fill="{MUTED}">{esc(line)}</text>'
        )

    cx = 48
    for k, chip in enumerate(cfg.get("chips", [])):
        cw = text_w(chip, 13, mono=True) + 30
        if cx + cw > 740:
            break
        o.append(
            f'<g class="fu" style="animation-delay:{.45 + k * .12:.2f}s">'
            f'<rect x="{cx}" y="352" width="{cw:.0f}" height="34" rx="17" fill="{PANEL}" stroke="{BORDER}"/>'
            f'<text x="{cx + cw / 2:.0f}" y="374" text-anchor="middle" class="mono" font-size="13" fill="{TEXT}">'
            f"{esc(chip)}</text></g>"
        )
        cx += cw + 10

    # --- right: orbital system
    o.append(f'<circle cx="950" cy="220" r="150" fill="url(#coreGrad)" opacity=".35"/>')
    for k in range(46):  # star field inside the orb
        ang, rad = rnd.uniform(0, 2 * math.pi), 190 * math.sqrt(rnd.random())
        x, y = 950 + rad * math.cos(ang), 220 + rad * math.sin(ang)
        o.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rnd.uniform(.6, 1.6):.1f}" fill="#c7d7ff" class="tw" '
            f'style="animation-delay:{rnd.uniform(0, 3):.2f}s;animation-duration:{rnd.uniform(2, 5):.1f}s"/>'
        )
    o.append(f'<circle cx="950" cy="220" r="196" fill="none" stroke="{BORDER}"/>')
    o.append(
        f'<g class="orb3"><circle cx="950" cy="220" r="186" fill="none" stroke="{VIOLET}" stroke-opacity=".5" '
        f'stroke-width="1.5" stroke-dasharray="120 60 30 90 200 140" /></g>'
    )
    palette = [l["color"] for l in langs[:6]] or [BLUE, VIOLET, GREEN]
    rings = [(70, "orb1", 3), (115, "orb2", 4), (158, "orb1", 5)]
    pi = 0
    for r, cls, count in rings:
        o.append(f'<circle cx="950" cy="220" r="{r}" fill="none" stroke="#2a3a5e" stroke-opacity=".7"/>')
        dots = []
        start = rnd.uniform(0, 360)
        for q in range(count):
            a = math.radians(start + q * 360 / count + rnd.uniform(-20, 20))
            col = palette[pi % len(palette)]
            pi += 1
            x, y = 950 + r * math.cos(a), 220 + r * math.sin(a)
            dots.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="9" fill="{col}" opacity=".18"/>'
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{col}"/>'
            )
        dur = {"orb1": 38 + r / 4, "orb2": 60 + r / 5}[cls]
        o.append(f'<g class="{cls}" style="animation-duration:{dur:.0f}s">{"".join(dots)}</g>')
    o.append(f'<circle cx="950" cy="220" r="44" fill="url(#coreGrad)" class="core"/>')
    o.append(f'<circle cx="950" cy="220" r="26" fill="{PANEL}" stroke="{BLUE}" stroke-opacity=".7"/>')
    o.append(
        f'<text x="950" y="226" text-anchor="middle" class="mono" font-size="16" font-weight="700" fill="{TEXT}">'
        f'{esc(cfg.get("initials", ""))}</text>'
    )
    # scan line sweeping the orb
    o.append(
        f'<g clip-path="url(#orbClip)"><rect x="754" y="219" width="392" height="2" fill="url(#scan)">'
        f'<animate attributeName="y" values="40;400;40" dur="9s" repeatCount="indefinite"/></rect></g>'
    )
    o.append(
        f'<text x="{W - 40}" y="{H - 24}" text-anchor="end" class="mono" font-size="12" fill="{DIM}">'
        f'@{esc(cfg["username"].lower())}</text>'
    )
    o.append("</svg>")
    return "\n".join(o)


def card_stats(cfg: dict, data: dict, m: dict, updated: str) -> str:
    W, H = 1200, 370
    tiles = [
        (fmt_int(m["total"]), "contributions · 1y", BLUE),
        (fmt_int(m["active"]), "active days", VIOLET),
        (f'{m["current"]}d', "current streak", GREEN),
        (f'{m["longest"]}d', "longest streak", GOLD),
        (fmt_int(data["repo_count"]), "public repos", BLUE),
    ]
    if cfg.get("show_stars"):
        tiles.append((fmt_int(data["stars"]), "stars earned", GOLD))
    if cfg.get("show_followers"):
        tiles.append((fmt_int(data["followers"]), "followers", VIOLET))
    defs = frame_defs(W, H, 0.15, 0.0) + f"""
<linearGradient id="area" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{BLUE}" stop-opacity=".45"/><stop offset="1" stop-color="{BLUE}" stop-opacity="0"/>
</linearGradient>
<linearGradient id="lineG" x1="0" x2="1">
  <stop offset="0" stop-color="{BLUE}"/><stop offset="1" stop-color="{VIOLET}"/>
</linearGradient>
<clipPath id="reveal"><rect x="0" y="0" width="0" height="{H}">
  <animate attributeName="width" from="0" to="{W}" dur="2.2s" begin=".3s" fill="freeze"
           calcMode="spline" keySplines=".2 .7 .2 1" keyTimes="0;1"/></rect></clipPath>
"""
    o = [svg_open(W, H, "GitHub activity summary", "", defs), frame(W, H, "Live signal", "Momentum, measured", updated, data.get("sample"))]
    n = len(tiles)
    tw = (W - 96) / n
    for i, (val, label, col) in enumerate(tiles):
        x = 48 + i * tw
        o.append(
            f'<g class="fu" style="animation-delay:{.1 + i * .1:.2f}s">'
            f'<circle cx="{x + 5:.0f}" cy="160" r="4" fill="{col}" class="dot" style="animation-delay:{i * .3:.1f}s"/>'
            f'<text x="{x + 18:.0f}" y="165" class="mono" font-size="12" letter-spacing="2.5" fill="{MUTED}">{esc(label.upper())}</text>'
            f'<text x="{x:.0f}" y="216" class="mono" font-size="44" fill="{TEXT}">{esc(val)}</text></g>'
        )
    # sparkline of weekly contributions
    wk = m["weekly"] or [0]
    top = max(wk) or 1
    x0, x1, y0, y1 = 48, W - 48, 262, 318
    step = (x1 - x0) / max(len(wk) - 1, 1)
    pts = [(x0 + i * step, y1 - (v / top) * (y1 - y0)) for i, v in enumerate(wk)]
    line = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = line + f" L{x1:.1f},{y1} L{x0},{y1} Z"
    o.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="{BORDER}"/>')
    o.append(
        f'<g clip-path="url(#reveal)"><path d="{area}" fill="url(#area)"/>'
        f'<path d="{line}" fill="none" stroke="url(#lineG)" stroke-width="2" stroke-linejoin="round"/></g>'
    )
    bi = max(range(len(wk)), key=lambda i: wk[i])
    bx, by = pts[bi]
    o.append(
        f'<g class="fi" style="animation-delay:2s"><circle cx="{bx:.1f}" cy="{by:.1f}" r="4" fill="{TEXT}"/>'
        f'<text x="{bx + (10 if bi < len(wk) * .8 else -10):.1f}" y="{by + 4:.1f}" text-anchor="{'start' if bi < len(wk) * .8 else 'end'}" class="mono" font-size="11" fill="{MUTED}">'
        f"peak week · {wk[bi]}</text></g>"
    )
    o.append("</svg>")
    return "\n".join(o)


def card_calendar(cfg: dict, data: dict, m: dict, updated: str) -> str:
    W, H = 1200, 380
    weeks = data["weeks"]
    ncol = len(weeks)
    x0, y0 = 60, 170
    dx = (W - 120) / max(ncol - 1, 1)
    dy = 23
    counts = sorted({d["count"] for w in weeks for d in w if d["count"] > 0})
    top = max(counts) if counts else 1
    hot = sorted((d["count"], d["date"]) for w in weeks for d in w)[-6:]
    hot_dates = {d for c, d in hot if c > 0}
    defs = frame_defs(W, H, 0.9, 0.9) + f"""
<radialGradient id="halo"><stop offset="0" stop-color="#9ec5ff" stop-opacity=".9"/>
<stop offset="1" stop-color="#9ec5ff" stop-opacity="0"/></radialGradient>"""
    o = [svg_open(W, H, "Contribution calendar", "", defs), frame(W, H, "Contribution field", "Every day leaves a trace", updated, data.get("sample"))]

    def colour(t: float) -> str:  # dim blue -> blue -> lavender -> white
        stops = [(0, (0x2a, 0x3d, 0x6e)), (0.45, (0x60, 0xa5, 0xfa)), (0.8, (0xa7, 0x8b, 0xfa)), (1, (0xf1, 0xf5, 0xff))]
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if t <= b:
                k = (t - a) / (b - a)
                return "#" + "".join(f"{round(ca[i] + (cb[i] - ca[i]) * k):02x}" for i in range(3))
        return "#f1f5ff"

    last_month = None
    for ci, w in enumerate(weeks):
        x = x0 + ci * dx
        first = dt.date.fromisoformat(w[0]["date"])
        if first.month != last_month and first.day <= 7 and ci < ncol - 2:
            o.append(f'<text x="{x:.1f}" y="{y0 - 22}" class="mono" font-size="11" fill="{DIM}">{first.strftime("%b")}</text>')
            last_month = first.month
        elif last_month is None:
            last_month = first.month
        col = []
        for d in w:
            ri = dt.date.fromisoformat(d["date"]).isoweekday() % 7  # Sunday = 0
            y = y0 + ri * dy
            c = d["count"]
            if c == 0:
                col.append(f'<circle cx="{x:.1f}" cy="{y}" r="1.7" fill="#22304f"/>')
                continue
            t = math.sqrt(c / top)
            r = 2.8 + 4.6 * t
            if d["date"] in hot_dates:
                col.append(
                    f'<circle cx="{x:.1f}" cy="{y}" r="{r * 2.6:.1f}" fill="url(#halo)" class="tw" '
                    f'style="animation-delay:{(ci % 7) * .4:.1f}s"/>'
                )
            col.append(f'<circle cx="{x:.1f}" cy="{y}" r="{r:.1f}" fill="{colour(t)}"/>')
        o.append(f'<g class="fi" style="animation-delay:{ci * .018:.3f}s">{"".join(col)}</g>')
    bd = m["best_day"]
    summary = (
        f'{fmt_int(m["total"])} contributions  ·  {m["active"]} active days  ·  '
        f'longest streak {m["longest"]} days'
    )
    if bd["count"]:
        summary += f'  ·  busiest day {bd["count"]} on {nice_date(bd["date"])}'
    o.append(f'<text x="48" y="{H - 24}" class="mono" font-size="12" fill="{MUTED}">{esc(summary)}</text>')
    o.append("</svg>")
    return "\n".join(o)


def card_languages(cfg: dict, langs: list[dict], updated: str, sample: bool) -> str:
    W, H = 1200, 300
    total = sum(l["bytes"] for l in langs) or 1
    items = [dict(l, pct=l["bytes"] / total * 100) for l in langs]
    main = [l for l in items if l["pct"] >= 0.8][:8]
    rest = 100 - sum(l["pct"] for l in main)
    if rest > 0.05:
        main.append({"name": "Other", "color": "#4b5563", "pct": rest})
    defs = frame_defs(W, H, 0.1, 1.0) + f"""
<clipPath id="bar"><rect x="48" y="150" height="16" rx="8" width="0">
  <animate attributeName="width" from="0" to="{W - 96}" dur="1.6s" begin=".2s" fill="freeze"
           calcMode="spline" keySplines=".2 .7 .2 1" keyTimes="0;1"/></rect></clipPath>"""
    o = [svg_open(W, H, "Languages across public repositories", "", defs),
         frame(W, H, "Technology spectrum", "What the code is made of", updated, sample)]
    x, bw = 48.0, W - 96
    segs = []
    for l in main:
        w = bw * l["pct"] / 100
        segs.append(f'<rect x="{x:.1f}" y="150" width="{w + .5:.1f}" height="16" fill="{l["color"]}"/>')
        x += w
    o.append(f'<rect x="48" y="150" width="{bw}" height="16" rx="8" fill="{PANEL}"/>')
    o.append(f'<g clip-path="url(#bar)">{"".join(segs)}</g>')
    cols = 4
    cw = bw / cols
    for i, l in enumerate(main):
        cx, cy = 48 + (i % cols) * cw, 210 + (i // cols) * 34
        pct = f'{l["pct"]:.1f}%' if l["pct"] < 10 else f'{l["pct"]:.0f}%'
        o.append(
            f'<g class="fu" style="animation-delay:{.5 + i * .08:.2f}s">'
            f'<circle cx="{cx + 6:.0f}" cy="{cy - 5}" r="6" fill="{l["color"]}"/>'
            f'<text x="{cx + 22:.0f}" y="{cy}" class="sans" font-size="17" fill="{TEXT}">{esc(l["name"])}</text>'
            f'<text x="{cx + 22 + text_w(l["name"], 17) + 10:.0f}" y="{cy}" class="mono" font-size="14" fill="{MUTED}">{pct}</text></g>'
        )
    o.append("</svg>")
    return "\n".join(o)


def card_project(idx: int, spec: dict, repo: dict | None, cfg: dict, updated: str) -> str:
    W, H = 590, 230
    name = spec["repo"]
    repo = repo or {}
    desc = spec.get("blurb") or repo.get("description") or ""
    lang, color = repo.get("language"), repo.get("color") or DIM
    defs = frame_defs(W, H, 1.0, 0.0) + f"""
<linearGradient id="shine" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>
<stop offset=".5" stop-color="#fff" stop-opacity=".06"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"""
    css = f".sw{{animation:sweep 7s ease-in-out infinite;animation-delay:{idx * .9:.1f}s}}"
    o = [svg_open(W, H, f"{name} — featured project", css, defs)]
    o.append(frame(W, H, "", "", "", False))
    o.append(f'<g clip-path="url(#card)"><rect class="sw" x="0" y="0" width="{W * .5:.0f}" height="{H}" fill="url(#shine)"/></g>')
    o.append(
        f'<text x="36" y="48" class="mono fi" font-size="12" letter-spacing="3" fill="{MUTED}">'
        f'{idx + 1:02d} · {esc(spec.get("tag", "featured").upper())}</text>'
    )
    o.append(f'<text x="{W - 36}" y="50" text-anchor="end" class="sans" font-size="20" fill="{BLUE}">↗</text>')
    size = 26
    while text_w(name, size, bold=True) > W - 80 and size > 16:
        size -= 1
    o.append(f'<text x="36" y="92" class="sans fu" font-size="{size}" font-weight="700" fill="{TEXT}">{esc(name)}</text>')
    for j, line in enumerate(wrap(desc, 62, 3)):
        o.append(
            f'<text x="36" y="{126 + j * 23}" class="sans fu" style="animation-delay:{.15 + j * .06:.2f}s" '
            f'font-size="15.5" fill="{MUTED}">{esc(line)}</text>'
        )
    meta_x = 36
    if lang:
        o.append(f'<circle cx="{meta_x + 6}" cy="{H - 31}" r="6" fill="{color}"/>')
        o.append(f'<text x="{meta_x + 20}" y="{H - 26}" class="mono" font-size="13" fill="{TEXT}">{esc(lang)}</text>')
        meta_x += 20 + text_w(lang, 13, mono=True) + 22
    if cfg.get("show_stars") and repo.get("stars") is not None:
        o.append(f'<text x="{meta_x}" y="{H - 26}" class="mono" font-size="13" fill="{GOLD}">★ {repo["stars"]}</text>')
        meta_x += 60
    if repo.get("pushed_at"):
        d = dt.date.fromisoformat(repo["pushed_at"][:10])
        o.append(
            f'<text x="{W - 36}" y="{H - 26}" text-anchor="end" class="mono" font-size="12" fill="{DIM}">'
            f'updated {d.strftime("%b %Y")}</text>'
        )
    o.append("</svg>")
    return "\n".join(o)


def card_competitive(cfg: dict, data: dict, updated: str) -> str:
    W, H = 590, 370
    comp = cfg.get("competitive", {})
    cf = data.get("codeforces") or {}
    rating = cf.get("rating") or comp.get("codeforces_rating_fallback")
    o = [svg_open(W, H, "Competitive programming record", "", frame_defs(W, H, 0.0, 0.0)),
         frame(W, H, "Competitive programming", "", updated, False)]
    o.append(f'<text x="48" y="128" class="mono fu" font-size="58" fill="{TEXT}">{esc(rating or "")}</text>')
    sub = "CODEFORCES RATING"
    if cf.get("max_rating"):
        sub += f'  ·  MAX {cf["max_rating"]}'
    if cf.get("rank"):
        sub += f'  ·  {cf["rank"].upper()}'
    o.append(f'<text x="50" y="156" class="mono fi" font-size="12" letter-spacing="2.5" fill="{GOLD}">{esc(sub)}</text>')
    o.append(f'<line x1="48" y1="180" x2="{W - 48}" y2="180" stroke="{BORDER}" stroke-dasharray="10 12"/>')
    for i, h in enumerate(comp.get("highlights", [])[:4]):
        y = 216 + i * 30
        mark = h.get("mark", "")
        o.append(
            f'<g class="fu" style="animation-delay:{.2 + i * .1:.2f}s">'
            f'<rect x="48" y="{y - 17}" width="38" height="22" rx="6" fill="{PANEL}" stroke="{GOLD}" stroke-opacity=".6"/>'
            f'<text x="67" y="{y - 1}" text-anchor="middle" class="mono" font-size="12" font-weight="700" fill="{GOLD}">{esc(mark)}</text>'
            f'<text x="100" y="{y}" class="sans" font-size="15" fill="{TEXT}">{esc(wrap(h["text"], 54, 1)[0])}</text></g>'
        )
    o.append("</svg>")
    return "\n".join(o)


def card_now(cfg: dict, updated: str) -> str:
    W, H = 590, 370
    o = [svg_open(W, H, "Current focus and long-term goals", "", frame_defs(W, H, 1.0, 1.0)),
         frame(W, H, "Now", "", updated, False)]
    y = 100
    for i, t in enumerate(cfg.get("now", [])[:3]):
        o.append(
            f'<g class="fu" style="animation-delay:{.1 + i * .1:.2f}s">'
            f'<circle cx="54" cy="{y - 5}" r="5" fill="{GREEN}" class="dot" style="animation-delay:{i * .5:.1f}s"/>'
            f'<text x="72" y="{y}" class="sans" font-size="16" fill="{TEXT}">{esc(wrap(t, 56, 1)[0])}</text></g>'
        )
        y += 32
    y += 18
    if cfg.get("north_star"):
        o.append(f'<line x1="48" y1="{y - 22}" x2="{W - 48}" y2="{y - 22}" stroke="{BORDER}" stroke-dasharray="10 12"/>')
        o.append(f'<text x="48" y="{y + 10}" class="mono fi" font-size="13" letter-spacing="4" fill="{MUTED}">NORTH STAR</text>')
    y += 50
    for i, t in enumerate(cfg.get("north_star", [])[:3]):
        o.append(
            f'<g class="fu" style="animation-delay:{.4 + i * .1:.2f}s">'
            f'<path d="M54 {y - 14} l3.2 6.6 7.2 1 -5.2 5 1.3 7.2 -6.5 -3.4 -6.5 3.4 1.3 -7.2 -5.2 -5 7.2 -1z" '
            f'fill="{VIOLET}" class="tw" style="animation-delay:{i * .8:.1f}s"/>'
            f'<text x="76" y="{y}" class="sans" font-size="16" fill="{TEXT}">{esc(wrap(t, 54, 1)[0])}</text></g>'
        )
        y += 32
    o.append("</svg>")
    return "\n".join(o)


def update_readme_projects(cfg: dict, data: dict) -> None:
    """Rewrite the block between the projects markers so README links match the config."""
    readme = ROOT / "README.md"
    start, end = "<!-- projects:start -->", "<!-- projects:end -->"
    if not readme.exists():
        return
    text = readme.read_text()
    if start not in text or end not in text:
        return
    cells = []
    for i, spec in enumerate(cfg.get("featured", [])):
        repo = data["repos"].get(spec["repo"]) or {}
        url = repo.get("url") or f'https://github.com/{cfg["username"]}/{spec["repo"]}'
        cells.append(f'<a href="{url}"><img src="assets/project-{i + 1}.svg" width="49%" alt="{esc(spec["repo"])}"></a>')
    rows = []
    for k in range(0, len(cells), 2):
        rows.append('<p align="center">\n  ' + "\n  ".join(cells[k:k + 2]) + "\n</p>")
    block = start + "\n" + "\n".join(rows) + "\n" + end
    head, rest = text.split(start, 1)
    readme.write_text(head + block + rest.split(end, 1)[1])


# ----------------------------------------------------------------------------
def main() -> None:
    offline = "--offline" in sys.argv
    cfg = json.loads(CONFIG_PATH.read_text())
    data = load_data(cfg, offline)
    m = calendar_metrics(data["weeks"])
    excl = set(cfg.get("exclude_languages", []))
    langs = [l for l in data["languages"] if l["name"] not in excl]
    updated = nice_date(data.get("generated_at") or dt.date.today().isoformat())

    ASSETS.mkdir(exist_ok=True)
    out = {
        "hero.svg": card_hero(cfg, data, langs, updated),
        "stats.svg": card_stats(cfg, data, m, updated),
        "calendar.svg": card_calendar(cfg, data, m, updated),
        "languages.svg": card_languages(cfg, langs, updated, data.get("sample", False)),
        "competitive.svg": card_competitive(cfg, data, updated),
        "now.svg": card_now(cfg, updated),
    }
    for i, spec in enumerate(cfg.get("featured", [])):
        out[f"project-{i + 1}.svg"] = card_project(i, spec, data["repos"].get(spec["repo"]), cfg, updated)
    # remove project cards that are no longer in the config
    for old in ASSETS.glob("project-*.svg"):
        if old.name not in out:
            old.unlink()
    for name, svg in out.items():
        (ASSETS / name).write_text(svg)
    update_readme_projects(cfg, data)
    print(f"wrote {len(out)} cards to {ASSETS.relative_to(ROOT)}/ "
          f"(total={m['total']} active={m['active']} streak={m['current']}/{m['longest']})")


if __name__ == "__main__":
    main()
