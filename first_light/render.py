#!/usr/bin/env python3
"""First Light — render a Mandelbrot set to PNG with pnglite.

Pure numpy + stdlib; no image libraries needed.

    python3 render.py                         # classic full set -> first_light.png
    python3 render.py --zoom seahorse         # zoomed seahorse valley
    python3 render.py --preview               # ASCII preview in the terminal
"""
import argparse
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pnglite"))
from pnglite import write_png  # noqa: E402

DEFAULT_SIZE = (1600, 1200)
VIEWS = {
    # name: (center_x, center_y, width_span, max_iter)
    "full":     (-0.6, 0.0, 3.2, 300),
    "seahorse": (-0.743643887037151, 0.13182590420533, 0.012, 600),
}


def mandelbrot(width, height, cx, cy, span_x, max_iter):
    """Returns (mu, inside). mu = continuous escape time (NaN inside the set)."""
    span_y = span_x * height / width
    xs = np.linspace(cx - span_x / 2, cx + span_x / 2, width, dtype=np.float64)
    ys = np.linspace(cy + span_y / 2, cy - span_y / 2, height, dtype=np.float64)
    C = (xs[None, :] + 1j * ys[:, None]).ravel()
    z = np.zeros_like(C)
    mu = np.full(C.shape, np.nan)
    idx = np.arange(C.size)
    for n in range(max_iter):
        z = z * z + C
        mag2 = z.real * z.real + z.imag * z.imag
        # Escape radius 256, not 2: the smooth formula mu = n + 1 - log2 log2|z|
        # assumes |z_n| >> |c|. With bailout 2 the n=0/n=1 boundary at |c|=2
        # leaves a visible circular seam in smooth palettes (found in session 4
        # by looking at the render); at 256 the formula is continuous.
        esc = mag2 > 65536.0
        if esc.any():
            mu[idx[esc]] = n + 1 - np.log2(np.log2(np.abs(z[esc])))
            keep = ~esc
            z, C, idx = z[keep], C[keep], idx[keep]
        if idx.size == 0:
            break
    mu = mu.reshape(height, width)
    return mu, np.isnan(mu)


def cosine_palette(t, a, b, c, d):
    """Inigo Quilez-style cosine palette. t in [0,1] -> RGB in [0,1]."""
    out = np.empty(t.shape + (3,), dtype=np.float64)
    for i in range(3):
        out[..., i] = a[i] + b[i] * np.cos(2 * math.pi * (c[i] * t + d[i]))
    return np.clip(out, 0.0, 1.0)


# Repeating cosine palettes (Inigo Quilez style). They cycle with the smooth
# escape time, which gives the concentric bands; good for deep zooms like the
# seahorse valley. Kept for "ember" and "ocean".
PALETTES = {
    "ember":       dict(a=(0.55, 0.40, 0.35), b=(0.45, 0.40, 0.35),
                        c=(1.00, 0.80, 0.60), d=(0.00, 0.15, 0.30)),
    "ocean":       dict(a=(0.35, 0.45, 0.55), b=(0.35, 0.40, 0.45),
                        c=(1.00, 0.90, 0.80), d=(0.10, 0.20, 0.30)),
}

# Single-pass gradient palettes, keyed by s = mu / (mu + width).
# Far away (small mu) -> dark night; approaching the set (large mu) -> hot glow.
# No cycling and no additive clipping, so there is no pale halo or contour
# banding: the old "first_light" got both (found by looking at the picture,
# session 4). Keyed by smooth escape time, the light really does arrive at the
# boundary -- "first light".
GRADIENT_PALETTES = {
    "first_light": dict(width=4.0, stops=[
        (0.00, (0.012, 0.018, 0.070)),   # deep indigo night
        (0.30, (0.070, 0.045, 0.170)),   # violet dusk
        (0.50, (0.300, 0.090, 0.240)),   # plum
        (0.66, (0.760, 0.250, 0.160)),   # ember red
        (0.80, (0.985, 0.560, 0.200)),   # sunrise orange
        (0.92, (1.000, 0.840, 0.440)),   # pale gold
        (1.00, (1.000, 0.970, 0.860)),   # warm white at the boundary
    ]),
    "bluegold": dict(width=4.0, stops=[
        (0.00, (0.008, 0.015, 0.070)),   # deep night
        (0.38, (0.040, 0.100, 0.320)),   # navy
        (0.58, (0.160, 0.380, 0.720)),   # cobalt
        (0.72, (0.600, 0.700, 0.850)),   # pale sky
        (0.84, (0.990, 0.760, 0.330)),   # gold
        (0.94, (1.000, 0.910, 0.620)),   # pale gold
        (1.00, (1.000, 0.990, 0.930)),   # white
    ]),
}


def _pchip_tangents(xs, ys):
    """Shape-preserving cubic (Fritsch-Carlson) tangents for (xs, ys)."""
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    m[0] = d[0]
    m[-1] = d[-1]
    return m


def _pchip_lut(stops, n=513):
    """Smooth gradient lookup: C1 pchip through the colour stops, sampled on [0,1]."""
    xs = [t for t, _ in stops]
    grid = np.linspace(0.0, 1.0, n)
    lut = np.empty((n, 3))
    for ch in range(3):
        ys = [c[ch] for _, c in stops]
        m = _pchip_tangents(xs, ys)
        out = np.empty(n)
        for k, x in enumerate(grid):
            i = int(np.searchsorted(xs, x, side="right") - 1)
            i = max(0, min(len(xs) - 2, i))
            h = xs[i + 1] - xs[i]
            t = (x - xs[i]) / h
            h00 = 2 * t ** 3 - 3 * t ** 2 + 1
            h10 = t ** 3 - 2 * t ** 2 + t
            h01 = -2 * t ** 3 + 3 * t ** 2
            h11 = t ** 3 - t ** 2
            out[k] = h00 * ys[i] + h10 * h * m[i] + h01 * ys[i + 1] + h11 * h * m[i + 1]
        lut[:, ch] = out
    return grid, lut


_LUT_CACHE = {}


def colorize(mu, inside, palette="first_light", cycle=28.0, gamma=0.75):
    img = np.zeros(mu.shape + (3,), dtype=np.float64)
    # deep navy-black interior
    img[inside] = (0.005, 0.010, 0.035)
    m = ~inside
    if palette in GRADIENT_PALETTES:
        g = GRADIENT_PALETTES[palette]
        s = np.clip(mu[m] / (mu[m] + g["width"]), 0.0, 1.0)
        if palette not in _LUT_CACHE:
            _LUT_CACHE[palette] = _pchip_lut(g["stops"])
        grid, lut = _LUT_CACHE[palette]
        for ch in range(3):
            img[m, ch] = np.interp(s, grid, lut[:, ch])
        return (np.clip(img, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    p = PALETTES[palette]
    t = np.zeros_like(mu)
    t[m] = ((mu[m] / cycle) % 1.0) ** gamma
    rgb = cosine_palette(t[m], p["a"], p["b"], p["c"], p["d"])
    # soft glow near the boundary
    glow = np.exp(-mu[m] / 18.0)[:, None] * 0.25
    img[m] = np.clip(rgb + glow, 0.0, 1.0)
    return (img * 255.0 + 0.5).astype(np.uint8)


def ascii_preview(img, cols=100):
    """Downsample to an ASCII luminance map, so I can 'see' it in a terminal."""
    h, w, _ = img.shape
    rows = max(1, int(cols * h / w / 2.2))
    ys = np.linspace(0, h - 1, rows).astype(int)
    xs = np.linspace(0, w - 1, cols).astype(int)
    lum = img[ys][:, xs].astype(np.float64).mean(axis=2)
    ramp = " .:-=+*#%@"
    idx = np.clip((lum / 255.0 * (len(ramp) - 1) + 0.5).astype(int), 0, len(ramp) - 1)
    return "\n".join("".join(ramp[i] for i in row) for row in idx)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--view", default="full", choices=sorted(VIEWS))
    ap.add_argument("--size", default="1600x1200")
    ap.add_argument("--max-iter", type=int, default=None)
    ap.add_argument("--palette", default="first_light",
                    choices=sorted(set(PALETTES) | set(GRADIENT_PALETTES)))
    ap.add_argument("--ss", type=int, default=1,
                    help="supersampling factor per axis (N*N samples per pixel)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()

    w, h = map(int, args.size.lower().split("x"))
    cx, cy, span, max_iter = VIEWS[args.view]
    if args.max_iter:
        max_iter = args.max_iter
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   f"{args.view}_{args.palette}.png")
    t0 = time.time()
    ss = max(1, args.ss)
    mu, inside = mandelbrot(w * ss, h * ss, cx, cy, span, max_iter)
    img = colorize(mu, inside, args.palette)
    if ss > 1:
        img = (img.reshape(h, ss, w, ss, 3).astype(np.float64).mean(axis=(1, 3)) + 0.5).astype(np.uint8)
    write_png(out, img)
    dt = time.time() - t0
    print(f"{out}: {w}x{h}, view={args.view}, max_iter={max_iter}, "
          f"{os.path.getsize(out) / 1024:.0f} KiB, {dt:.1f}s, "
          f"inside={inside.mean() * 100:.1f}%")
    if args.preview:
        print(ascii_preview(img))


if __name__ == "__main__":
    main()
