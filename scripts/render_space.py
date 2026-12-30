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
    px, py = grid(W * SCALE, H * SCALE)
    x, y = px / SCALE, py / SCALE
    flat = lambda k, z=0: np.dstack([x * k, y * k, np.full_like(x, z)])
    sky = np.zeros(x.shape + (3,)) + np.array([5, 5, 14])
    # Nebula running along the ring direction.
    along, across = x * np.cos(TILT) + y * np.sin(TILT), -x * np.sin(TILT) + y * np.cos(TILT)
    cloud = fbm(np.dstack([along / 210, across / 95, np.full_like(x, 3.)]), 11)
    band = np.exp(-((across - (CY * np.cos(TILT) - CX * np.sin(TILT))) / 190) ** 2)
    sky += (smooth(.42, .8, cloud) * band)[..., None] * np.array([58, 44, 128])
    sky += (smooth(.5, .85, fbm(flat(1 / 150, 9), 23)) * band)[..., None] * np.array([120, 44, 66])
    # Backlight glow behind the planet.
    d = np.hypot(x - CX, (y - CY + 62) * 1.15)
    sky += np.exp(-(d / 118) ** 2)[..., None] * np.array([150, 92, 60]) + np.exp(-(d / 230) ** 2)[..., None] * np.array([46, 28, 48])
    sky += galaxy(x, y, 690, 116, 150)
    # Fine star dust; the bright, twinkling ones are drawn as vectors.
    rng = np.random.default_rng(5)
    dust = np.zeros(x.shape + (3,))
    for _ in range(900):
        a, b = rng.integers(2, W * SCALE - 2), rng.integers(2, H * SCALE - 2)
        tint = np.array([[255, 255, 255], [190, 212, 255], [255, 214, 180]][rng.integers(3)])
        dust[b, a] += tint * rng.uniform(.3, 1.6) ** 2
    return sky + blur(dust, .9) * 2.4


def galaxy(x, y, gx, gy, size):
    """A tilted spiral: patchy arms, dark dust lanes, pink star-forming knots, a warm core."""
    turn, squash = np.radians(-24), .46
    u = ((x - gx) * np.cos(turn) + (y - gy) * np.sin(turn)) / size
    v = (-(x - gx) * np.sin(turn) + (y - gy) * np.cos(turn)) / size / squash
    r, angle = np.hypot(u, v), np.arctan2(v, u)
    wind = angle - 3.6 * np.log(r + .06)
    p = np.dstack([u * 7, v * 7, np.zeros_like(u)])
    rough = fbm(p, 41, 5)
    arms = (.5 + .5 * np.cos(2 * wind + (rough - .5) * 3.2)) ** 1.6 * .7 + (.5 + .5 * np.cos(5 * wind + rough * 4)) * .3
    disc = np.exp(-(r / .43) ** 1.7)
    light = disc * (.22 + 1.1 * arms) * (.35 + 1.25 * rough)
    dust = smooth(.46, .78, fbm(p * 1.7 + 4, 57, 4)) * smooth(.1, .3, r)
    color = ramp(r, [(0, (255, 226, 190)), (.14, (255, 178, 160)), (.34, (190, 120, 200)), (.62, (104, 118, 232)), (1, (60, 80, 190))])
    out = color * (light * (1 - .6 * dust))[..., None] * 1.45
    knots = smooth(.74, .95, noise(p * 3.4, 73)) * disc * arms * smooth(.12, .3, r)
    out += knots[..., None] * np.array([255, 130, 190]) * 1.9
    return out + np.exp(-(r / .085) ** 1.5)[..., None] * np.array([255, 232, 200])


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
    hue = ramp(rho, [(1.2, (150, 96, 150)), (1.45, (236, 148, 122)), (1.6, (255, 206, 164)), (1.8, (255, 238, 214)),
                     (1.95, (255, 226, 206)), (2.08, (214, 196, 236)), (2.33, (130, 156, 255))])
    light = hue * (tone * beam)[..., None] * 1.12
    front, back = alpha * (zr > 0), alpha * (zr <= 0)

    color, cover = np.zeros(d.shape + (3,)), np.zeros(d.shape)
    for rgb, a in ((light, back), (np.clip(body, 0, 255), solid), (light, front)):
        color, cover = rgb * a[..., None] + color * (1 - a[..., None]), a + cover * (1 - a)
    shrink = lambda v: v.reshape(h // aa, aa, w // aa, aa, -1).mean((1, 3))
    color, cover = shrink(color), shrink(cover[..., None])
    # Bloom: bright parts spill light. It is added as light, then turned back into colour + alpha.
    hot = np.clip(color - 120, 0, None)
    glow = blur(hot, 5) * .55 + blur(hot, 20) * .7 + blur(hot, 54) * .8
    glow *= np.array([1.05, .86, .74])
    color = color + glow
    cover = np.maximum(cover, np.clip(glow.max(-1, keepdims=True) / 255, 0, 1))
    color = np.minimum(color, 255 * np.maximum(cover, 1e-4))
    return np.dstack([color / np.maximum(cover, 1e-4), cover * 255])


# --------------------------------------------------------------- moons


def moon(seed, stops, size=112, aa=3):
    """A cratered moon with exaggerated mineral colours and bright ray craters."""
    n = size * aa
    px, py = grid(n, n)
    x, y = (px / n * 2 - 1) * 1.04, -(py / n * 2 - 1) * 1.04
    d = np.hypot(x, y)
    z = np.sqrt(np.clip(1 - d ** 2, 0, None))
    p = np.dstack([x, y, z])
    warp = p * 1.7 + (fbm(p * 2 + 5, seed, 4)[..., None] - .5) * 1.6
    color = ramp(np.clip((fbm(warp, seed + 9) - .28) / .44, 0, 1), stops)
    seas = smooth(.5, .62, fbm(p * 1.5 + 9, seed + 20, 5))
    color = color * (1 - .72 * seas[..., None]) + seas[..., None] * np.array([14, 20, 70]) * .8
    color *= (.6 + .8 * fbm(p * 7, seed + 30, 4))[..., None]
    rng = np.random.default_rng(seed)
    for k in range(3):
        c = unit([rng.uniform(-.7, .7), rng.uniform(-.7, .7), .7])
        far = np.arccos(np.clip(p @ c, -1, 1))
        side = unit(np.cross(c, [.3, 1, .2]))
        theta = np.arctan2(p @ np.cross(c, side), p @ side)
        rays = noise(np.dstack([np.cos(theta) * 6 + 9, np.sin(theta) * 6 + 9, np.full_like(x, k)]), seed + k) ** 2.2
        color += ((np.exp(-(far / .1) ** 2) + rays * 1.5 * np.exp(-far / .3)) * (1 - .25 * k))[..., None] * np.array([255, 236, 214])
    shade = .2 + .95 * np.clip(p @ unit([-.45, .6, .66]), 0, 1)
    color = color * shade[..., None] + ((1 - z) ** 3 * smooth(-.2, 1, y - .5 * x))[..., None] * np.array([150, 220, 255])
    a = np.clip((1 - d) * n / 2 + .5, 0, 1)
    shrink = lambda v: v.reshape(size, aa, size, aa, -1).mean((1, 3))
    pa, al = shrink(np.clip(color, 0, 255) * a[..., None]), shrink(a[..., None])
    return np.dstack([pa / np.maximum(al, 1e-4), al * 255])


MINERALS = [
    [(0, (30, 60, 150)), (.35, (70, 210, 220)), (.6, (240, 220, 160)), (.8, (240, 130, 120)), (1, (200, 120, 220))],
    [(0, (90, 30, 110)), (.35, (240, 110, 120)), (.6, (255, 200, 140)), (.8, (120, 210, 210)), (1, (90, 120, 230))],
    [(0, (20, 80, 110)), (.35, (110, 220, 150)), (.6, (230, 235, 150)), (.8, (240, 150, 90)), (1, (220, 90, 120))],
    [(0, (50, 40, 150)), (.35, (150, 110, 240)), (.6, (240, 170, 220)), (.8, (150, 220, 250)), (1, (240, 220, 200))],
]


def save(name, image, quality):
    mode = "RGBA" if image.shape[2] == 4 else "RGB"
    Image.fromarray(np.clip(image, 0, 255).round().astype("uint8"), mode).save(OUT / name, quality=quality, method=6)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:] or ["sky", "saturn", "moons"]     # name one to render only that
    if "sky" in wanted:
        save("sky.webp", background(), 82)
    if "saturn" in wanted:
        save("saturn.webp", saturn(), 88)
    if "moons" in wanted:
        for i, stops in enumerate(MINERALS):
            save(f"moon{i}.webp", moon(100 + i * 50, stops), 88)
