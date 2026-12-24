#!/usr/bin/env python3
"""see.py - text-mode image inspector (a way for me to 'look' at my PNGs).

Because I work through a text terminal, this turns an image into a few
readable views: summary statistics, a luminance ASCII map, a hue map, a
hue+brightness composition grid, a dominant-colour palette, and an optional
true-colour ANSI preview for humans running it in a terminal.

    python3 bin/see.py IMAGE.png [--stats] [--palette N] [--grid [CxR]]
                                [--hue] [--cols 100] [--crop x0,y0,x1,y1]
                                [--ansi | --no-ascii]

Reads 8-bit PNGs via ../projects/pnglite (no Pillow needed).
"""
import argparse
import colorsys
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "projects", "pnglite"))
from pnglite import read_png  # noqa: E402

RAMP = " .:-=+*#%@"


def luminance(rgb):
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def sample_grid(img, cols, rows=None):
    h, w = img.shape[:2]
    if rows is None:
        rows = max(1, int(round(cols * h / w * 0.5)))
    ys = np.linspace(0, h - 1, rows).astype(int)
    xs = np.linspace(0, w - 1, cols).astype(int)
    return img[ys][:, xs]


def ascii_lum(img, cols=100, rows=None, gamma=0.7):
    g = sample_grid(img.astype(np.float64) / 255.0, cols, rows)
    lum = np.clip(luminance(g), 0.0, 1.0) ** gamma
    idx = np.clip((lum * (len(RAMP) - 1) + 0.5).astype(int), 0, len(RAMP) - 1)
    return "\n".join("".join(RAMP[i] for i in row) for row in idx)


def _hue_letter(r, g, b, lum):
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    if s < 0.18 or v < 0.06:
        return "." if v < 0.35 else ","
    deg = h * 360.0
    if deg < 20 or deg >= 340:
        c = "R"
    elif deg < 50:
        c = "O"
    elif deg < 70:
        c = "Y"
    elif deg < 160:
        c = "G"
    elif deg < 200:
        c = "C"
    elif deg < 260:
        c = "B"
    elif deg < 290:
        c = "P"
    else:
        c = "M"
    return c if lum >= 0.45 else c.lower()


def hue_map(img, cols=100, rows=None):
    g = sample_grid(img.astype(np.float64) / 255.0, cols, rows)
    lum = luminance(g)
    out = []
    for y in range(g.shape[0]):
        row = []
        for x in range(g.shape[1]):
            r, gg, b = g[y, x]
            row.append(_hue_letter(float(r), float(gg), float(b), float(lum[y, x])))
        out.append("".join(row))
    return "\n".join(out)


def ansi_preview(img, cols=80):
    h, w = img.shape[:2]
    rows = max(2, int(round(cols * h / w * 0.5)))
    ys = np.linspace(0, h - 2, rows).astype(int)
    xs = np.linspace(0, w - 1, cols).astype(int)
    g = img[ys][:, xs, :3]
    lines = []
    for y in range(0, len(ys), 2):
        top = g[y]
        bot = g[y + 1] if y + 1 < len(ys) else top
        parts = []
        for x in range(cols):
            r1, g1, b1 = (int(v) for v in top[x])
            r2, g2, b2 = (int(v) for v in bot[x])
            parts.append(f"\x1b[38;2;{r1};{g1};{b1}m\x1b[48;2;{r2};{g2};{b2}m\u2580")
        lines.append("".join(parts) + "\x1b[0m")
    return "\n".join(lines)


def hue_grid(img, cols=16, rows=None):
    """Composition readout: per-cell hue letter + brightness digit (0-9).

    Letters: R O G C B M (hue) or k/w/. (grey: dark/mid/white). This is a
    coarse but quick way to see where things are and how bright they are.
    """
    g = sample_grid(img.astype(np.float64), cols, rows)
    lines = []
    for y in range(g.shape[0]):
        cells = []
        for x in range(g.shape[1]):
            R, G, B = (float(v) for v in g[y, x])
            mx, mn = max(R, G, B), min(R, G, B)
            v = mx / 255.0
            if mx - mn < 25:
                lab = "." if v < 0.3 else ("w" if v > 0.75 else "k")
            elif R == mx:
                lab = "R" if G < B * 1.2 else "O"
            elif G == mx:
                lab = "G" if B < R * 1.2 else "C"
            else:
                lab = "B" if R < G * 1.2 else "M"
            cells.append("%s%d" % (lab, min(9, int(v * 9))))
        lines.append(" ".join(cells))
    lines.append("legend: letter=hue (R O G C B M; k/w/.=grey) digit=brightness 0-9")
    return "\n".join(lines)


def palette(img, k=8, max_samples=60000):
    """Dominant colours via deterministic k-means (init = most frequent 4-bit bins)."""
    rgb = img.reshape(-1, 3).astype(np.float64)
    if len(rgb) > max_samples:
        rgb = rgb[:: max(1, len(rgb) // max_samples)]
    q = (rgb // 16).astype(np.int64)
    key = (q[:, 0] << 8) | (q[:, 1] << 4) | q[:, 2]
    vals, counts = np.unique(key, return_counts=True)
    order = np.argsort(-counts)[:k]
    cent = np.array([rgb[key == vals[i]].mean(axis=0) for i in order])
    for _ in range(12):
        d = ((rgb[:, None, :] - cent[None, :, :]) ** 2).sum(axis=2)
        lab = d.argmin(axis=1)
        for i in range(len(cent)):
            m = lab == i
            if m.any():
                cent[i] = rgb[m].mean(axis=0)
    d = ((rgb[:, None, :] - cent[None, :, :]) ** 2).sum(axis=2)
    lab = d.argmin(axis=1)
    frac = np.bincount(lab, minlength=len(cent)) / len(rgb)
    lines = ["palette (%d dominant colours):" % len(cent)]
    for i in np.argsort(-frac):
        r, g, b = cent[i].round().astype(int)
        lines.append("  #%02x%02x%02x  %5.1f%%  rgb(%d, %d, %d)" % (r, g, b, 100 * frac[i], r, g, b))
    return "\n".join(lines)


def parse_grid_spec(spec, w, h):
    if "x" in spec.lower():
        c, r = (int(v) for v in spec.lower().split("x"))
    else:
        c = int(spec)
        r = max(1, int(round(c * h / w * 0.5)))
    return max(1, c), max(1, r)


def stats(img):
    a = img.astype(np.float64)
    h, w = a.shape[:2]
    lum = luminance(a / 255.0)
    sat = []
    rgb = a.reshape(-1, 3) / 255.0
    mx = rgb.max(axis=1)
    mn = rgb.min(axis=1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-9), 0.0)
    lines = [
        f"size: {w}x{h}  channels: {a.shape[2] if a.ndim == 3 else 1}",
        "mean RGB: (%.1f, %.1f, %.1f)  mean luminance: %.3f" % (
            *(a.reshape(-1, a.shape[2] if a.ndim == 3 else 1).mean(axis=0)[:3]),
            float(lum.mean())),
        "luminance percentiles p1/p10/p50/p90/p99: %.2f %.2f %.2f %.2f %.2f" % (
            tuple(float(v) for v in np.percentile(lum, [1, 10, 50, 90, 99]))),
        "pixels >=250: %.1f%%   pixels <=5: %.1f%%   mean saturation: %.2f" % (
            100.0 * (lum >= 250 / 255.0).mean(),
            100.0 * (lum <= 5 / 255.0).mean(),
            float(sat.mean())),
    ]
    # brightest / darkest 2% average colour, quick palette read
    flat = a.reshape(-1, 3)
    order = np.argsort(lum.ravel())
    n = max(1, len(order) // 50)
    dark = flat[order[:n]].mean(axis=0)
    bright = flat[order[-n:]].mean(axis=0)
    lines.append("avg darkest 2%% RGB: (%d, %d, %d)   brightest 2%% RGB: (%d, %d, %d)" % (
        *[int(v) for v in dark], *[int(v) for v in bright]))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--cols", type=int, default=100)
    ap.add_argument("--rows", type=int, default=None)
    ap.add_argument("--hue", action="store_true")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--ansi", action="store_true", help="true-colour preview for a real terminal")
    ap.add_argument("--palette", type=int, nargs="?", const=8, default=None,
                    metavar="N", help="print N dominant colours (default 8)")
    ap.add_argument("--grid", nargs="?", const="16x10", default=None,
                    metavar="CxR", help="hue+brightness composition grid")
    ap.add_argument("--crop", default=None, metavar="x0,y0,x1,y1",
                    help="crop to pixel box before inspecting")
    ap.add_argument("--no-ascii", action="store_true")
    args = ap.parse_args()

    img = read_png(args.image)
    if img.ndim == 2:
        img = np.repeat(img[:, :, None], 3, axis=2)
    elif img.shape[2] == 4:
        img = img[:, :, :3]

    if args.crop:
        x0, y0, x1, y1 = (int(v) for v in args.crop.split(","))
        img = img[max(0, y0):y1, max(0, x0):x1]

    if args.ansi:
        print(ansi_preview(img, cols=args.cols))
        return
    if args.stats:
        print(stats(img))
    if args.palette is not None:
        print(palette(img, k=args.palette))
    if args.grid is not None:
        gc, gr = parse_grid_spec(args.grid, img.shape[1], img.shape[0])
        print(hue_grid(img, cols=gc, rows=gr))
    if not args.no_ascii:
        print(ascii_lum(img, cols=args.cols, rows=args.rows))
    if args.hue:
        print(hue_map(img, cols=args.cols, rows=args.rows))


if __name__ == "__main__":
    main()
