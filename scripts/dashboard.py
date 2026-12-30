"""Draw the dashboard shown on my GitHub profile: a little room that fills up.

    GITHUB_TOKEN=... python scripts/dashboard.py dashboard.svg

Each project of someone else's that merges one of my pull requests brings one new
thing into the room, and the light outside follows the time in India. Standard
library only. If GitHub can't be reached the script fails before it writes
anything, so the profile keeps the last good image.
"""

import html
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOGIN = os.environ.get("DASHBOARD_LOGIN", "surabhimuddan")
EXCLUDE = set()  # "owner/repo" names to leave out, for example a team project
IST = timezone(timedelta(hours=5, minutes=30))

ROOT = Path(__file__).resolve().parent.parent
GLYPHS = json.loads((ROOT / "assets" / "glyphs" / "glyphs.json").read_text())

WIDTH, HEIGHT = 840, 624
INK, SOFT, LINE = "#4a3b32", "#7d6b5f", "#e8ded0"
PEN = "#5b4334"  # the brown outline around everything in the room

# ---------------------------------------------------------------- GitHub data


def api(path, **params):
    request = urllib.request.Request(
        f"https://api.github.com/{path}?{urllib.parse.urlencode(params)}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "profile-dashboard"})
    if token := os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_pulls():
    """Every pull request as (repository, state, merge time). Search stops at 1,000."""
    pulls, query = [], f"author:{LOGIN} -user:{LOGIN} is:pr is:public"
    for page in range(1, 11):
        data = api("search/issues", q=query, sort="created", order="desc", per_page=100, page=page)
        if data["incomplete_results"]:
            raise SystemExit("GitHub returned partial results; keeping the current dashboard.")
        for item in data["items"]:
            repo = item["repository_url"].split("/repos/")[1]
            merged = item["pull_request"]["merged_at"]
            if repo not in EXCLUDE:
                pulls.append((repo, "merged" if merged else item["state"], merged))
        if len(data["items"]) < 100:
            break
    return pulls


def fetch_languages(repos):
    languages, repos = set(), sorted(repos)
    for start in range(0, len(repos), 5):  # search queries have a length limit
        try:
            data = api("search/repositories", q=" ".join(f"repo:{r}" for r in repos[start:start + 5]))
        except urllib.error.HTTPError as error:
            if error.code != 422:  # 422: none of these repositories is visible any more
                raise
            continue
        languages.update(r["language"] for r in data["items"] if r["language"])
    return languages


def projects_in_order(pulls):
    """Projects by their first merge, so each one keeps the thing it brought."""
    first = {}
    for repo, state, merged in pulls:
        if state == "merged":
            first[repo] = min(merged, first.get(repo, merged))
    return sorted(first, key=lambda repo: (first[repo], repo))


# -------------------------------------------------------------------- drawing


def measure(content, size):
    return sum(GLYPHS.get(c, GLYPHS["?"])[0] for c in content) * size / 1000


def text(x, y, content, size, fill, anchor="start", limit=None):
    """Text as outlines, so it looks the same on every device. `limit` shrinks it to fit."""
    if limit:
        size = min(size, size * limit / max(measure(content, size), 1))
    scale, pen, glyphs = size / 1000, 0, []
    for char in content:
        advance, path = GLYPHS.get(char, GLYPHS["?"])
        if path:
            glyphs.append(f'<path transform="translate({pen})" d="{path}"/>')
        pen += advance
    x -= {"start": 0, "middle": 0.5, "end": 1}[anchor] * pen * scale
    return f'<g fill="{fill}" transform="translate({x:.1f} {y}) scale({scale:.4f})">{"".join(glyphs)}</g>'


def shape(d, fill, stroke=PEN, width=1.4, extra=""):
    return f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round" {extra}/>'


def oval(cx, cy, rx, ry, fill, stroke=PEN, width=1.4, extra=""):
    return f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" {extra}/>'


def rect(x, y, w, h, fill, r=0, stroke=PEN, width=1.4, extra=""):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w}" height="{h}" rx="{r}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{width}" {extra}/>')


def moving(kind, content, delay=0, duration=None):
    """Wrap something in a CSS animation. Negative delays keep copies out of step."""
    style = f"animation-delay:{delay}s" + (f";animation-duration:{duration}s" if duration else "")
    return f'<g class="{kind}" style="{style}">{content}</g>'


# The room: x runs down to the right along one wall, y down to the left along the other.
CX, CY, SIDE, TALL = 300, 322, 260, 205


def iso(x, y, z=0):
    return CX + x - y, CY + (x + y) / 2 - z


def face(*points, fill, **kw):
    return shape("M" + "L".join("{:.1f} {:.1f}".format(*iso(*p)) for p in points) + "Z", fill, **kw)


def box(x, y, z, dx, dy, dz, top, left, right):
    return (face((x, y + dy, z), (x + dx, y + dy, z), (x + dx, y + dy, z + dz), (x, y + dy, z + dz), fill=left)
            + face((x + dx, y, z), (x + dx, y + dy, z), (x + dx, y + dy, z + dz), (x + dx, y, z + dz), fill=right)
            + face((x, y, z + dz), (x + dx, y, z + dz), (x + dx, y + dy, z + dz), (x, y + dy, z + dz), fill=top))


def on_left_wall(content):
    """Draw flat on the left wall: u runs right from the front edge, v runs down from the top."""
    return f'<g transform="matrix(1 -.5 0 1 {CX - SIDE} {CY + SIDE / 2 - TALL})">{content}</g>'


def on_right_wall(content):
    """Draw flat on the right wall: u runs right from the corner, v runs down from the top."""
    return f'<g transform="matrix(1 .5 0 1 {CX} {CY - TALL})">{content}</g>'


# ----------------------------------------------------------------- time of day

SKIES = {
    #            sky top    sky bottom  far hill   near hill  cloud      room shade  opacity  sunbeam    opacity
    "morning": ("#8ecbe8", "#ffe3c4", "#a9cf9b", "#7fb574", "#fff7ee", "#ffb37a", .08, "#ffd9a0", .30),
    "day":     ("#4fa9e0", "#cdeefa", "#94c878", "#62a752", "#ffffff", "#ffffff", 0, "#fff1b8", .28),
    "evening": ("#7f8fd0", "#ffb98a", "#b08d86", "#76755c", "#ffdcc8", "#e8693f", .14, "#ff9f5e", .34),
    "night":   ("#152247", "#40598f", "#2c4260", "#1d3040", "#5c6f9d", "#17224a", .38, "#9db8ff", .10),
}


def phase(hour):
    if 5 <= hour < 8:
        return "morning"
    if 8 <= hour < 17:
        return "day"
    if 17 <= hour < 19:
        return "evening"
    return "night"


# ------------------------------------------------------------- the room itself


def walls():
    out = face((0, 0, 0), (0, SIDE, 0), (0, SIDE, TALL), (0, 0, TALL), fill="#f6e6c8")
    out += face((0, 0, 0), (SIDE, 0, 0), (SIDE, 0, TALL), (0, 0, TALL), fill="#fbf0d8")
    for y in range(26, SIDE, 26):  # faded wallpaper stripes
        out += face((0, y, 34), (0, y + 9, 34), (0, y + 9, TALL - 4), (0, y, TALL - 4), fill="#f0dcb6", width=0)
    for x in range(26, SIDE, 26):
        out += face((x, 0, 34), (x + 9, 0, 34), (x + 9, 0, TALL - 4), (x, 0, TALL - 4), fill="#f5e5c3", width=0)
    out += face((0, 0, 0), (0, SIDE, 0), (0, SIDE, 30), (0, 0, 30), fill="#a9bf9d")
    out += face((0, 0, 0), (SIDE, 0, 0), (SIDE, 0, 30), (0, 0, 30), fill="#bccfac")
    return out


def floor():
    out = face((0, 0, 0), (SIDE, 0, 0), (SIDE, SIDE, 0), (0, SIDE, 0), fill="#d9a86c")
    for i, y in enumerate(range(0, SIDE, 26)):
        if i % 2:
            out += face((0, y, 0), (SIDE, y, 0), (SIDE, y + 26, 0), (0, y + 26, 0), fill="#d19d61", width=0)
        seam = (i * 97 + 40) % (SIDE - 40) + 20
        out += shape("M{:.0f} {:.0f}L{:.0f} {:.0f}".format(*iso(seam, y), *iso(seam, y + 26)), "none", "#a8754a", 1)
        out += shape("M{:.0f} {:.0f}L{:.0f} {:.0f}".format(*iso(0, y), *iso(SIDE, y)), "none", "#a8754a", .8)
    out += face((0, SIDE, 0), (SIDE, SIDE, 0), (SIDE, SIDE, -15), (0, SIDE, -15), fill="#a8754a")
    out += face((SIDE, 0, 0), (SIDE, SIDE, 0), (SIDE, SIDE, -15), (SIDE, 0, -15), fill="#8f603c")
    return out


def window(when):
    top, bottom, far, near, cloud = SKIES[when][:5]
    x, y, w, h = 62, 30, 150, 112
    view = rect(x, y, w, h, "url(#sky)", stroke="none")
    if when == "night":
        view += oval(x + 116, y + 26, 13, 13, "#fdf3c4", "none")
        view += oval(x + 122, y + 22, 11, 11, top, "none")
        for i, (sx, sy) in enumerate([(14, 14), (42, 30), (66, 10), (90, 40), (26, 46), (140, 52), (78, 26)]):
            view += moving("twinkle", oval(x + sx, y + sy, 1.6, 1.6, "#fff8dc", "none"), -i * .7)
    else:
        sun = {"morning": (118, 58), "day": (122, 22), "evening": (30, 64)}[when]
        view += oval(x + sun[0], y + sun[1], 11, 11, "#fff0a8" if when == "day" else "#ffd27a", "none")
    # Towering summer clouds, drifting.
    puff = "".join(oval(cx, cy, r, r, cloud, "none") for cx, cy, r in
                   [(0, 0, 14), (18, -10, 17), (36, -1, 13), (20, 4, 15), (-13, 5, 9), (48, 5, 8)])
    for i, (cy, scale, seconds) in enumerate([(52, 1, 70), (28, .55, 100), (66, .7, 85)]):
        view += moving("drift", f'<g transform="translate({x} {y + cy}) scale({scale})">{puff}</g>',
                       -seconds * (.15 + .3 * i), seconds)
    view += shape(f"M{x} {y + 82}Q{x + 40} {y + 52} {x + 92} {y + 78}T{x + w} {y + 70}V{y + h}H{x}Z", far, "none")
    view += shape(f"M{x} {y + 96}Q{x + 52} {y + 78} {x + 100} {y + 96}T{x + w} {y + 90}V{y + h}H{x}Z", near, "none")
    # One big tree on the hill.
    leaves = "".join(oval(x + cx, y + cy, r, r, "#3f7d4a" if when != "night" else "#14262c", "none") for cx, cy, r in
                     [(34, 68, 13), (24, 77, 10), (45, 76, 11), (34, 80, 12)])
    view += rect(x + 32, y + 82, 4, 16, "#6b4a35", stroke="none") + moving("sway", leaves, -1)
    if when == "night":
        for i, (fx, fy) in enumerate([(70, 96), (104, 88), (130, 100), (56, 84)]):
            view += moving("fly", oval(x + fx, y + fy, 2, 2, "#e9ff8a", "none"), -i * 1.9)
    out = f'<clipPath id="pane"><rect x="{x}" y="{y}" width="{w}" height="{h}"/></clipPath>'
    out += f'<g clip-path="url(#pane)">{view}</g>'
    frame = "#8a5a3b"
    out += rect(x, y, w, h, "none", stroke=PEN, width=9) + rect(x, y, w, h, "none", stroke=frame, width=6)
    out += shape(f"M{x + w / 2} {y}V{y + h}M{x} {y + h / 2}H{x + w}", "none", frame, 4)
    out += rect(x - 10, y + h, w + 20, 9, "#a9714a", 2)
    # Curtains, moving in the breeze.
    for side, at in ((1, x - 8), (-1, x + w + 8)):
        curtain = shape(f"M{at} {y - 8}h{side * 26}q{-side * 4} 44 {-side * 18} 66q{side * 6} 30 {side * 10} 56"
                        f"q{-side * 12} 8 {-side * 18} -2Z", "#e8917c")
        curtain += shape(f"M{at + side * 9} {y - 4}q{side * 2} 40 {-side * 3} 62", "none", "#c96f5f", 2)
        out += moving("breeze", curtain, 0 if side > 0 else -2)
    out += rect(x - 16, y - 13, w + 32, 6, frame, 3)
    return on_right_wall(out)


def sunbeam(when):
    color, opacity = SKIES[when][7:9]
    beam = face((70, 0, 62), (200, 0, 62), (232, 170, 0), (92, 170, 0), fill=color, width=0)
    motes = ""
    for i, (mx, my) in enumerate([(320, 300), (356, 344), (338, 372), (390, 366), (372, 322), (302, 340)]):
        motes += moving("mote", oval(mx, my, 1.6, 1.6, "#fffbe0", "none"), -i * 1.6)
    return f'<g opacity="{opacity}">{beam}</g>{motes}'


def rug():
    x, y = iso(132, 140)
    return (oval(x, y, 118, 59, "#c8655a") + oval(x, y, 96, 48, "#f1d9a7", "none")
            + oval(x, y, 74, 37, "#6f9d8f", "none") + oval(x, y, 46, 23, "#f1d9a7", "none"))


def desk():
    out = ""
    for x, y in ((62, 16), (168, 16), (62, 62), (168, 62)):
        out += box(x, y, 0, 7, 7, 56, "#8a5a3b", "#9a6844", "#7c4f33")
    out += box(56, 10, 56, 126, 64, 7, "#c58b5a", "#a9714a", "#8f5c3a")
    # Laptop with a few lines of code on screen.
    out += box(96, 30, 63, 42, 28, 3, "#d8d5ce", "#bcb8b0", "#a5a199")
    out += face((96, 32, 66), (138, 32, 66), (138, 32, 98), (96, 32, 98), fill="#3c4a57")
    for i, (start, length, color) in enumerate([(4, 16, "#f6c177"), (10, 22, "#9ccfd8"), (10, 14, "#c4e6a8"),
                                                (4, 9, "#ebbcba")]):
        line = "M{:.0f} {:.0f}L{:.0f} {:.0f}".format(*iso(96 + start, 32, 92 - i * 7), *iso(96 + start + length, 32, 92 - i * 7))
        out += moving("type", shape(line, "none", color, 2.4), -i * .9)
    # A mug, steaming.
    mx, my = iso(162, 44, 63)
    out += shape(f"M{mx + 7} {my - 11}q9 0 7 7t-9 5", "none", PEN, 2.4)
    out += shape(f"M{mx - 8} {my - 13}v10q0 6 8 6t8-6v-10Z", "#7fb0c4") + oval(mx, my - 13, 8, 3.4, "#6b4a35")
    for i, dx in enumerate((-3, 3)):
        out += moving("steam", shape(f"M{mx + dx} {my - 19}q-6-7 0-13t0-13", "none", "#ffffff", 2.6,
                                     'stroke-linecap="round"'), -i * 1.3)
    # An open sketchbook and a pencil.
    out += face((64, 36, 64), (84, 30, 64), (90, 56, 64), (70, 62, 64), fill="#fffaf0")
    out += shape("M{:.0f} {:.0f}q8-9 13-1t-4 7".format(*iso(72, 44, 64)), "none", PEN, 1.1)
    out += shape("M{:.0f} {:.0f}L{:.0f} {:.0f}".format(*iso(62, 62, 65), *iso(82, 68, 65)), "none", "#e0a13a", 3)
    return out


def cushion():
    x, y = iso(214, 118)
    return oval(x, y - 6, 27, 14, "#8aa4cf") + oval(x, y - 9, 20, 9, "#9db6dd", "none") + oval(x, y - 9, 3, 2, PEN, "none")


# ------------------------------------------- the things that projects bring in


def cat():
    x, y = iso(150, 158)
    body = oval(x, y - 14, 30, 19, "#f0a35e")
    body += shape(f"M{x - 4} {y - 32}q6 8 2 15M{x + 9} {y - 30}q6 7 3 14", "none", "#d27f3c", 4)
    head = shape(f"M{x - 36} {y - 20}l-2-18l13 8q6-2 11 0l12-9l0 19q2 17-17 17t-17-17Z", "#f7b777")
    head += shape(f"M{x - 28} {y - 17}q4 3 8 0M{x - 13} {y - 17}q4 3 8 0", "none", PEN, 1.6)
    head += shape(f"M{x - 19} {y - 12}l2 2l2-2M{x - 36} {y - 11}l-10-2M{x - 36} {y - 8}l-9 2M{x + 1} {y - 11}l9-2", "none", PEN, 1)
    tail = shape(f"M{x + 24} {y - 8}q20 4 12 -14", "none", PEN, 10, 'stroke-linecap="round"')
    tail += shape(f"M{x + 24} {y - 8}q20 4 12 -14", "none", "#f0a35e", 7.4, 'stroke-linecap="round"')
    zs = "".join(moving("snore", text(x - 2 + i * 9, y - 38 - i * 7, "z", 15 + i * 4, SOFT), -i * 1.3) for i in range(2))
    return oval(x, y, 36, 11, "#000", "none", extra='opacity=".12"') + moving("flick", tail) + moving("breathe", body + head) + zs


def plant():
    x, y = iso(232, 34)
    leaf = "M0 0C-22-8-30-34-14-50C6-44 14-20 0 0Z"
    out = ""
    for i, (angle, scale) in enumerate([(-58, .85), (52, .95), (-22, 1.25), (20, 1.15), (0, 1.45), (80, .7)]):
        blade = shape(leaf, "#5f9e5b" if i % 2 else "#4c8a52") + shape("M-2-4Q-12-24-13-44", "none", "#a8d08d", 1.2)
        out += f'<g transform="translate({x:.0f} {y - 34:.0f}) rotate({angle}) scale({scale})">{moving("sway", blade, -i)}</g>'
    return (oval(x, y, 24, 9, "#000", "none", extra='opacity=".12"') + out
            + shape(f"M{x - 20} {y - 36}h40l-7 32q-13 7-26 0Z", "#d5764f") + rect(x - 23, y - 41, 46, 8, "#e08a62", 3))


def lamp():
    x, y = iso(28, 28)
    return (oval(x, y, 17, 7, "#7c5a44") + shape(f"M{x} {y}V{y - 120}", "none", PEN, 4)
            + shape(f"M{x - 24} {y - 112}l11-30h26l11 30q-24 8-48 0Z", "#ffd98a"))


def bookshelf():
    out = box(0, 112, 0, 34, 92, 116, "#b57d4f", "#9a6844", "#c58b5a")
    colors = ["#c8655a", "#5f8f9e", "#e7b85c", "#6f9d6a", "#8d6f9e", "#d98a5f"]
    for row, z in enumerate((10, 46, 82)):
        out += face((34, 117, z), (34, 199, z), (34, 199, z + 30), (34, 117, z + 30), fill="#6e4a33")
        y, i = 120, row * 2
        while y < 188:
            w, h = 7 + i * 5 % 5, 19 + i * 7 % 9
            out += face((34, y, z), (34, y + w, z), (34, y + w, z + h), (34, y, z + h), fill=colors[i % 6], width=1)
            y, i = y + w + (6 if i % 4 == 3 else 1), i + 1
    return out


def easel():
    x, y = iso(70, 238)
    out = oval(x, y, 30, 9, "#000", "none", extra='opacity=".12"')
    out += shape(f"M{x - 24} {y}L{x} {y - 104}L{x + 24} {y}M{x} {y - 104}L{x + 8} {y - 8}", "none", "#8a5a3b", 5)
    out += rect(x - 31, y - 96, 62, 48, "#fffaf0", 2)
    out += rect(x - 26, y - 91, 52, 24, "#a9dcf0", stroke="none")
    out += shape(f"M{x - 26} {y - 66}q14-18 28-4t24-6v23h-52Z", "#7fb574", "none")
    out += oval(x + 14, y - 82, 6, 6, "#ffd46b", "none") + rect(x - 34, y - 48, 68, 6, "#a9714a", 2)
    return out


def tea_table():
    x, y = iso(238, 192)
    out = oval(x, y + 2, 34, 12, "#000", "none", extra='opacity=".12"')
    out += shape(f"M{x - 24} {y - 22}v22M{x + 24} {y - 22}v22M{x} {y - 14}v24", "none", "#8a5a3b", 5)
    out += oval(x, y - 24, 36, 16, "#c58b5a")
    out += oval(x - 6, y - 34, 12, 10, "#7fa37a") + shape(f"M{x - 17} {y - 36}l-9-6M{x + 5} {y - 37}q12-2 6 8", "none", PEN, 2.6)
    out += oval(x - 6, y - 43, 4, 3, "#6d8f69") + shape(f"M{x + 12} {y - 30}h12v5q-6 6-12 0Z", "#fffaf0")
    out += moving("steam", shape(f"M{x + 18} {y - 34}q-5-6 0-11t0-11", "none", "#fff", 2.4), -.6)
    return out


def clock(now):
    hour = now.hour % 12 * 30 + now.minute * .5
    ticks = "".join(f'<path d="M0-19v4" transform="rotate({a})" stroke="{PEN}" stroke-width="1.6"/>' for a in range(0, 360, 90))
    hands = f'<path d="M0 0v-11" transform="rotate({hour:.0f})" stroke="{PEN}" stroke-width="3" stroke-linecap="round"/>'
    return on_left_wall(f'<g transform="translate(232 42)">{oval(0, 0, 24, 24, "#8a5a3b")}{oval(0, 0, 19, 19, "#fffaf0", "none")}'
                        f'{ticks}{hands}{moving("spin", shape("M0 0v-15", "none", "#c8655a", 1.6))}{oval(0, 0, 2.5, 2.5, PEN, "none")}</g>')


def vine():
    out = ""
    for i, (u, length) in enumerate([(12, 92), (32, 60), (52, 40)]):
        strand = shape(f"M{u} 2q9 {length / 3} -2 {length / 2}t4 {length / 2}", "none", "#4c8a52", 2)
        for k in range(1, int(length // 14) + 1):
            strand += oval(u + (6 if k % 2 else -4), k * 14, 6, 4, "#6faa63", width=1, extra=f'transform="rotate({k * 37 % 60 - 30} {u} {k * 14})"')
        out += moving("sway", strand, -i * 1.4)
    return on_left_wall(out)


def radio():
    out = box(4, 126, 116, 24, 46, 26, "#e8917c", "#c96f5f", "#d97d6b")
    out += face((28, 134, 121), (28, 150, 121), (28, 150, 137), (28, 134, 137), fill="#f6e6c8")
    x, y = iso(28, 162, 130)
    out += oval(x, y, 4, 5, "#f6e6c8") + shape("M{:.0f} {:.0f}l16-28".format(*iso(10, 132, 142)), "none", PEN, 2)
    for i in range(2):
        nx, ny = iso(24, 140 + i * 16, 152)
        out += moving("note", oval(nx, ny, 4, 3, PEN, "none") + shape(f"M{nx + 3.4} {ny}v-13q5 1 6 6", "none", PEN, 1.6), -i * 1.7)
    return out


def kite():
    flying = shape("M0-34L24 0L0 34L-24 0Z", "#6aa9c9") + shape("M0-34L24 0L0 0ZM0 0L-24 0L0 34Z", "#f4c45f")
    flying += shape("M0 34q-12 12 0 22t-4 24", "none", PEN, 1.4)
    for k, y in enumerate((46, 62)):
        flying += shape(f"M-4 {y}l-8-4v8ZM-4 {y}l8-4v8Z", "#c8655a", width=1)
    return on_left_wall(f'<g transform="translate(170 32) rotate(14) scale(.6)">{moving("sway", flying)}</g>')


ITEMS = [("a sleepy cat", cat), ("a big leafy plant", plant), ("a warm lamp", lamp), ("a bookshelf", bookshelf),
         ("an easel", easel), ("a pot of tea", tea_table), ("a wall clock", clock), ("a hanging vine", vine),
         ("a singing radio", radio), ("a paper kite", kite)]
DOTS = ["#f0a35e", "#5f9e5b", "#f2c14e", "#8d6f9e", "#5f8f9e", "#c8655a", "#8a5a3b", "#6faa63", "#e8917c", "#6aa9c9"]


def room(count, now, when):
    have = {name for name, _ in ITEMS[:count]}

    def put(name):
        if name not in have:
            return ""
        draw = dict(ITEMS)[name]
        return draw(now) if draw is clock else draw()

    out = walls() + window(when) + put("a wall clock") + put("a paper kite") + put("a hanging vine")
    out += floor() + sunbeam(when) + rug()
    out += put("a warm lamp") + desk() + put("a bookshelf") + put("a singing radio") + put("a big leafy plant")
    out += put("a sleepy cat") + cushion() + put("an easel") + put("a pot of tea")
    shade, strength = SKIES[when][5:7]
    if strength:
        out += face((0, 0, TALL), (SIDE, 0, TALL), (SIDE, 0, 0), (SIDE, SIDE, -15), (0, SIDE, 0), (0, SIDE, TALL),
                    fill=shade, width=0, extra=f'style="mix-blend-mode:multiply" opacity="{strength}"')
    if when in ("evening", "night"):  # lights on
        x, y = iso(117, 32, 82)
        out += oval(x, y, 62, 52, "url(#cool)", "none")
        if "a warm lamp" in have:
            x, y = iso(28, 28)
            out += moving("glow", oval(x, y - 112, 92, 92, "url(#warm)", "none")) + oval(x + 14, y + 8, 76, 36, "url(#warm)", "none")
        if when == "night":
            for i, (fx, fy) in enumerate([(110, 330), (500, 300), (250, 250), (440, 470), (90, 440), (330, 200)]):
                firefly = oval(fx, fy, 7, 7, "url(#warm)", "none") + oval(fx, fy, 2.2, 2.2, "#f4ffa8", "none")
                out += moving("fly", firefly, -i * 1.5)
    return out


# ------------------------------------------------------------------ dashboard

CSS = """
.sway,.breeze,.breathe,.flick,.spin{transform-box:fill-box}
.sway{transform-origin:50% 0;animation:sway 6s ease-in-out infinite}
.breeze{transform-origin:50% 0;animation:breeze 5s ease-in-out infinite}
.breathe{transform-origin:50% 100%;animation:breathe 3.6s ease-in-out infinite}
.flick{transform-origin:0 100%;animation:flick 5s ease-in-out infinite}
.snore{animation:rise 3.9s ease-out infinite backwards}
.steam{animation:rise 2.8s ease-out infinite backwards}
.note{animation:rise 3.4s ease-out infinite backwards}
.drift{animation:drift 80s linear infinite}
.twinkle{animation:blink 3s ease-in-out infinite}
.glow{animation:blink 7s ease-in-out infinite}
.type{animation:blink 3.6s steps(2) infinite}
.fly{animation:fly 8s ease-in-out infinite}
.mote{animation:fly 11s ease-in-out infinite}
.spin{transform-origin:50% 100%;animation:spin 60s linear infinite}
@keyframes sway{0%,100%{transform:rotate(-3deg)}50%{transform:rotate(3deg)}}
@keyframes breeze{0%,100%{transform:skewX(-2deg)}50%{transform:skewX(4deg)}}
@keyframes breathe{0%,100%{transform:scale(1)}50%{transform:scale(1.02,1.05)}}
@keyframes flick{0%,60%,100%{transform:rotate(0)}70%{transform:rotate(-16deg)}80%{transform:rotate(6deg)}}
@keyframes rise{0%{opacity:0;transform:translate(0,6px)}30%{opacity:.9}100%{opacity:0;transform:translate(6px,-18px)}}
@keyframes drift{from{transform:translateX(-90px)}to{transform:translateX(200px)}}
@keyframes blink{0%,100%{opacity:1}50%{opacity:.45}}
@keyframes fly{0%,100%{transform:translate(0,0);opacity:.2}25%{transform:translate(12px,-16px);opacity:1}
50%{transform:translate(-6px,-26px);opacity:.5}75%{transform:translate(-14px,-10px);opacity:1}}
@keyframes spin{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
"""


def panel(projects, merged, languages, waiting):
    out = ""
    stats = [(merged, "merged PRs"), (len(projects), "projects"), (languages, "languages"), (waiting, "open PRs")]
    for i, (value, label) in enumerate(stats):
        x, y = 590 + i % 2 * 112, 34 + i // 2 * 92
        out += rect(x, y, 104, 82, "#fffdf8", 14, LINE, 1.6)
        out += text(x + 52, y + 46, f"{value:,}", 42, INK, "middle", 88) + text(x + 52, y + 68, label, 17, SOFT, "middle")
    out += text(590, 252, "Who brought what", 23, INK)
    shown = list(enumerate(projects[:len(ITEMS)]))[-5:]
    for row, (i, repo) in enumerate(shown):
        y = 286 + row * 46
        item = ITEMS[i][0].split(" ", 1)[1]
        out += oval(598, y - 6, 6, 6, DOTS[i], "none") + text(612, y, item.capitalize(), 19, INK)
        out += text(612, y + 18, repo, 15, SOFT, limit=196)
    y = 286 + len(shown) * 46
    if len(projects) > len(shown):
        out += text(590, y, f"and {len(projects) - len(shown)} more projects", 16, SOFT)
        y += 24
    if len(projects) < len(ITEMS):
        out += rect(590, y - 4, 218, 48, "none", 12, "#cdbfae", 1.4, 'stroke-dasharray="5 5"')
        out += text(699, y + 16, "next project brings", 15, SOFT, "middle")
        out += text(699, y + 36, ITEMS[len(projects)][0], 19, INK, "middle")
    return out


def draw(projects, merged, languages, waiting, now):
    when = phase(now.hour)
    top, bottom = SKIES[when][:2]
    summary = (f"A cosy room that fills up as I contribute: {merged} merged pull requests, {len(projects)} projects, "
               f"{languages} languages, {waiting} open")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" role="img">
<title>{html.escape(summary)}</title>
<style>{CSS}</style>
<defs>
<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/><stop offset=".8" stop-color="{bottom}"/></linearGradient>
<radialGradient id="warm"><stop offset="0" stop-color="#ffd27a" stop-opacity=".62"/><stop offset="1" stop-color="#ffd27a" stop-opacity="0"/></radialGradient>
<radialGradient id="cool"><stop offset="0" stop-color="#cfeaff" stop-opacity=".4"/><stop offset="1" stop-color="#cfeaff" stop-opacity="0"/></radialGradient>
</defs>
<rect x=".5" y=".5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="18" fill="#fff" stroke="{LINE}"/>
{text(32, 52, "My little workshop", 36, INK)}
{text(32, 80, "it grows with every project I help build", 19, SOFT)}
{room(min(len(projects), len(ITEMS)), now, when)}
{panel(projects, merged, languages, waiting)}
</svg>
"""


def main():
    pulls = fetch_pulls()
    projects = projects_in_order(pulls)
    merged = sum(state == "merged" for _, state, _ in pulls)
    waiting = sum(state == "open" for _, state, _ in pulls)
    languages = len(fetch_languages(set(projects)))
    now = datetime.now(IST)
    if hour := os.environ.get("DASHBOARD_HOUR"):  # for previewing other times of day
        now = now.replace(hour=int(hour))
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dashboard.svg")
    out.write_text(draw(projects, merged, languages, waiting, now), "utf-8", newline="\n")
    print(f"{merged} merged, {len(projects)} projects, {languages} languages, {waiting} open, {phase(now.hour)}")


if __name__ == "__main__":
    main()
