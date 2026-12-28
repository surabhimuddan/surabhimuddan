"""Draw the open source dashboard shown on my GitHub profile, with two koi swimming in it.

    GITHUB_TOKEN=... python scripts/dashboard.py dashboard.svg

Counts the public pull requests I opened in repositories I don't own. Standard
library only. If GitHub can't be reached the script fails before it writes
anything, so the profile keeps the last good image.
"""

import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

LOGIN = os.environ.get("DASHBOARD_LOGIN", "surabhimuddan")
EXCLUDE = set()  # "owner/repo" names to leave out, for example a team project

ROOT = Path(__file__).resolve().parent.parent
GLYPHS = json.loads((ROOT / "assets" / "glyphs" / "glyphs.json").read_text())

WIDTH, HEIGHT = 840, 460
INK, SOFT, LINE = "#1b1f27", "#59616e", "#d9dde3"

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
    """Every pull request as (repository, "merged" | "open" | "closed"). Search stops at 1,000."""
    pulls, query = [], f"author:{LOGIN} -user:{LOGIN} is:pr is:public"
    for page in range(1, 11):
        data = api("search/issues", q=query, sort="created", order="desc", per_page=100, page=page)
        if data["incomplete_results"]:
            raise SystemExit("GitHub returned partial results; keeping the current dashboard.")
        for item in data["items"]:
            repo = item["repository_url"].split("/repos/")[1]
            if repo not in EXCLUDE:
                pulls.append((repo, "merged" if item["pull_request"]["merged_at"] else item["state"]))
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


# ----------------------------------------------------------------------- text


def text(x, y, content, size, fill, font="text", anchor="start", halo=False):
    """Text as outlines, so it looks the same on every device. A halo keeps it legible over a koi."""
    scale, pen, glyphs = size / 1000, 0, []
    for char in content:
        advance, path = GLYPHS[font].get(char, GLYPHS[font]["?"])
        if path:
            glyphs.append(f'<path transform="translate({pen})" d="{path}"/>')
        pen += advance
    x -= {"start": 0, "middle": 0.5, "end": 1}[anchor] * pen * scale
    outline = f' stroke="#fff" stroke-width="{9 / scale:.0f}" stroke-linejoin="round" paint-order="stroke"'
    # Halos go first as a group, so one letter's halo never covers its neighbour.
    body = "".join(glyphs)
    under = f"<g{outline}>{body}</g>" if halo else ""
    return f'<g fill="{fill}" transform="translate({x:.1f} {y}) scale({scale:.4f})">{under}{body}</g>'


# ------------------------------------------------------------------ the koi
#
# Each koi is a chain of body slices. Every slice follows the same path, a little
# later than the one in front, so the body bends through turns by itself. On top of
# that each slice sways sideways, later and further towards the tail: the swimming wave.

LOOP = 84          # seconds for one trip round the path
SWAY = 1.5         # seconds per tail beat
BODY = 148         # length from nose to tail joint
SLICES = 48


def swim_path(count=240):
    """A closed path with P(t + half) = -P(t) around the centre.

    Two koi half a loop apart are therefore always opposite each other. They roam
    wide, then close in and circle each other like a yin-yang, then part again.
    """
    points = []
    for i in range(count):
        t = i / count
        roam = (0.5 + 0.5 * math.cos(4 * math.pi * t)) ** 0.8
        angle = 2 * math.pi * 3 * t + 0.35 * math.sin(4 * math.pi * t)
        points.append((WIDTH / 2 + (62 + 262 * roam) * math.cos(angle),
                       234 + (62 + 58 * roam) * math.sin(angle)))
    return points


def path_data(points):
    """Closed Catmull-Rom spline as cubic curves."""
    n, out = len(points), f"M{points[0][0]:.1f} {points[0][1]:.1f}"
    for i in range(n):
        a, b, c, d = (points[(i + k) % n] for k in (-1, 0, 1, 2))
        out += "C" + " ".join(f"{v:.1f}" for v in (
            b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6,
            c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, c[0], c[1]))
    return out + "Z"


POINTS = swim_path()
STEPS = [math.dist(p, POINTS[(i + 1) % len(POINTS)]) for i, p in enumerate(POINTS)]
LENGTH = sum(STEPS)


def place(distance):
    """Position and heading at a distance along the path, for the still version."""
    distance %= LENGTH
    for i, step in enumerate(STEPS):
        if distance <= step:
            (x1, y1), (x2, y2) = POINTS[i], POINTS[(i + 1) % len(POINTS)]
            f = distance / step
            return x1 + (x2 - x1) * f, y1 + (y2 - y1) * f, math.degrees(math.atan2(y2 - y1, x2 - x1))
        distance -= step


def girth(s):
    """Half the body width at s, where 0 is the nose and 1 the tail joint."""
    marks = [(0, 5), (.04, 9.5), (.1, 14), (.2, 18.5), (.32, 20.5), (.45, 19.5), (.6, 15.5), (.78, 9.5), (.92, 5.5), (1, 4.5)]
    for (s1, r1), (s2, r2) in zip(marks, marks[1:]):
        if s <= s2:
            f = (s - s1) / (s2 - s1)
            f = f * f * (3 - 2 * f) if s > .2 else f
            return r1 + (r2 - r1) * f
    return marks[-1][1]


class Koi:
    def __init__(self, half, moving, body, edge, fin, ray, patches, dot, eye, back):
        self.start = LENGTH * (.035 + half / 2)
        self.moving, self.body, self.edge, self.fin, self.ray = moving, body, edge, fin, ray
        self.patches, self.dot, self.eye = patches, dot, eye
        self.back = back

    def at(self, s, content, flap=0):
        """Pin a drawing to the body at s. It faces +x. `flap` swings it, for fins."""
        behind = self.start - s * BODY
        reach = 0.6 + 8.5 * s ** 2.2
        if not self.moving:
            x, y, heading = place(behind)
            return f'<g transform="translate({x:.1f} {y:.1f}) rotate({heading:.1f})">{content}</g>'
        lag = -SWAY * (1 - s * .75) - 0.001
        ease = 'calcMode="spline" keyTimes="0;.5;1" keySplines=".37 0 .63 1;.37 0 .63 1" repeatCount="indefinite"'
        turn = (f'<animateTransform attributeName="transform" type="rotate" values="{-flap};{flap};{-flap}" '
                f'dur="{SWAY}s" begin="{lag + SWAY * .22:.2f}s" {ease}/>')
        if flap:
            content = f"<g>{turn}{content}</g>"
        return (f'<g><animateMotion dur="{LOOP}s" begin="{-LOOP * behind / LENGTH - LOOP:.3f}s" rotate="auto" '
                f'repeatCount="indefinite"><mpath href="#swim"/></animateMotion>'
                f'<g><animateTransform attributeName="transform" type="translate" '
                f'values="0 {-reach:.1f};0 {reach:.1f};0 {-reach:.1f}" dur="{SWAY}s" begin="{lag:.2f}s" {ease}/>'
                f'{content}</g></g>')

    def slices(self, grow, fill, count=SLICES):
        out = []
        for i in range(count, -1, -1):
            s = (i / count) ** .85
            r = girth(s) + grow
            out.append(self.at(s, f'<ellipse rx="{max(r * .8, 6):.1f}" ry="{r:.1f}"/>'))
        return f'<g fill="{fill}">{"".join(out)}</g>'

    def side_fins(self, s, scale, flap):
        fin = f"M0 0C-4 12 -14 27 -31 33C-37 28 -34 13 -19 0Z"
        rays = "M-6 3C-10 14 -17 23 -27 29M-11 2C-16 11 -22 19 -32 24M-15 1C-20 7 -26 13 -33 17"
        out = ""
        for side in (1, -1):
            y = side * girth(s) * .72
            shape = (f'<path d="{fin}" fill="{self.fin}" stroke="{self.edge}" stroke-width="1"/>'
                     f'<path d="{rays}" fill="none" stroke="{self.ray}" stroke-width=".9"/>')
            out += self.at(s, f'<g transform="translate(0 {y:.1f}) scale({scale} {side * scale})">'
                              f'{"<g>" + self.flutter(flap) + shape + "</g>"}</g>')
        return out

    def flutter(self, angle):
        if not self.moving:
            return ""
        return (f'<animateTransform attributeName="transform" type="rotate" values="{-angle};{angle};{-angle}" '
                f'dur="{SWAY * 2}s" calcMode="spline" keyTimes="0;.5;1" '
                f'keySplines=".37 0 .63 1;.37 0 .63 1" repeatCount="indefinite"/>')

    def draw(self):
        tail = ""
        for side in (1, -1):
            tail += (f'<g transform="scale(1 {side})"><path d="M4 0C-10 1 -20 9 -34 22C-46 32 -60 33 -66 29'
                     f'C-58 23 -50 11 -36 2Z" fill="{self.fin}" stroke="{self.edge}" stroke-width="1"/>'
                     f'<path d="M-6 2C-22 8 -36 24 -57 29M-10 1C-26 6 -40 18 -58 26M-14 1C-30 3 -42 11 -52 20" '
                     f'fill="none" stroke="{self.ray}" stroke-width=".9"/></g>')
        parts = [self.at(1, tail, flap=17), self.side_fins(.27, 1, 9), self.side_fins(.62, .55, 7),
                 self.at(.01, f'<path d="M2 -5C8 -8 11 -13 10 -17M2 5C8 8 11 13 10 17" fill="none" '
                              f'stroke="{self.ray}" stroke-width="1.6" stroke-linecap="round"/>'),
                 self.slices(1.3, self.edge), self.slices(0, self.body)]
        for start, end, width, lean in self.patches:
            steps = round((end - start) * 100)
            for i in range(steps + 1):
                f = i / steps
                ry = width * (.3 + .7 * math.sin(math.pi * (.08 + .84 * f)) ** .6)
                y = lean * math.cos(math.pi * f)
                parts.append(self.at(start + (end - start) * f, f'<ellipse cy="{y:.1f}" rx="4.5" ry="{ry:.1f}" fill="#e2472b"/>'))
        # Back fin: short strokes on neighbouring slices, so it bends with the body.
        for i in range(9):
            s = .4 + i * .032
            width = 5.2 * math.sin(math.pi * (i + 1) / 10.5) + 1
            parts.append(self.at(s, f'<ellipse rx="5" ry="{width / 2:.1f}" fill="{self.back}"/>'))
        parts.append(self.at(.27, f'<circle r="6.5" fill="{self.dot}"/>'))
        parts.append(self.at(.085, f'<circle cy="-9.5" r="2.3" fill="{self.eye}"/><circle cy="9.5" r="2.3" fill="{self.eye}"/>'))
        return "".join(parts)

    def shadow(self):
        return self.slices(-1, "#1b2a3d", 24)


def pond(moving):
    black = Koi(0, moving, "#20232a", "#20232a", "#3b404a", "#737a87", [], "#ffffff", "#c9ced6", "#5b626e")
    white = Koi(1, moving, "#ffffff", "#bcc3cd", "#f7f8fa", "#c3c9d2",
                [(.07, .18, 9.5, 1.5), (.38, .62, 12, 4), (.76, .87, 5.5, 1)], "#20232a", "#20232a", "#f6e3de")
    shadows = "".join(f'<g opacity=".07" transform="translate(9 15)">{koi.shadow()}</g>' for koi in (black, white))
    return shadows + white.draw() + black.draw()


# ------------------------------------------------------------------ dashboard


def draw(stats, now):
    summary = "Open source contributions: " + ", ".join(f"{value} {label.lower()}" for value, label in stats)
    margin, gap, top, height = 32, 16, 318, 110
    width = (WIDTH - 2 * margin - gap * (len(stats) - 1)) / len(stats)
    tiles = ""
    for i, (value, label) in enumerate(stats):
        x = margin + i * (width + gap)
        tiles += (f'<rect x="{x + .5}" y="{top + .5}" width="{width - 1:.1f}" height="{height - 1}" rx="10" '
                  f'fill="#fff" fill-opacity=".84" stroke="{LINE}"/>'
                  + text(x + 20, top + 62, f"{value:,}", 56, INK, "bold") + text(x + 20, top + 92, label, 22, SOFT))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" role="img">
<title>{summary}</title>
<style>.still{{display:none}}@media (prefers-reduced-motion:reduce){{.still{{display:inline}}.moving{{display:none}}}}</style>
<defs><path id="swim" d="{path_data(POINTS)}"/><clipPath id="page"><rect width="{WIDTH}" height="{HEIGHT}" rx="14"/></clipPath></defs>
<rect x=".5" y=".5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="14" fill="#fff" stroke="{LINE}"/>
<g clip-path="url(#page)"><g class="moving">{pond(True)}</g><g class="still">{pond(False)}</g></g>
{text(margin, 66, "Open source contributions", 40, INK, "bold", halo=True)}
{text(margin, 96, "Pull requests I've made to other people's projects", 22, SOFT, halo=True)}
{text(WIDTH - margin, 62, now.strftime("%B %Y"), 20, SOFT, anchor="end", halo=True)}
{tiles}
</svg>
"""


def main():
    pulls = fetch_pulls()
    merged = [repo for repo, state in pulls if state == "merged"]
    stats = [(len(merged), "Merged PRs"), (len(set(merged)), "Projects"),
             (len(fetch_languages(set(merged))), "Languages"),
             (sum(state == "open" for _, state in pulls), "Open PRs")]
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dashboard.svg")
    out.write_text(draw(stats, datetime.now(timezone.utc)), "utf-8", newline="\n")
    print(", ".join(f"{value} {label}" for value, label in stats))


if __name__ == "__main__":
    main()
