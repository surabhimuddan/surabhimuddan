"""Ray-render Saturn and its rings into assets/saturn/. Run by hand after changing the look:

    pip install numpy pillow
    python scripts/render_saturn.py

The dashboard workflow only reads the saved PNG, so it needs neither library.
"""

from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "assets" / "saturn"
W, H = 500, 320            # size on the dashboard, in its units
SCALE, AA = 2, 3           # saved pixels per unit, and samples per pixel
R = 100.0                  # planet radius
TILT = np.radians(13)      # rotation on screen
SIN = 0.34                 # how far we look down on the ring plane
COS = np.sqrt(1 - SIN ** 2)
LIGHT = np.array([-.62, .48, .62]) / np.linalg.norm([-.62, .48, .62])
NORMAL = np.array([0, COS, SIN])


def ramp(t, stops):
    pos = [p for p, _ in stops]
    return np.stack([np.interp(t, pos, [c[i] for _, c in stops]) for i in range(3)], -1)


def ring_density(rho):
    """Opacity of the ring at a distance from the centre, with its gaps and fine grooves."""
    r = rho / R
    base = np.interp(r, [1.24, 1.30, 1.50, 1.56, 1.93, 1.97, 2.02, 2.06, 2.19, 2.21, 2.24, 2.27],
                        [0, .28, .42, .92, .95, .08, .1, .78, .7, .1, .6, 0])
    grooves = .78 + .12 * np.sin(r * 95) + .1 * np.sin(r * 233 + 1.7) + .07 * np.sin(r * 41)
    return np.clip(base * grooves, 0, 1)


def render():
    w, h = int(W * SCALE * AA), int(H * SCALE * AA)
    sx = (np.arange(w) + .5) / (SCALE * AA) - W / 2
    sy = H / 2 - (np.arange(h) + .5) / (SCALE * AA)
    sx, sy = np.meshgrid(sx, sy)
    x = sx * np.cos(TILT) - sy * np.sin(TILT)    # undo the on-screen rotation
    y = sx * np.sin(TILT) + sy * np.cos(TILT)
    light = np.array([LIGHT[0] * np.cos(TILT) - LIGHT[1] * np.sin(TILT),
                      LIGHT[0] * np.sin(TILT) + LIGHT[1] * np.cos(TILT), LIGHT[2]])

    # Planet
    d2 = x ** 2 + y ** 2
    disc = d2 < R ** 2
    z = np.sqrt(np.clip(R ** 2 - d2, 0, None))
    p = np.stack([x, y, z], -1)
    lat = (p @ NORMAL) / R
    wobble = lat + .012 * np.sin(x / 13 + lat * 21) + .006 * np.sin(x / 5.5 - lat * 47)
    color = ramp(wobble, [(-1, (38, 30, 92)), (-.7, (74, 62, 168)), (-.52, (52, 150, 196)), (-.36, (232, 190, 150)),
                          (-.22, (176, 106, 190)), (-.08, (255, 220, 176)), (.07, (238, 160, 150)),
                          (.2, (120, 210, 222)), (.34, (90, 108, 206)), (.5, (196, 130, 214)),
                          (.68, (70, 164, 204)), (1, (34, 38, 100))])
    color *= (1 + .07 * np.sin(wobble * 61) + .04 * np.sin(wobble * 143))[..., None]
    lambert = np.clip((p @ light) / R, 0, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = -(p @ NORMAL) / (light @ NORMAL)
    hit = np.linalg.norm(p + t[..., None] * light, axis=-1)
    shadow = 1 - .72 * np.where(t > 0, ring_density(hit), 0)
    shade = .07 + 1.08 * lambert ** .85 * shadow
    color = color * shade[..., None]
    rim = (1 - z / R) ** 2.6
    color += (rim * (.25 + .9 * np.clip(lambert + .25, 0, 1)))[..., None] * np.array([70, 190, 255])
    planet = np.dstack([np.clip(color, 0, 255), disc * 255.0])

    # Rings
    zr = -y * COS / SIN
    q = np.stack([x, y, zr], -1)
    rho = np.linalg.norm(q, axis=-1)
    alpha = ring_density(rho)
    rc = ramp(rho / R, [(1.24, (120, 90, 200)), (1.5, (186, 130, 232)), (1.6, (255, 214, 196)),
                        (1.78, (255, 244, 226)), (1.95, (164, 214, 255)), (2.07, (122, 232, 240)),
                        (2.27, (96, 140, 255))])
    b = q @ light
    soft = np.clip((R * 1.03 - np.linalg.norm(q - b[..., None] * light, axis=-1)) / (R * .08), 0, 1) * (b < 0)
    rc = rc * (1.04 - soft[..., None] * np.array([.66, .62, .48]))
    rc = np.clip(rc, 0, 255)
    # One picture, composited back to front at full resolution so there are no seams.
    color, cover = np.zeros(planet.shape[:2] + (3,)), np.zeros(planet.shape[:2])
    for rgb, a in ((rc, alpha * (zr <= 0)), (planet[..., :3], planet[..., 3] / 255), (rc, alpha * (zr > 0))):
        color = rgb * a[..., None] + color * (1 - a[..., None])     # premultiplied "over"
        cover = a + cover * (1 - a)
    small = lambda v: v.reshape(h // AA, AA, w // AA, AA, -1).mean((1, 3))
    pa, al = small(color), small(cover[..., None])
    rgba = np.dstack([np.clip(pa / np.maximum(al, 1e-6), 0, 255), al * 255]).round().astype("uint8")
    OUT.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, "RGBA").save(OUT / "saturn.png", optimize=True)


if __name__ == "__main__":
    render()
