"""Draw the dashboard on my GitHub profile: Saturn, with one moon per pull request.

    GITHUB_TOKEN=... python scripts/dashboard.py dashboard.svg

Counts the public pull requests I opened in repositories I don't own. A merged one
is a full moon, one still in review is a small ember that is still forming. Standard library only (the
artwork is pre-rendered by render_space.py). If GitHub can't be reached the script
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

WIDTH, HEIGHT = 840, 580
CX, CY, TILT, SIN = 420, 300, 14, .27          # must match render_space.py
ORBITS = [(292, 82), (318, 103), (343, 124), (367, 145), (390, 166)]   # long and short radius
LAP = 110                                      # seconds; shared, so the moons keep their distance
MAX_MOONS, MAX_LABELS, MOON_LOOKS = 36, 6, 4
MOON_SIZES = [13, 18, 9.5, 15, 11]             # radii, dealt out in turn so neighbours differ
EMBER_SIZES = [4.6, 6.8, 3.4, 5.6, 4]
INK, SOFT, GOLD, CORAL = "#14121f", "#454056", "#a8620a", "#d1452b"
STARS = ["#14121f", "#4b3f8f", "#4b3f8f", "#d1452b", "#c98a1c", "#2f6fb5"]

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


def picture(name, x, y, width, height, extra=""):
    data = base64.b64encode((ROOT / "assets" / "space" / f"{name}.webp").read_bytes()).decode()
    return f'<image {extra} x="{x}" y="{y}" width="{width}" height="{height}" href="data:image/webp;base64,{data}"/>'


def point(orbit, turn):
    """Where a moon is after `turn` of a lap at even speed. It starts at the right and passes in front first."""
    table = LAPS[orbit]
    (x1, y1), (x2, y2) = table[int(turn % 1 * 360)], table[(int(turn % 1 * 360) + 1) % 360]
    f = turn % 1 * 360 % 1
    return x1 + (x2 - x1) * f, y1 + (y2 - y1) * f


def lap(long, short):
    """360 points evenly spaced along an orbit, because that is how the animation travels it."""
    tilt, fine = math.radians(TILT), []
    for i in range(3601):
        x, y = long * math.cos(math.pi * i / 1800), short * math.sin(math.pi * i / 1800)
        fine.append((CX + x * math.cos(tilt) - y * math.sin(tilt), CY + x * math.sin(tilt) + y * math.cos(tilt)))
    gone = [0]
    for p, q in zip(fine, fine[1:]):
        gone.append(gone[-1] + math.dist(p, q))
    points, i = [], 0
    for k in range(360):
        while gone[i] < gone[-1] * k / 360:
            i += 1
        points.append(fine[i])
    return points


LAPS = [lap(*orbit) for orbit in ORBITS]


def orbit_path(orbit):
    (long, short), (x1, y1), (x2, y2) = ORBITS[orbit], point(orbit, 0), point(orbit, .5)
    arc = f"A{long} {short} {TILT} 0 1"
    return f"M{x1:.1f} {y1:.1f}{arc} {x2:.1f} {y2:.1f}{arc} {x1:.1f} {y1:.1f}Z"


def sparkle(x, y, size, color, delay, seconds=4):
    """A four-pointed star that flares and fades."""
    s, w = size * 1.35, size * .1
    star = f"M0 {-s}Q{w} {-w} {s * .72:.1f} 0Q{w} {w} 0 {s}Q{-w} {w} {-s * .72:.1f} 0Q{-w} {-w} 0 {-s}Z"
    return (f'<g transform="translate({x:.0f} {y:.0f})"><g class="sp" style="animation-delay:{delay:.1f}s;animation-duration:{seconds:.1f}s">'
            f'<circle r="{size:.1f}" fill="url(#flare)"/><path d="{star}" fill="{color}"/><circle r="{size * .13:.1f}" fill="#fff"/></g></g>')


def on_text(x, y):
    return (x < 575 and 25 < y < 105) or (y > 495 and (x < 410 or x > 580))


def on_saturn(x, y):
    tilt, dx, dy = math.radians(TILT), x - CX, y - CY
    along, across = dx * math.cos(tilt) + dy * math.sin(tilt), dy * math.cos(tilt) - dx * math.sin(tilt)
    return math.hypot(dx, dy) < 130 or math.hypot(along / 290, across / 88) < 1


def sparkles():
    rng, out, dots, placed = random.Random(21), "", 0, []
    while dots < 150:
        x, y = rng.uniform(8, WIDTH - 8), rng.uniform(8, HEIGHT - 8)
        color = rng.choice(STARS)
        if not on_text(x, y) and not on_saturn(x, y):
            dots += 1
            out += (f'<circle class="tw" style="animation-delay:{-rng.random() * 5:.1f}s" cx="{x:.0f}" cy="{y:.0f}" '
                    f'r="{rng.choice([.7, .9, 1.2, 1.6])}" fill="{color}"/>')
    for _ in range(3000):
        x, y = rng.uniform(20, WIDTH - 20), rng.uniform(20, HEIGHT - 20)
        color = rng.choice(STARS)
        if (len(placed) >= 26 or on_text(x, y) or on_saturn(x, y)
                or any(math.hypot(x - a, y - b) < 50 for a, b in placed)):
            continue
        placed.append((x, y))
        out += sparkle(x, y, rng.choice([5, 6, 8, 10, 14]), color, -rng.random() * 6, rng.uniform(3, 6.5))
    return out


def shooting_stars():
    out = ""
    for i, (x, y, length) in enumerate([(590, 30, 120), (30, 125, 90), (30, 400, 100)]):
        out += (f'<g transform="translate({x} {y}) rotate({TILT + 12})"><rect class="shoot" style="animation-delay:{i * 4.3 + 1}s" '
                f'width="{length}" height="1.8" rx=".9" fill="url(#trail)"/></g>')
    return out


def ring_glints():
    """Sparkles on the ring itself, on the half that passes in front."""
    out = ""
    for i, (scale, turn) in enumerate([(1.75, .30), (1.9, .43), (1.6, .19), (2.1, .08), (1.85, .56), (1.7, .93)]):
        along, across = 118 * scale * math.cos(2 * math.pi * turn), 118 * scale * SIN * math.sin(2 * math.pi * turn)
        tilt = math.radians(TILT)
        x, y = CX + along * math.cos(tilt) - across * math.sin(tilt), CY + along * math.sin(tilt) + across * math.cos(tilt)
        out += sparkle(x, y, [15, 11, 9, 8, 10, 8][i], "#fff3e0", -i * 1.7, 5)
    return out


def moon_shape(state, index, scale, label):
    if state == "open":
        size = EMBER_SIZES[index % 5] * scale
        return (f'<g transform="scale({size / 4.6:.2f})"><circle r="12" fill="url(#ember)"/><circle r="4.6" fill="url(#coal)"/>'
                '<circle class="dust" r="8" fill="none" stroke="#f0805f" stroke-width="1.1" stroke-dasharray="7 4 2 4"/></g>')
    size = MOON_SIZES[index % 5] * scale
    body = f'<use href="#look{index % MOON_LOOKS}" transform="scale({size / 13:.2f})"/>'
    if index % 5 == 1:  # the biggest ones get a little ring of their own
        band = f'fill="none" stroke="#b98a5e" stroke-width="{size * .17:.1f}"'
        a, b = size * 1.65, size * .46
        body = (f'<g transform="rotate(-18)"><path d="M{-a:.1f} 0A{a:.1f} {b:.1f} 0 0 1 {a:.1f} 0" {band}/>{body}'
                f'<path d="M{-a:.1f} 0A{a:.1f} {b:.1f} 0 0 0 {a:.1f} 0" {band}/></g>')
    out = f'<circle r="{size * 1.7:.1f}" fill="url(#halo)"/>{body}'
    if label:
        out += text(0, -round(size + 8), label, 13, INK, "middle").replace(
            "<g ", '<g stroke="#fff" stroke-width="260" stroke-linejoin="round" paint-order="stroke" ', 1)
    return out


def arrange(pulls):
    """Place every moon as (orbit, turn, index, repo, state). Embers go inside, merged moons outside.

    All moons share one lap time, and each group is dealt out in turn around the lap while
    hopping between its orbits. So neighbours are always on different orbits, and a moon
    never catches up with another one.
    """
    merged = [(i, *p[:2]) for i, p in enumerate(p for p in pulls[::-1] if p[1] == "merged")][-MAX_MOONS:]
    forming = [(i, *p[:2]) for i, p in enumerate(p for p in pulls[::-1] if p[1] == "open")]
    forming = forming[-(MAX_MOONS - len(merged)):] if len(merged) < MAX_MOONS else []
    outer = [4] if len(merged) <= MAX_LABELS else [4, 2, 3] if forming else [4, 1, 3, 0, 2]
    inner = [0, 1, 2] if outer == [4] else [0, 1]
    place = lambda group, orbits, offset: [(orbits[i % len(orbits)], (offset + i / len(group)) % 1, *moon)
                                           for i, moon in enumerate(group)]
    fixed = place(merged, outer, .04)

    def gap(offset):  # closest approach between the two groups over a lap
        return min((math.dist(point(o, t + k / 24), point(o2, t2 + k / 24))
                    for o, t, *_ in place(forming, inner, offset) for o2, t2, *_ in fixed for k in range(24)), default=0)

    best = max((i / 40 / max(len(forming), 1) for i in range(40)), key=gap)
    return place(forming, inner, best) + fixed


def moons(pulls):
    """Returns (behind the planet, in front of it, still picture for reduced motion)."""
    placed = arrange(pulls)
    scale = 1 if len(placed) <= 24 else .88
    labelled = sum(m[4] == "merged" for m in placed) <= MAX_LABELS
    back, front, still = "", "", ""
    for orbit, turn, index, repo, state in placed:
        name = repo.split("/")[1]
        label = (name if len(name) <= 18 else name[:16] + "..") if labelled and state == "merged" else ""
        shape = moon_shape(state, index, scale, label)
        timing = f'dur="{LAP}s" begin="{-turn * LAP:.2f}s" repeatCount="indefinite"'
        motion = f'<animateMotion {timing}><mpath href="#orbit{orbit}"/></animateMotion>'
        back += f"<g>{motion}{shape}</g>"
        front += (f'<g>{motion}<animate attributeName="opacity" calcMode="discrete" values="1;0" '
                  f'keyTimes="0;.5" {timing}/>{shape}</g>')
        x, y = point(orbit, turn)
        still += f'<g transform="translate({x:.1f} {y:.1f})">{shape}</g>'
    return back, front, still


def draw(pulls):
    merged = [p for p in pulls if p[1] == "merged"]
    waiting = sum(p[1] == "open" for p in pulls)
    projects = len({p[0] for p in merged})
    back, front, still = moons(pulls)
    paths = "".join(f'<path id="orbit{i}" d="{orbit_path(i)}" fill="none" stroke="#8d84ab" stroke-width=".8" opacity=".38"/>'
                    for i in range(len(ORBITS)))
    looks = "".join(picture(f"moon{i}", -13, -13, 26, 26, f'id="look{i}"') for i in range(MOON_LOOKS))
    stats, x = "", 40
    for value, label, color in [(len(merged), "merged moons", GOLD), (waiting, "still forming", CORAL), (projects, "projects", INK)]:
        stats += text(x, 534, f"{value:,}", 32, color, font="bold") + text(x, 555, label, 15, SOFT)
        x += 140
    summary = f"Saturn with one moon per pull request: {len(merged)} merged, {waiting} in review, {projects} projects"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" role="img">
<title>{html.escape(summary)}</title>
<style>
.tw{{animation:tw 5s ease-in-out infinite}}@keyframes tw{{0%,100%{{opacity:.95}}50%{{opacity:.12}}}}
.sp{{animation:sp 4s ease-in-out infinite}}@keyframes sp{{0%,100%{{transform:scale(.25) rotate(0);opacity:.15}}50%{{transform:scale(1) rotate(12deg);opacity:1}}}}
.shoot{{opacity:0;animation:shoot 13s linear infinite}}@keyframes shoot{{0%{{transform:translateX(-60px);opacity:0}}2%{{opacity:1}}7%{{transform:translateX(330px);opacity:0}}100%{{transform:translateX(330px);opacity:0}}}}
.dust{{animation:dust 7s linear infinite}}@keyframes dust{{to{{transform:rotate(360deg)}}}}
.still{{display:none}}@media (prefers-reduced-motion:reduce){{.moving,.shoot{{display:none}}.still{{display:inline}}.tw,.sp,.dust{{animation:none}}}}
</style>
<defs>
<clipPath id="card"><rect width="{WIDTH}" height="{HEIGHT}" rx="16"/></clipPath>
<radialGradient id="halo"><stop offset=".3" stop-color="#7d8fd6" stop-opacity=".32"/><stop offset="1" stop-color="#7d8fd6" stop-opacity="0"/></radialGradient>
<radialGradient id="ember"><stop offset="0" stop-color="#ff8a6b" stop-opacity=".7"/><stop offset="1" stop-color="#ff8a6b" stop-opacity="0"/></radialGradient>
<radialGradient id="coal" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#fff1d6"/><stop offset=".45" stop-color="#ff9d6e"/><stop offset="1" stop-color="#8a2b4a"/></radialGradient>
<radialGradient id="flare"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>
<linearGradient id="trail"><stop offset="0" stop-color="#14121f" stop-opacity="0"/><stop offset="1" stop-color="#14121f"/></linearGradient>
{looks}
</defs>
<g clip-path="url(#card)">
{picture("sky", 0, 0, WIDTH, HEIGHT)}
{sparkles()}{shooting_stars()}
{paths}
<g class="moving">{back}</g>
{picture("saturn", 0, CY - 210, WIDTH, 420)}
{ring_glints()}
<g class="moving">{front}</g><g class="still">{still}</g>
{text(40, 62, "CONTRIBUTION ORBIT", 30, INK, font="bold")}
{text(40, 88, "every pull request to someone else's project becomes a moon", 16, SOFT)}
{stats}
<rect x=".5" y=".5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="16" fill="none" stroke="#dcd9e4"/>
<use href="#look0" transform="translate(604 526) scale(.7)"/>{text(622, 531, "merged = a full moon", 15, INK)}
<circle cx="604" cy="550" r="10" fill="url(#ember)"/><circle cx="604" cy="550" r="4.6" fill="url(#coal)"/>{text(622, 555, "in review = still forming", 15, INK)}
</g>
</svg>
"""


def main():
    pulls = fetch_pulls()
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dashboard.svg")
    out.write_text(draw(pulls), "utf-8", newline="\n")
    print(", ".join(f"{sum(p[1] == s for p in pulls)} {s}" for s in ("merged", "open")))


if __name__ == "__main__":
    main()
