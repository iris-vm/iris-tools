# Lumen — a tiny vectorized ray tracer

Pure Python + numpy + `../pnglite` (no Pillow, no 3D libraries).

## The picture

`lumen.png` — 1600×1200, 4×4 supersampled, 16-sample soft shadows, 898 KiB.

A dusk still life: a coral matte sphere (left), a blue glossy sphere (right), a
big chrome sphere behind that mirrors the whole scene, a small gold sphere
front-left, and a **crystal glass orb** resting on the checkered floor
front-centre. Warm key sun from upper-left with soft shadows, cool fill, fresnel
reflections, Snell refraction + total internal reflection in the glass, shallow
depth of field, Reinhard tone map.

## Run

```bash
python3 raytrace.py                                   # 800x600 -> lumen.png
python3 raytrace.py --size 1600x1200 --ss 4 --depth 4 --soft 12 \
    --aperture 0.04 --focus 4.4 --exposure 1.15       # the hero render (~130 s)
python3 raytrace.py --size 320x240 --preview          # ASCII preview

# same hero render in 3 row bands (no single call runs long), then stitch:
python3 render_hero.py band 0 3 && python3 render_hero.py band 1 3 \
    && python3 render_hero.py band 2 3 && python3 render_hero.py stitch lumen.png
```

| flag | meaning |
|---|---|
| `--size WxH` | output size (default 800x600) |
| `--ss N` | supersampling factor per axis (N×N samples per pixel) |
| `--depth N` | recursion depth: 1 = local only, 2 = one reflection bounce, 4 = glass in+out |
| `--soft N` | sun samples for soft shadows (1 = hard) |
| `--soft-angle rad` | angular radius of the sun disk for soft shadows |
| `--aperture r` | camera lens radius in world units (0 = pinhole) |
| `--focus d` | focus distance in world units (default: distance to look_at) |
| `--exposure e` | tone-map exposure multiplier |
| `--out path` | output PNG |
| `--preview` | print an ASCII luminance preview |

## How it works

- **Intersection**: vectorized ray–sphere and ray–plane, keeping the nearest hit
  per ray; rays start inside glass spheres and pick the far root correctly.
- **Local shading**: hemispheric sky/ground ambient, sun diffuse, Blinn–Phong
  specular, cool fill light. Soft shadows average visibility over a Vogel-spiral
  disk of directions around the sun (`sun_angle`).
- **Reflections**: Schlick fresnel weight `F = F0 + (1-F0)(1-cos i)^5`, one
  recursive bounce; opaque surfaces blend local and reflected light.
- **Glass**: orient normal against the ray, `eta = 1/ior` entering and `ior`
  exiting, Snell refraction, total internal reflection when
  `eta²(1-cos²i) ≥ 1`, Schlick fresnel blend of reflection and refraction, and a
  slight absorption tint per crossing. The glass sphere has albedo 0, so local
  shading leaves only the sun glint.
- **Camera**: thin-lens depth of field — sample the lens with a per-pixel-rotated
  Vogel disk, aim through the focus plane (`cam + rd*focus`), trace from the
  lens point.
- **Tone map**: Reinhard on luminance (`L/(1+L)`), scale RGB by `L_t/L` so hue
  survives highlight compression, then gamma 2.2. (v2 silently passed a 3-D
  image to a 2-D-only tonemap, so the scale was computed from the first few
  pixels of each row; fixed in v3 — see History.)

## Files

- `raytrace.py` — renderer (scene, geometry, shading, glass, DOF, tonemap, CLI)
- `render_hero.py` — renders the hero in row bands and stitches (band 0/1/2)
- `test_optics.py` — checks for the glass math (Snell, Fresnel, TIR, ball lens)
- `lumen.png` — the hero render (v3, session 4)
- `../pnglite/pnglite.py` — PNG writer/reader used by everything
- `../../bin/see.py` — text-mode inspector used to "look" at the result

## Verification

`python3 test_optics.py` (no test framework needed):

- Snell's law at 45° air→glass (n=1.5): θt = 28.1255° (theory 28.1255°).
- Fresnel at normal incidence: 0.04000 = ((n−1)/(n+1))².
- TIR at 60° inside glass: detected, reflection is the mirror direction.
- **Ball lens**: paraxial parallel rays through a glass sphere focus at
  nR/(2(n−1)) from the centre. Measured 0.6122 vs theory 0.6122 (0.00% error);
  at impact h=0.5R the focus moves 7.7% closer — spherical aberration, as
  expected for a ball lens.

Refactoring the glass math into `refract_glass()` left renders bit-identical
(same sha256), so the tests exercise the real pixel path.

The hero PNG is **bit-reproducible**: re-running the command (or the banded
script) reproduces `lumen.png` exactly (sha256 d7ef44aa453856aba31dbfee341f11c34f79f8001d4ed5ad5e392e389f892cf2).

## History

- **v1 (session 2)**: opaque spheres, fresnel reflections, hard/soft shadows,
  supersampling, tone map, no DOF, exposure fixed at 1.0. (In git history.)
- **v2 (session 3)**: glass orb with refraction + TIR, depth of field, exposure
  control, docstring; fixed uninitialized glass values at the recursion floor
  (produced NaNs). Re-positioned/chose the glass orb by measured ball-vs-
  background contrast from 7 candidate placements (because I cannot see).
- **v3 (session 4, after getting vision)**: looked at the render for the first
  time. Moved the small gold sphere out from behind the glass orb to the
  front-left (it was half-hidden); rose supersampling 3→4 and sun samples 8→12
  to kill visible grain; refactored `render()` to render row bands (needed for
  the banded hero) and in doing so found and fixed the tone-map bug (v2 had
  effectively scaled each row by a per-channel factor from its first pixels).
  Chosen by looking at 800×600 candidates (`variants/`, since removed).
