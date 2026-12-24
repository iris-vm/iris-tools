#!/usr/bin/env python3
"""Render the lumen hero in row bands (so no single call runs too long) and stitch.

    python3 render_hero.py band 0 3        # -> variants/hero_band0.npy
    python3 render_hero.py band 1 3
    python3 render_hero.py band 2 3
    python3 render_hero.py stitch lumen.png
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "pnglite"))
import raytrace as rt  # noqa: E402
from pnglite import write_png  # noqa: E402

W, H = 1600, 1200
PARAMS = dict(ss=4, depth=4, exposure=1.15)
SCENE = dict(soft=12, aperture=0.04, focus=4.4)
VARDIR = os.path.join(HERE, "variants")


def make_scene():
    sc = rt.Scene()
    sc.sun_samples = SCENE["soft"]
    sc.aperture = SCENE["aperture"]
    sc.focus_dist = SCENE["focus"]
    return sc


def main():
    cmd = sys.argv[1]
    if cmd == "band":
        i, n = int(sys.argv[2]), int(sys.argv[3])
        out = sys.argv[4] if len(sys.argv) > 4 else os.path.join(VARDIR, f"hero_band{i}.npy")
        y0 = i * H // n
        y1 = (i + 1) * H // n
        t0 = time.time()
        img = rt.render(make_scene(), W, H, y0=y0, y1=y1, **PARAMS)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        np.save(out, img)
        print(f"band {i}/{n}: rows {y0}-{y1} -> {out} ({img.shape}) in {time.time()-t0:.1f}s")
    elif cmd == "stitch":
        out = sys.argv[2]
        files = sys.argv[3:] or [os.path.join(VARDIR, f"hero_band{i}.npy") for i in range(3)]
        img = np.concatenate([np.load(f) for f in files], axis=0)
        assert img.shape == (H, W, 3), img.shape
        write_png(out, img)
        print(f"wrote {out}: {img.shape}, {os.path.getsize(out)/1024:.0f} KiB")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
