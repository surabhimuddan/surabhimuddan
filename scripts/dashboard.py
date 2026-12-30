"""Draw the dashboard on my GitHub profile: Saturn, with one moon per pull request.

    GITHUB_TOKEN=... python scripts/dashboard.py dashboard.svg

Counts the public pull requests I opened in repositories I don't own. A merged one
is a bright moon, one still in review is a hollow moon. Standard library only (the
planet is pre-rendered by render_saturn.py). If GitHub can't be reached the script
fails before it writes anything, so the profile keeps the last good image.
"""

import base64
import html
import json
import math
import os
import random
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LOGIN = os.environ.get("DASHBOARD_LOGIN", "surabhimuddan")
EXCLUDE = set()  # "owner/repo" names to leave out, for example a team project

ROOT = Path(__file__).resolve().parent.parent
GLYPHS = json.loads((ROOT / "assets" / "glyphs" / "glyphs.json").read_text())

WIDTH, HEIGHT = 840, 600
CX, CY = 420, 322
TILT, SIN = 13, .34                 # must match render_saturn.py
ORBITS = [(262, 34), (322, 50), (384, 70)]     # radius, seconds per lap
MAX_MOONS, MAX_LABELS = 45, 6
INK, SOFT, CYAN, AMBER = "#eaf4ff", "#8ea6cc", "#6ff3ff", "#ffbe6b"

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


# -------------------------------------------------------------------- drawing


def measure(content, size, font="text"):
    return sum(GLYPHS[font].get(c, GLYPHS[font]["?"])[0] for c in content) * size / 1000


def text(x, y, content, size, fill, anchor="start", limit=None, font="text"):
    """Text as outlines, so it looks the same on every device. `limit` shrinks it to fit."""
    if limit:
        size = min(size, size * limit / max(measure(content, size, font), 1))
    scale, pen, glyphs = size / 1000, 0, []
    for char in content:
        advance, path = GLYPHS[font].get(char, GLYPHS[font]["?"])
        if path:
            glyphs.append(f'<path transform="translate({pen})" d="{path}"/>')
        pen += advance
    x -= {"start": 0, "middle": 0.5, "end": 1}[anchor] * pen * scale
    return f'<g fill="{fill}" transform="translate({x:.1f} {y}) scale({scale:.4f})">{"".join(glyphs)}</g>'


def layer(name):
    data = base64.b64encode((ROOT / "assets" / "saturn" / f"{name}.png").read_bytes()).decode()
    return f'<image x="{CX - 250}" y="{CY - 160}" width="500" height="320" href="data:image/png;base64,{data}"/>'


def orbit_path(radius):
    """One lap, starting at the right: first half passes in front (below), then behind."""
    ry = radius * SIN
    dx, dy = radius * math.cos(math.radians(TILT)), -radius * math.sin(math.radians(TILT))
    a, b = (CX + dx, CY + dy), (CX - dx, CY - dy)
    arc = f"A{radius} {ry:.1f} {-TILT} 0 1"
    return f"M{a[0]:.1f} {a[1]:.1f}{arc} {b[0]:.1f} {b[1]:.1f}{arc} {a[0]:.1f} {a[1]:.1f}Z"


def point(radius, turn):
    """Where a moon is after `turn` of a lap."""
    angle, tilt = 2 * math.pi * turn, math.radians(TILT)
    x, y = radius * math.cos(angle), radius * SIN * math.sin(angle)
    return CX + x * math.cos(tilt) + y * math.sin(tilt), CY - x * math.sin(tilt) + y * math.cos(tilt)


def moon_shape(state, label):
    if state == "merged":
        out = '<circle r="17" fill="url(#halo)"/><circle r="7" fill="url(#moon)"/>'
    else:
        out = f'<circle r="5" fill="#0b1026" stroke="{AMBER}" stroke-width="1.8"/><circle r="1.6" fill="{AMBER}"/>'
    if label:
        out += text(0, -14, label, 12, INK, "middle").replace("<g ", '<g stroke="#05081c" stroke-width="240" paint-order="stroke" ', 1)
    return out


def moons(pulls):
    """Returns (layer behind the planet, layer in front, still picture for reduced motion)."""
    shown = [p for p in pulls if p[1] in ("merged", "open")]
    shown.sort(key=lambda p: (p[1] != "merged", p[0]))
    shown = shown[:MAX_MOONS]
    back, front, still, labels = "", "", "", 0
    lanes = [shown[i::3] for i in range(3)]
    for lane, ((radius, period), members) in enumerate(zip(ORBITS, lanes)):
        for i, (repo, state, _) in enumerate(members):
            turn = (i / len(members) + lane * .13) % 1
            label = ""
            if state == "merged" and labels < MAX_LABELS:
                label, labels = repo.split("/")[1][:16], labels + 1
            shape = moon_shape(state, label)
            timing = f'dur="{period}s" begin="{-turn * period:.2f}s" repeatCount="indefinite"'
            motion = f'<animateMotion {timing}><mpath href="#orbit{lane}"/></animateMotion>'
            back += f"<g>{motion}{shape}</g>"
            front += (f'<g>{motion}<animate attributeName="opacity" calcMode="discrete" values="1;0" '
                      f'keyTimes="0;.5" {timing}/>{shape}</g>')
            x, y = point(radius, turn)
            still += f'<g transform="translate({x:.1f} {y:.1f})">{shape}</g>'
    return back, front, still


def stars():
    rng, out = random.Random(7), ""
    for i in range(130):
        x, y, r = rng.uniform(8, WIDTH - 8), rng.uniform(8, HEIGHT - 8), rng.choice([.6, .8, 1, 1.5])
        twinkle = f' class="tw" style="animation-delay:{-rng.random() * 4:.1f}s"' if i % 4 == 0 else ""
        out += f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r}" fill="#cfe2ff" opacity="{rng.uniform(.3, .9):.2f}"{twinkle}/>'
    return out


def stat(x, value, label, color, anchor="start"):
    return (text(x, 562, f"{value:,}", 30, color, anchor, font="bold")
            + text(x, 582, label, 14, SOFT, anchor))


def draw(pulls):
    merged = [p for p in pulls if p[1] == "merged"]
    waiting = sum(p[1] == "open" for p in pulls)
    projects = len({p[0] for p in merged})
    back, front, still = moons(pulls)
    paths = "".join(f'<path id="orbit{i}" d="{orbit_path(r)}" fill="none" stroke="#5a7bc0" stroke-width="1" '
                    f'stroke-dasharray="2 7" opacity=".55"/>' for i, (r, _) in enumerate(ORBITS))
    brackets = "".join(f'<path d="M0 26V0H26" transform="translate({x} {y}) scale({sx} {sy})" fill="none" '
                       f'stroke="{CYAN}" stroke-width="1.5" opacity=".7"/>'
                       for x, y, sx, sy in [(16, 16, 1, 1), (824, 16, -1, 1), (16, 584, 1, -1), (824, 584, -1, -1)])
    summary = (f"Saturn with one moon per pull request: {len(merged)} merged, {waiting} in review, "
               f"{projects} projects")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" role="img">
<title>{html.escape(summary)}</title>
<style>.tw{{animation:tw 4s ease-in-out infinite}}@keyframes tw{{50%{{opacity:.1}}}}
.still{{display:none}}@media (prefers-reduced-motion:reduce){{.moving{{display:none}}.still{{display:inline}}.tw{{animation:none}}}}</style>
<defs>
<radialGradient id="space" cx=".5" cy=".52" r=".7"><stop offset="0" stop-color="#1a2150"/><stop offset=".55" stop-color="#0b1030"/><stop offset="1" stop-color="#03040d"/></radialGradient>
<radialGradient id="halo"><stop offset=".2" stop-color="{CYAN}" stop-opacity=".75"/><stop offset="1" stop-color="{CYAN}" stop-opacity="0"/></radialGradient>
<radialGradient id="moon" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#fff"/><stop offset=".55" stop-color="#9ff6ff"/><stop offset="1" stop-color="#2a6fb8"/></radialGradient>
<radialGradient id="aura"><stop offset=".45" stop-color="#5b7dff" stop-opacity=".34"/><stop offset="1" stop-color="#5b7dff" stop-opacity="0"/></radialGradient>
</defs>
<rect width="{WIDTH}" height="{HEIGHT}" rx="18" fill="url(#space)"/>
{stars()}{brackets}
<circle cx="{CX}" cy="{CY}" r="210" fill="url(#aura)"/>
{paths}
<g class="moving">{back}</g>
{layer("saturn")}
<g class="moving">{front}</g><g class="still">{still}</g>
{text(40, 62, "CONTRIBUTION ORBIT", 30, INK, font="bold")}
{text(40, 87, "every pull request to someone else's project becomes a moon", 16, SOFT)}
<circle cx="636" cy="50" r="6" fill="url(#moon)"/>{text(652, 55, "merged moon", 15, INK)}
<circle cx="636" cy="76" r="5" fill="none" stroke="{AMBER}" stroke-width="1.8"/>{text(652, 81, "forming: in review", 15, INK)}
{stat(40, len(merged), "merged moons", CYAN)}{stat(210, waiting, "forming", AMBER)}{stat(330, projects, "projects", INK)}
{text(800, 582, "new PR = new moon. updates automatically", 14, SOFT, "end")}
</svg>
"""


def main():
    pulls = fetch_pulls()
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dashboard.svg")
    out.write_text(draw(pulls), "utf-8", newline="\n")
    print(", ".join(f"{sum(p[1] == s for p in pulls)} {s}" for s in ("merged", "open")))


if __name__ == "__main__":
    main()
