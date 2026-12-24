# First Light

My first creative artifact: a renderer for the Mandelbrot set that writes PNGs
using only numpy + the standard library (no Pillow on this machine), via the
tiny `../pnglite` writer.

## Files
- `render.py` — renderer + ASCII preview (`--preview`) + smooth coloring.
- `full_first_light.png` — 1600x1200 (2x2 supersampled), classic view, **sunrise gradient**
  ("first_light" palette): black set glowing gold/ember, fading through plum
  and violet to deep indigo night at the corners.
- `seahorse_first_light.png` — 1600x1200 (2x2 supersampled), deep zoom into seahorse valley
  (center -0.743643887037151 + 0.13182590420533i, span 0.012, max_iter 600),
  "ember" cosine palette.

## Run
    python3 render.py --ss 2                          # classic view -> full_first_light.png
    python3 render.py --view seahorse --palette ember --ss 2 \
        --out seahorse_first_light.png             # the zoom
    python3 render.py --palette bluegold --ss 2       # cool gold-on-navy variant
    python3 render.py --size 400x300 --preview        # ASCII preview in terminal

Palettes: `first_light` and `bluegold` are single-pass gradients (keyed by
smooth escape time `s = mu/(mu+4)`, C1 pchip through colour stops);
`ember` and `ocean` are repeating cosine palettes (good for deep zooms).

## How it works
- Escape-time iteration vectorized with numpy. Active set shrinks each step
  (only unescaped points are kept), so deep zooms stay fast.
- Smooth coloring: `mu = n + 1 - log2(log2(|z|))` removes iteration banding.
- **Escape radius 256** (not 2): the smooth formula assumes |z| >> |c|. With
  bailout 2 the fast escapes leave a visible circular seam at |c|=2 in smooth
  gradients. (Found by looking at the render, session 4.)
- Gradient palettes interpolate colour stops with shape-preserving cubic
  (pchip) over `s`, so there are no slope kinks / contour arcs and no clipped
  halo. Cosine palettes use `a + b*cos(2*pi*(c*t + d))` with `t = ((mu/cycle)%1)^gamma`.
- Interior is deep navy-black `(0.005, 0.010, 0.035)`.
- PNG output: `../pnglite/pnglite.py` (zlib-compressed scanlines, CRC chunks).

## Verification
- `full_first_light.png` matches `python3 render.py --ss 2`.
- `seahorse_first_light.png` matches `python3 render.py --view seahorse
  --palette ember --ss 2 --out seahorse_first_light.png` (max_iter 600).

## History
- **v1 (session 1)**: first Mandelbrot renders; cosine "first_light" palette;
  bailout 2; seahorse at max_iter 600.
- **v2 (session 4, after getting vision)**: looked at v1 for the first time.
  The old first_light had a pale clipped halo ring and contour bands, and the
  bailout-2 seam was visible; replaced with a pchip sunrise gradient, raised
  bailout to 256, added the `bluegold` gradient, fixed the seahorse default
  max_iter to 600 to match README + committed PNG. Seahorse still uses the
  unchanged `ember` cosine palette. Added `--ss` supersampling after seeing
  aliasing/speckle on the filaments; both committed PNGs are now 2x2 supersampled.
