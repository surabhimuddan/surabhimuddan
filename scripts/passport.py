"""Draw the contribution passport shown on my GitHub profile.

Finds every public pull request I opened in a repository I don't own, then writes
the SVGs in assets/passport/ and the block between the PASSPORT markers in README.md.

    GITHUB_TOKEN=... python scripts/passport.py

Standard library only. If GitHub can't be reached the script fails before it
writes anything, so the profile keeps the last good version.
"""

import html
import json
import math
import os
import re
import statistics
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

LOGIN = os.environ.get("PASSPORT_LOGIN", "surabhimuddan")
EXCLUDE = set()  # "owner/repo" names to leave out, for example a team project

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "passport"
GLYPHS = json.loads((ROOT / "assets" / "glyphs" / "glyphs.json").read_text())
MAX_STAMPS = 12
MAX_RINGS = 24
MAX_LOG = 30

THEMES = {
    "light": {"page": "#eef3f7", "band": "#dfe8ef", "line": "#c3d0dc", "ink": "#17263f",
              "soft": "#4f6079", "inks": ["#5b3fc4", "#00806a", "#cf3a2f"], "wait": "#5d6b80"},
    "dark": {"page": "#121b2c", "band": "#0c1422", "line": "#2b3a54", "ink": "#e6edf8",
             "soft": "#a3b2ca", "inks": ["#8f7cf0", "#17a588", "#e8604c"], "wait": "#8e9db6"},
}

# ---------------------------------------------------------------- GitHub data


def api(path, **params):
    request = urllib.request.Request(
        f"https://api.github.com/{path}?{urllib.parse.urlencode(params)}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "contribution-passport"})
    if token := os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def fetch_pulls():
    """Newest first. GitHub search returns at most 1,000 results."""
    pulls, query = [], f"author:{LOGIN} -user:{LOGIN} is:pr is:public"
    for page in range(1, 11):
        data = api("search/issues", q=query, sort="created", order="desc", per_page=100, page=page)
        if data["incomplete_results"]:
            raise SystemExit("GitHub returned partial results; keeping the current passport.")
        for item in data["items"]:
            repo = item["repository_url"].split("/repos/")[1]
            if repo not in EXCLUDE:
                pulls.append({"repo": repo, "number": item["number"], "title": item["title"],
                              "url": item["html_url"], "state": item["state"],
                              "created": when(item["created_at"]),
                              "merged": when(item["pull_request"]["merged_at"])})
        if len(data["items"]) < 100:
            break
    return pulls


def fetch_languages(repos):
    languages, repos = {}, sorted(repos)
    for start in range(0, len(repos), 5):  # search queries have a length limit
        try:
            data = api("search/repositories", q=" ".join(f"repo:{r}" for r in repos[start:start + 5]))
        except urllib.error.HTTPError as error:
            if error.code != 422:  # 422: none of these repositories is visible any more
                raise
            continue
        languages.update({r["full_name"]: r["language"] for r in data["items"] if r["language"]})
    return languages


def group_projects(pulls, languages):
    """One entry per repository. `order` is the arrival order, so a stamp keeps its look."""
    projects = {}
    for pull in sorted(pulls, key=lambda p: p["created"]):
        project = projects.setdefault(pull["repo"], {
            "repo": pull["repo"], "order": len(projects), "merged": [], "open": [],
            "language": languages.get(pull["repo"])})
        if pull["merged"]:
            project["merged"].append(pull)
        elif pull["state"] == "open":
            project["open"].append(pull)
    shown = [p for p in projects.values() if p["merged"] or p["open"]]
    for project in shown:
        project["merged"].sort(key=lambda p: p["merged"])
        project["date"] = project["merged"][-1]["merged"] if project["merged"] else project["open"][-1]["created"]
    return sorted(shown, key=lambda p: p["date"], reverse=True)


# --------------------------------------------------------------- SVG helpers


class Canvas:
    """Collects SVG. Text is drawn as outlines, so it looks the same on every device."""

    def __init__(self, width, height, title, css=""):
        self.width, self.height, self.title, self.css = width, height, title, css
        self.parts, self.glyphs = [], {}

    def add(self, markup):
        self.parts.append(markup)

    def glyph(self, font, char):
        char = char if char in GLYPHS[font] else "?"
        name = f"{font[0]}{ord(char)}"
        self.glyphs[name] = GLYPHS[font][char][1]
        return name, GLYPHS[font][char][0]

    def text(self, x, y, text, size, fill, font="text", anchor="start", track=0):
        x -= {"start": 0, "middle": 0.5, "end": 1}[anchor] * measure(text, size, font, track)
        uses, pen, scale = [], 0, size / 1000
        for char in text:
            name, advance = self.glyph(font, char)
            if char != " ":
                uses.append(f'<use href="#{name}" x="{pen:.0f}"/>')
            pen += advance + track / scale
        self.add(f'<g fill="{fill}" transform="translate({x:.1f} {y:.1f}) scale({scale:.4f})">{"".join(uses)}</g>')

    def arc_text(self, cx, cy, radius, text, size, fill, font="bold", track=1, below=False):
        """Centre text on the top of a circle, or on the bottom reading left to right."""
        scale, side = size / 1000, -1 if below else 1
        angle = -measure(text, size, font, track) / radius / 2
        for char in text:
            name, advance = self.glyph(font, char)
            step = (advance * scale + track) / radius
            middle = angle + step / 2
            x, y = cx + radius * math.sin(middle), cy - side * radius * math.cos(middle)
            if char != " ":
                self.add(f'<use href="#{name}" fill="{fill}" transform="translate({x:.1f} {y:.1f}) '
                         f'rotate({math.degrees(side * middle):.1f}) scale({scale:.4f}) translate({-advance / 2:.0f} 0)"/>')
            angle += step

    def render(self):
        defs = "".join(f'<path id="{name}" d="{path}"/>' for name, path in sorted(self.glyphs.items()) if path)
        css = self.css + "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
                f'width="{self.width}" height="{self.height}" role="img"><title>{html.escape(self.title)}</title>'
                f'<style>{css}</style><defs>{defs}</defs>{"".join(self.parts)}</svg>\n')


def measure(text, size, font, track=0):
    glyphs = GLYPHS[font]
    return sum(glyphs.get(c, glyphs["?"])[0] * size / 1000 + track for c in text) - (track if text else 0)


def fit(text, width, size, font, track=0):
    """Largest size, up to `size`, at which the text fits the width."""
    return min(size, size * width / max(measure(text, size, font, track), 1))


def wave_ring(radius, swing, petals):
    """A circle with a cosine ripple, as smooth curves through the midpoints of its samples."""
    points, steps = [], petals * 8
    for step in range(steps):
        angle = 2 * math.pi * step / steps
        r = radius + swing * math.cos(petals * angle)
        points.append((r * math.cos(angle), r * math.sin(angle)))
    path = ""
    for (x, y), (next_x, next_y) in zip(points, points[1:] + points[:1]):
        path += f"Q{x:.1f} {y:.1f} {(x + next_x) / 2:.1f} {(y + next_y) / 2:.1f}"
    x, y = (points[-1][0] + points[0][0]) / 2, (points[-1][1] + points[0][1]) / 2
    return f"M{x:.1f} {y:.1f}{path}Z"


def plural(count, word):
    return f"{count} {word}" + ("" if count == 1 else "s")


# ------------------------------------------------------------- the data page


def month_counts(merged, now):
    """Merged pull requests per month: at least 6 months, at most 12, ending this month."""
    index = lambda d: d.year * 12 + d.month - 1
    last = index(now)
    first = min((index(p["merged"]) for p in merged), default=last)
    span = min(12, max(6, last - first + 1))
    return [(datetime(m // 12, m % 12 + 1, 1).strftime("%b"), sum(index(p["merged"]) == m for p in merged))
            for m in range(last - span + 1, last + 1)]


def duration(pulls):
    if not pulls:
        return "", ""
    hours = statistics.median((p["merged"] - p["created"]).total_seconds() / 3600 for p in pulls)
    value, unit = (hours / 24, "days") if hours >= 24 else (hours, "hours")
    number = f"{value:.0f}" if value >= 10 else f"{value:.1f}".removesuffix(".0")
    return number, f"{unit} to merge (median)"


def draw_overview(theme, projects, now):
    colors = THEMES[theme]
    ink, soft = colors["ink"], colors["soft"]
    merged = sorted((p | {"order": project["order"]} for project in projects for p in project["merged"]),
                    key=lambda p: p["merged"])
    visited = [p for p in projects if p["merged"]]
    waiting = sum(len(p["open"]) for p in projects)
    canvas = Canvas(840, 500, f"{plural(len(merged), 'pull request')} merged into "
                              f"{plural(len(visited), 'project')} by other people", """
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
@keyframes grow{from{transform:scaleY(0)}}
.ring{animation:spin 240s linear infinite}
.ring.back{animation-direction:reverse}
.ring path{stroke-dasharray:1;animation:draw 2.4s ease-out backwards}
.bar{transform-box:fill-box;transform-origin:bottom;animation:grow .7s cubic-bezier(.2,.8,.2,1) backwards}
""")
    canvas.add(f'<clipPath id="page"><rect width="840" height="500" rx="14"/></clipPath>'
               f'<g clip-path="url(#page)"><rect width="840" height="500" fill="{colors["page"]}"/>'
               f'<rect y="398" width="840" height="102" fill="{colors["band"]}"/></g>')

    canvas.text(40, 70, "Contribution passport", 46, ink, "bold")
    canvas.text(40, 102, "Pull requests merged into other people's projects", 22, soft)

    languages = {p["language"] for p in visited if p["language"]}
    wait_value, wait_label = duration(merged)
    tiles = [(str(len(visited)), "project" if len(visited) == 1 else "projects"),
             (str(len(languages)), "language" if len(languages) == 1 else "languages"),
             (wait_value, wait_label)][:3 if merged else 2]
    for x, (value, label) in zip((40, 150, 270), tiles):
        canvas.text(x, 186, value, 58, ink, "bold")
        canvas.text(x, 214, label, 21, soft)

    # Merged pull requests per month.
    months = month_counts(merged, now)
    left, width, base, height = 40, 420, 346, 74
    slot, peak = width / len(months), max(1, *(count for _, count in months))
    canvas.add(f'<path d="M{left} {base + .5}H{left + width}" stroke="{colors["line"]}"/>')
    for i, (name, count) in enumerate(months):
        middle = left + slot * (i + .5)
        canvas.text(middle, base + 24, name, 19, soft, anchor="middle")
        if count:
            tall = max(8, height * count / peak)
            canvas.add(f'<path class="bar" style="animation-delay:{i * .06:.2f}s" fill="{colors["inks"][0]}" '
                       f'd="M{middle - 12:.1f} {base}v{4 - tall:.1f}q0-4 4-4h16q4 0 4 4v{tall - 4:.1f}z"/>')
            canvas.text(middle, base - tall - 7, str(count), 20, ink, "bold", "middle")

    # The rosette: one woven ring per merged pull request, oldest in the middle.
    cx, cy, inner, outer = 652, 184, 62, 160
    rings = merged[-MAX_RINGS:]
    canvas.add(f'<g transform="translate({cx} {cy})" fill="none" stroke-width="1.1">')
    if not rings:
        canvas.add(f'<circle r="{outer - 20}" stroke="{colors["line"]}" stroke-dasharray="6 6"/>')
    band = (outer - inner) / max(len(rings), 1)
    for i, pull in enumerate(rings):
        petals = 9 + (pull["number"] * 7 + pull["order"] * 5) % 14 + i
        path = wave_ring(inner + band * (i + .5), band * .62, petals)
        strands = 6 if len(rings) <= 8 else 4
        uses = "".join(f'<use href="#ring{i}" transform="rotate({360 / petals / strands * s:.3f})"/>'
                       for s in range(1, strands))
        canvas.add(f'<g class="ring{" back" if i % 2 else ""}" stroke="{colors["inks"][pull["order"] % 3]}">'
                   f'<path id="ring{i}" pathLength="1" style="animation-delay:{i * .15:.2f}s" d="{path}"/>{uses}</g>')
    canvas.add("</g>")
    total = str(len(merged))
    size = fit(total, 84, 92, "bold")
    canvas.text(cx, cy + size * .35, total, size, ink, "bold", "middle")
    caption = "One ring per merged pull request" if len(merged) <= MAX_RINGS else f"One ring per merge, latest {MAX_RINGS}"
    canvas.text(cx, 376, caption, 20, soft, anchor="middle")

    # The machine-readable lines really are readable: each field is a live number.
    stamp = lambda d: d.strftime("%d%b%y").upper()
    lines = [f"P<OSS<<{re.sub('[^A-Z0-9]', '<', LOGIN.upper())}<<",
             f"MERGED<{len(merged):03}<OPEN<{waiting:02}"
             + (f"<FROM<{stamp(merged[0]['merged'])}<TO<{stamp(merged[-1]['merged'])}" if merged else "")]
    for y, line in zip((440, 476), lines):
        line = line[:44].ljust(44, "<")
        size = 30
        track = (760 - measure(line, size, "mono")) / 43
        canvas.text(40, y, line, size, ink, "mono", track=track)
    return canvas.render()


# ---------------------------------------------------------------- the stamps


def name_lines(name):
    """Break a long repository name into two lines at the separator nearest its middle."""
    if len(name) <= 11:
        return [name]
    breaks = [m.end() for m in re.finditer(r"[-_.]+|[a-z](?=[A-Z])", name) if 2 < m.end() < len(name) - 1]
    if not breaks:
        if len(name) <= 16:
            return [name]
        name = name if len(name) <= 32 else name[:30] + ".."
        breaks = [len(name) // 2]
    cut = min(breaks, key=lambda b: abs(b - len(name) / 2))
    return [name[:cut], name[cut:]]


def frame(shape):
    """Outline of the stamp on a 200 by 200 canvas."""
    if shape == "round":
        return '<circle cx="100" cy="100" r="88" stroke-width="4"/><circle cx="100" cy="100" r="62" stroke-width="1.5"/>'
    if shape == "scallop":
        points = wave_ring(92, 3.5, 30)
        return (f'<path transform="translate(100 100)" d="{points}" stroke-width="3.5"/>'
                '<circle cx="100" cy="100" r="62" stroke-width="1.5"/>')
    if shape == "box":
        return ('<rect x="11" y="38" width="178" height="124" rx="8" stroke-width="4"/>'
                '<rect x="18" y="45" width="164" height="110" rx="4" stroke-width="1.5"/>')
    if shape == "oval":
        return ('<ellipse cx="100" cy="100" rx="93" ry="70" stroke-width="4"/>'
                '<ellipse cx="100" cy="100" rx="86" ry="63" stroke-width="1.5"/>')
    return ('<path d="M42 36H158L190 68V132L158 164H42L10 132V68Z" stroke-width="4"/>'
            '<path d="M45 43H155L183 71V129L155 157H45L17 129V71Z" stroke-width="1.5"/>')


SHAPES = ["round", "box", "oval", "scallop", "octagon"]


def draw_stamp(theme, project, position):
    order, landed = project["order"], bool(project["merged"])
    colors = THEMES[theme]
    color = colors["inks"][order % 3] if landed else colors["wait"]
    shape = SHAPES[order % len(SHAPES)]
    owner, name = project["repo"].split("/")
    count = len(project["merged"])
    status = ("Merged" if count == 1 else f"{count} merged") if landed else "In review"
    canvas = Canvas(200, 200, f"{status}: {project['repo']}", """
@keyframes land{0%{opacity:0;transform:scale(1.7)}70%{opacity:1;transform:scale(.96)}100%{transform:scale(1)}}
.stamp{transform-origin:100px 100px;animation:land .45s cubic-bezier(.5,0,.9,.6) backwards}
""")
    # Uneven ink: noise knocks small specks out of the stamp.
    canvas.add(f'<filter id="ink" x="0" y="0" width="200" height="200" filterUnits="userSpaceOnUse">'
               f'<feTurbulence type="fractalNoise" baseFrequency=".55" numOctaves="2" seed="{order + 3}"/>'
               '<feColorMatrix values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -9 6.5"/>'
               '<feComposite in="SourceGraphic" operator="in"/></filter>')
    tilt = [-7, 5, -4, 8, -6, 3, 6][order % 7]
    canvas.add(f'<g class="stamp" style="animation-delay:{.2 + position * .18:.2f}s">'
               f'<g transform="rotate({tilt} 100 100)"{" filter=" + chr(34) + "url(#ink)" + chr(34) if landed else ""}>'
               f'<g fill="none" stroke="{color}"{"" if landed else " stroke-dasharray=" + chr(34) + "7 5" + chr(34)}>'
               f'{frame(shape)}</g>')

    date = project["date"].strftime("%d %b %Y").upper()
    ring = shape in ("round", "scallop")
    room = 112 if ring else 150
    lines = name_lines(name)
    size = min(fit(line, room, 34 if len(lines) == 1 else 25, "bold") for line in lines)
    if ring:
        # Owner and language run around the rim; name and date sit inside.
        canvas.arc_text(100, 100, 69, owner, fit(owner, 170, 17, "bold", 1), color)
        bottom = project["language"] or "Open source"
        canvas.arc_text(100, 100, 81, bottom, fit(bottom, 150, 17, "bold", 1), color, below=True)
        canvas.text(100, 67, status.upper(), 15, color, "bold", "middle", 1.5)
        canvas.text(100, 144, date, 15, color, "bold", "middle", .5)
        middle = 101
    else:
        canvas.text(100, 62, owner, fit(owner, 108, 16, "text"), color, "text", "middle")
        canvas.text(100, 132, f"{status.upper()} {date}", fit(f"{status.upper()} {date}", 140, 17, "bold", .5),
                    color, "bold", "middle", .5)
        canvas.text(100, 148, project["language"] or "Open source", 15, color, "text", "middle")
        middle = 93
    leading = size * .95
    first = middle + size * .35 - leading * (len(lines) - 1) / 2
    for i, line in enumerate(lines):
        canvas.text(100, first + leading * i, line, size, color, "bold", "middle")
    canvas.add("</g></g>")
    return canvas.render()


# --------------------------------------------------------------- the README


def picture(name, alt, width):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/passport/{name}-dark.svg">'
            f'<img src="assets/passport/{name}-light.svg" width="{width}" alt="{html.escape(alt)}"></picture>')


def slug(project):
    return "stamp-" + re.sub(r"[^a-z0-9]+", "-", project["repo"].lower()).strip("-")


def cell(text):
    """Pull request titles are other people's text: show them literally inside the table."""
    text = html.escape(" ".join(text.split()))
    return re.sub(r"([\\`*_\[\]|~#@:])", lambda m: f"&#{ord(m[1])};", text)


def readme_block(projects):
    merged = [p for project in projects for p in project["merged"]]
    waiting = [p for project in projects for p in project["open"]]
    visited = sum(bool(p["merged"]) for p in projects)
    summary = (f"Contribution passport: {plural(len(merged), 'pull request')} merged into "
               f"{plural(visited, 'project')} by other people")
    everything = "https://github.com/search?type=pullrequests&amp;q=" + urllib.parse.quote_plus(
        f"author:{LOGIN} -user:{LOGIN} is:pr")
    out = [f'<a href="{everything}">{picture("overview", summary, "100%")}</a>', "", '<p align="center">']
    for project in projects[:MAX_STAMPS]:
        pulls = project["merged"] or project["open"]
        link = pulls[0]["url"] if len(pulls) == 1 else (
            f"https://github.com/{project['repo']}/pulls?q=" + urllib.parse.quote_plus(
                f"is:pr author:{LOGIN} " + ("is:merged" if project["merged"] else "is:open")))
        state = f"{len(pulls)} merged" if project["merged"] else "in review"
        out.append(f'<a href="{html.escape(link)}">{picture(slug(project), project["repo"] + ", " + state, 200)}</a>')
    out.append("</p>")
    rows = [(p, "In review") for p in sorted(waiting, key=lambda p: p["created"], reverse=True)]
    rows += [(p, p["merged"].strftime("%d %b %Y")) for p in sorted(merged, key=lambda p: p["merged"], reverse=True)]
    if rows:
        out += ["", "<details>", "<summary>Every pull request behind these stamps</summary>", "",
                "| Project | Pull request | Merged |", "| --- | --- | --- |"]
        out += [f"| [{cell(p['repo'])}](https://github.com/{p['repo']}) | [{cell(p['title'])}]({p['url']}) | {state} |"
                for p, state in rows[:MAX_LOG]]
        if len(rows) > MAX_LOG:
            out += ["", f'<a href="{everything}">See all {len(rows)} on GitHub</a>']
        out += ["", "</details>"]
    return "\n".join(out)


def build(projects, now):
    files = {}
    for theme in THEMES:
        files[f"overview-{theme}.svg"] = draw_overview(theme, projects, now)
        for position, project in enumerate(projects[:MAX_STAMPS]):
            files[f"{slug(project)}-{theme}.svg"] = draw_stamp(theme, project, position)
    return files


def main():
    pulls = fetch_pulls()
    projects = group_projects(pulls, fetch_languages({p["repo"] for p in pulls}))
    files = build(projects, datetime.now(timezone.utc))
    readme = ROOT / "README.md"
    text, found = re.subn(r"(<!-- PASSPORT:START[^>]*-->\n).*?(<!-- PASSPORT:END -->)",
                          lambda m: f"{m[1]}\n{readme_block(projects)}\n\n{m[2]}", readme.read_text("utf-8"), flags=re.S)
    if found != 1:
        raise SystemExit("README.md needs exactly one pair of PASSPORT markers.")

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.svg"):
        if old.name not in files:
            old.unlink()
    for name, svg in files.items():
        (OUT / name).write_text(svg, "utf-8", newline="\n")
    readme.write_text(text, "utf-8", newline="\n")
    print(f"{sum(len(p['merged']) for p in projects)} merged, "
          f"{sum(len(p['open']) for p in projects)} in review, {len(projects)} projects")


if __name__ == "__main__":
    main()
