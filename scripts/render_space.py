"""Render the artwork for the dashboard into assets/space/. Run by hand after changing the look:

    pip install numpy pillow
    python scripts/render_space.py          # or add: sky, saturn, moons

Everything is computed: ray-traced spheres and rings, and layered 3D noise. The
dashboard workflow only reads the saved images, so it needs neither library.
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "assets" / "space"
W, H, SCALE = 840, 580, 2          # canvas, and saved pixels per unit
CX, CY, R = 420, 300, 118          # planet
TILT, SIN = np.radians(14), .27    # must match dashboard.py
COS = np.sqrt(1 - SIN ** 2)
unit = lambda v: np.array(v, float) / np.linalg.norm(v)
smooth = lambda a, b, v: (lambda t: t * t * (3 - 2 * t))(np.clip((v - a) / (b - a), 0, 1))


def ramp(t, stops):
    return np.stack([np.interp(t, [s[0] for s in stops], [s[1][i] for s in stops]) for i in range(3)], -1)


def noise(p, seed):
    """Smooth random value in 0..1 for every 3D point."""
    table = np.random.default_rng(seed).random((32, 32, 32))
    i = np.floor(p).astype(int)
    f = p - i
    f = f * f * (3 - 2 * f)
    out = 0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                weight = (np.abs(1 - dx - f[..., 0]) * np.abs(1 - dy - f[..., 1]) * np.abs(1 - dz - f[..., 2]))
                out = out + weight * table[(i[..., 0] + dx) % 32, (i[..., 1] + dy) % 32, (i[..., 2] + dz) % 32]
    return out


def fbm(p, seed, octaves=6):
    total, size = 0, 0
    for k in range(octaves):
        total, size = total + noise(p * 2 ** k + k * 7.3, seed + k) * .55 ** k, size + .55 ** k
    return total / size


def grid(w, h):
    return np.meshgrid(np.arange(w) + .5, np.arange(h) + .5)


def blur(image, radius):
    """Gaussian blur of a float image. Wide blurs run on a shrunken copy, which looks the same."""
    step = max(1, int(radius // 6))
    h, w = image.shape[:2]
    small = image[:h // step * step, :w // step * step].reshape(h // step, step, w // step, step, -1).mean((1, 3))
    sigma = radius / step
    reach = int(sigma * 3 + 1)
    kernel = np.exp(-(np.arange(-reach, reach + 1) / sigma) ** 2 / 2)
    kernel /= kernel.sum()
    for axis in (0, 1):
        pad = [(reach, reach) if i == axis else (0, 0) for i in range(3)]
        padded = np.pad(small, pad, mode="edge")
        size = small.shape[axis]
        small = sum(k * padded.take(range(i, i + size), axis=axis) for i, k in enumerate(kernel))
    if step == 1:
        return small
    grow = [np.asarray(Image.fromarray(small[..., i].astype("float32")).resize((w, h), Image.BICUBIC)) for i in range(small.shape[2])]
    return np.clip(np.dstack(grow), 0, None)


# ------------------------------------------------------------------ background


def background():
    """White, with a faint soft shadow hugging Saturn so it lifts off the page."""
    px, py = grid(W * SCALE, H * SCALE)
    x, y = px / SCALE - CX, py / SCALE - CY - 4
    along, across = x * np.cos(TILT) + y * np.sin(TILT), -x * np.sin(TILT) + y * np.cos(TILT)
    rings = np.exp(-(np.hypot(along / 235, across / 92)) ** 2.6)
    globe = np.exp(-(np.hypot(x, y) / 142) ** 4)
    dark = np.clip(.30 * rings + .20 * globe, 0, 1)[..., None]
    return np.array([255, 255, 255]) * (1 - dark) + np.array([38, 30, 66]) * dark


# --------------------------------------------------------------- Saturn


GROOVES = np.random.default_rng(3).random((3, 900))


def ring(rho):
    """(opacity, brightness) of the ring at `rho` planet radii, grooved like a record."""
    def lines(row, per_radius):
        return np.interp(rho * per_radius, np.arange(900), GROOVES[row])
    fine = .5 * lines(0, 38) + .3 * lines(1, 95) + .2 * lines(2, 210)
    shape = np.interp(rho, [1.20, 1.25, 1.46, 1.52, 1.93, 1.955, 2.01, 2.035, 2.20, 2.21, 2.235, 2.245, 2.31, 2.33],
                           [0, .16, .34, .86, .96, .05, .06, .8, .72, .08, .08, .66, .5, 0])
    return np.clip(shape * (.5 + .85 * fine), 0, 1), .45 + .95 * fine


def saturn(aa=2):
    w, h = W * SCALE * aa, 420 * SCALE * aa
    px, py = grid(w, h)
    sx, sy = px / (SCALE * aa) - CX, py / (SCALE * aa) - 210       # y points down
    x = (sx * np.cos(TILT) + sy * np.sin(TILT)) / R
    y = -(-sx * np.sin(TILT) + sy * np.cos(TILT)) / R              # y points up from here on
    d = np.hypot(x, y)
    z = np.sqrt(np.clip(1 - d ** 2, 0, None))
    p = np.dstack([x, y, z])
    sun = unit([-.10, .34, -.93])                                  # behind and above the planet
    pole = np.array([0, COS, SIN])

    # The body: nearly dark, with iridescent cloud bands just visible, and a blazing rim.
    lat = p @ pole
    swirl = lat + .05 * (fbm(np.dstack([x * 2, lat * 7, z * 2]), 91, 5) - .5)
    bands = ramp(swirl, [(-1, (20, 22, 60)), (-.6, (34, 60, 120)), (-.35, (96, 58, 130)), (-.12, (170, 84, 96)),
                         (.05, (196, 122, 92)), (.2, (88, 74, 150)), (.42, (40, 104, 150)), (.65, (128, 84, 150)), (1, (60, 70, 140))])
    bands *= (.72 + .6 * fbm(np.dstack([x * 3, swirl * 26, z * 3]), 17, 4))[..., None]
    lit = np.clip(p @ sun, 0, 1)
    fill = .13 + .55 * np.clip(p @ unit([-.7, .25, .65]), 0, 1) ** 1.5
    body = bands * fill[..., None] + smooth(0, .3, lit)[..., None] * np.array([255, 238, 218])
    edge = (1 - z) ** 5 * smooth(-.35, .75, p @ unit([-.2, 1, 0]))
    body += edge[..., None] * np.array([255, 196, 150]) * 1.1
    body += ((1 - z) ** 4 * smooth(.1, 1, -x - .2 * y))[..., None] * np.array([90, 130, 255]) * .5
    solid = np.clip((1 - d) * R * SCALE * aa + .5, 0, 1)

    # The rings: bright where the sunlight shines through them towards us.
    zr = -y * COS / SIN
    rho = np.sqrt(x ** 2 + y ** 2 + zr ** 2)
    alpha, tone = ring(rho)
    around = np.arctan2(zr, x)
    beam = .5 + .75 * np.exp(-((around - 1.95) / .75) ** 2) + .55 * np.exp(-((around + 2.35) / .7) ** 2) + .3 * np.exp(-((around + .5) / .5) ** 2)
    hue = ramp(rho, [(1.2, (96, 58, 110)), (1.45, (170, 82, 74)), (1.6, (214, 132, 78)), (1.8, (236, 178, 112)),
                     (1.95, (206, 134, 104)), (2.08, (128, 100, 176)), (2.33, (62, 78, 176))])
    light = hue * (tone * beam)[..., None] * .92
    front, back = alpha * (zr > 0), alpha * (zr <= 0)

    color, cover = np.zeros(d.shape + (3,)), np.zeros(d.shape)
    for rgb, a in ((light, back), (np.clip(body, 0, 255), solid), (light, front)):
        color, cover = rgb * a[..., None] + color * (1 - a[..., None]), a + cover * (1 - a)
    shrink = lambda v: v.reshape(h // aa, aa, w // aa, aa, -1).mean((1, 3))
    color, cover = shrink(color), shrink(cover[..., None])
    # Bloom: bright parts spill light. It is added as light, then turned back into colour + alpha.
    hot = np.clip(color - 120, 0, None)
    glow = blur(hot, 4) * .3 * cover
    glow *= np.array([1.05, .86, .74])
    color = color + glow
    cover = np.maximum(cover, np.clip(glow.max(-1, keepdims=True) / 255, 0, 1))
    color = np.minimum(color, 255 * np.maximum(cover, 1e-4))
    return np.dstack([color / np.maximum(cover, 1e-4), cover * 255])


# --------------------------------------------------------------- moons


def moon(seed, stops, craters=70, rays=0, seas=0, cracks=0, lumpy=0, size=128, aa=3):
    """A rocky moon: real dents for craters, lit from the upper left. `lumpy` ones are not round."""
    n, rng = size * aa, np.random.default_rng(seed)
    px, py = grid(n, n)
    x, y = (px / n * 2 - 1) * 1.04, -(py / n * 2 - 1) * 1.04
    angle = np.arctan2(y, x)
    edge = 1 - lumpy * (.55 * np.sin(angle + seed) ** 2 + .9 * fbm(np.dstack([np.cos(angle) + 3, np.sin(angle) + 3, 0 * x]) * 1.3, seed, 3))
    x, y = x / edge, y / edge
    d = np.hypot(x, y)
    z = np.sqrt(np.clip(1 - d ** 2, 0, None))
    p = np.dstack([x, y, z])
    rough = fbm(p * 3 + 5, seed + 9)
    height, bright = .10 * rough + .05 * fbm(p * 9 + 5, seed + 3, 4), np.zeros_like(x)
    for k in range(craters):  # a few big ones, many small
        c, r = unit(rng.normal(size=3) + [0, 0, .6]), .05 + .30 * rng.random() ** 5
        far = np.arccos(np.clip(p @ c, -1, 1)) / r
        height += r * .34 * (np.exp(-((far - 1) / .22) ** 2) * .55 - (1 - smooth(.55, 1, far)))
    for k in range(rays):
        c = unit([rng.uniform(-.6, .6), rng.uniform(-.6, .6), .8])
        far = np.arccos(np.clip(p @ c, -1, 1))
        side = unit(np.cross(c, [.3, 1, .2]))
        theta = np.arctan2(p @ np.cross(c, side), p @ side)
        streak = noise(np.dstack([np.cos(theta) * 6 + 9, np.sin(theta) * 6 + 9, np.full_like(x, k)]), seed + k) ** 2.5
        bright += np.exp(-(far / .09) ** 2) + streak * 1.3 * np.exp(-far / .35)
    color = ramp(np.clip((fbm(p * 1.8 + 7, seed + 20) - .3) / .4, 0, 1), stops)
    if seas:
        color *= (1 - seas * smooth(.47, .58, fbm(p * 1.4 + 9, seed + 31, 5)))[..., None]
    if cracks:
        line = np.abs(fbm(p * 1.7 + 4, seed + 40, 4) - .5)
        color = color + (np.exp(-(line / .012) ** 2) * cracks)[..., None] * (np.array([128, 74, 52]) - color)
    color = color * (.72 + .56 * rough)[..., None] + bright[..., None] * np.array([120, 116, 108])
    down, across = np.gradient(height, 2.08 / n)
    normal = p + np.dstack([-across, down, 0 * x]) * .6
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    light = np.clip(normal @ unit([-.62, .52, .58]), 0, 1) ** .8
    color = color * (.20 + 1.08 * light)[..., None]
    a = np.clip((1 - d) * n / 2 + .5, 0, 1)
    shrink = lambda v: v.reshape(size, aa, size, aa, -1).mean((1, 3))
    pa, al = shrink(np.clip(color, 0, 255) * a[..., None]), shrink(a[..., None])
    return np.dstack([pa / np.maximum(al, 1e-4), al * 255])


MOONS = [
    dict(stops=[(0, (150, 148, 146)), (1, (222, 219, 212))], rays=2, seas=.5),                            # like our Moon
    dict(stops=[(0, (92, 80, 74)), (1, (150, 132, 120))], craters=45, lumpy=.34),                         # dark potato
    dict(stops=[(0, (206, 214, 222)), (1, (250, 248, 240))], craters=12, cracks=.85),                     # cracked ice
    dict(stops=[(0, (176, 96, 44)), (.45, (232, 184, 92)), (1, (248, 226, 158))], craters=26, seas=.35),  # sulphur
    dict(stops=[(0, (110, 62, 50)), (1, (190, 118, 88))], craters=95, rays=1),                            # rust
    dict(stops=[(0, (70, 92, 150)), (.4, (120, 180, 190)), (.7, (214, 170, 170)), (1, (176, 130, 200))], rays=3, seas=.45),  # minerals
    dict(stops=[(0, (112, 128, 146)), (1, (176, 190, 202))], craters=110),                                # blue-grey, battered
    dict(stops=[(0, (150, 122, 92)), (1, (208, 184, 148))], craters=36, lumpy=.26),                       # tan rock
]


def save(name, image, quality):
    mode = "RGBA" if image.shape[2] == 4 else "RGB"
    Image.fromarray(np.clip(image, 0, 255).round().astype("uint8"), mode).save(OUT / name, quality=quality, method=6)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:] or ["sky", "saturn", "moons"]     # name one to render only that
    if "sky" in wanted:
        save("sky.webp", background(), 90)
    if "saturn" in wanted:
        save("saturn.webp", saturn(), 88)
    if "moons" in wanted:
        for i, look in enumerate(MOONS):
            save(f"moon{i}.webp", moon(100 + i * 50, **look), 88)
