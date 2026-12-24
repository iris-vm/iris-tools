#!/usr/bin/env python3
"""Lumen — a tiny vectorized ray tracer (numpy + pnglite).

Scene: a few spheres (including a refracting glass orb) on a checkered floor,
lit by a warm sun at dusk, with sky/ground ambient, hard or soft shadows,
Phong highlights, fresnel-weighted reflections, Snell refraction + TIR in
glass, camera depth of field, supersampling and a luminance-preserving tone map.

    python3 raytrace.py                                          # 800x600 -> lumen.png
    python3 raytrace.py --size 1600x1200 --ss 3 --depth 4 --soft 8 \
        --aperture 0.04 --focus 4.4 --exposure 1.15
    python3 raytrace.py --size 320x240 --preview                 # ASCII preview

Flags: --ss supersampling, --depth reflection/refraction depth (4 = glass
in+out), --soft sun samples for soft shadows, --aperture camera lens radius
(0 = pinhole), --focus focus distance, --exposure tone-map exposure.
"""
import argparse
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pnglite"))
from pnglite import write_png  # noqa: E402

EPS = 1e-6


def norm(v):
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


def _sun_disk(k):
    """k deterministic points in the unit disk (Vogel spiral) for soft shadows."""
    if k <= 1:
        return np.zeros((1, 2))
    i = np.arange(k, dtype=np.float64) + 0.5
    r = np.sqrt(i / k)
    a = i * 2.399963229728653  # golden angle
    return np.stack([r * np.cos(a), r * np.sin(a)], axis=1)


class Sphere:
    def __init__(self, center, radius, albedo, mat):
        self.center = np.asarray(center, dtype=np.float64)
        self.radius = float(radius)
        self.albedo = np.asarray(albedo, dtype=np.float64)
        self.mat = mat


# Materials: kd diffuse, ks specular, shininess, refl (F0 base reflectance), tint
MATS = {
    "coral":  dict(kd=0.88, ks=0.30, shininess=48.0, refl=0.04, tint=(1.00, 0.95, 0.92)),
    "blue":   dict(kd=0.85, ks=0.40, shininess=64.0, refl=0.06, tint=(0.90, 0.95, 1.00)),
    "gold":   dict(kd=0.80, ks=0.95, shininess=110.0, refl=0.55, tint=(1.00, 0.80, 0.42)),
    "chrome": dict(kd=0.06, ks=0.90, shininess=180.0, refl=0.92, tint=(0.93, 0.96, 1.00)),
    "glass":  dict(kd=0.00, ks=0.90, shininess=280.0, refl=0.04, tint=(0.93, 0.985, 1.00), ior=1.45),
    "floor":  dict(kd=0.85, ks=0.12, shininess=48.0, refl=0.12, tint=(1.00, 1.00, 1.00)),
}


class Scene:
    def __init__(self):
        self.floor_y = -1.0
        self.spheres = [
            # coral matte sphere, front-left
            Sphere((-1.30, -0.28, 0.10), 0.72, (0.92, 0.24, 0.13), MATS["coral"]),
            # blue glossy sphere, right
            Sphere((1.05, -0.55, -0.35), 0.45, (0.10, 0.32, 0.88), MATS["blue"]),
            # small gold sphere, front-left of the glass orb (moved out from behind it in v3)
            Sphere((-0.60, -0.82, 0.55), 0.18, (0.95, 0.70, 0.24), MATS["gold"]),
            # big chrome sphere, back-center
            Sphere((0.30, 0.00, -1.95), 1.00, (0.85, 0.87, 0.90), MATS["chrome"]),
            # crystal glass ball, resting on the floor front-centre
            Sphere((0.15, -0.62, 0.90), 0.38, (0.0, 0.0, 0.0), MATS["glass"]),
        ]
        self.cam = np.array([0.30, 1.00, 5.00])
        self.look_at = np.array([0.00, 0.40, -1.00])
        self.fov = 42.0
        # key light: warm sun from upper-left, slightly behind the camera
        self.sun_dir = norm((-0.66, 0.36, 0.44))
        self.sun_col = np.array([1.00, 0.84, 0.64]) * 2.3
        # cool fill light from the right-front, no shadows
        self.fill_dir = norm((0.78, 0.28, 0.55))
        self.fill_col = np.array([0.30, 0.42, 0.62]) * 0.55
        # shadow softness: 1 sample = hard shadow; >1 = cone of sun samples
        self.sun_samples = 1
        self.sun_angle = 0.06  # angular radius in radians (~3.4 deg)
        # camera depth of field (0 aperture = pinhole, sharp)
        self.aperture = 0.0
        self.focus_dist = None  # None -> distance to look_at
        self.sky_amb = np.array([0.16, 0.24, 0.40])
        self.gnd_amb = np.array([0.09, 0.07, 0.05])
        self.floor_c1 = np.array([0.42, 0.39, 0.35])
        self.floor_c2 = np.array([0.022, 0.024, 0.032])

    # ---- sky -----------------------------------------------------------
    def sky(self, rd):
        y = rd[:, 1]
        # three-stop twilight gradient: warm horizon -> rose -> deep blue
        c0 = np.array([1.35, 0.42, 0.11])
        c1 = np.array([0.24, 0.075, 0.17])
        c2 = np.array([0.006, 0.022, 0.20])
        t1 = np.clip(y / 0.10, 0.0, 1.0)[:, None]
        t2 = np.clip((y - 0.10) / 0.18, 0.0, 1.0)[:, None]
        col = c0 * (1.0 - t1) + c1 * t1
        col = col * (1.0 - t2) + c2 * t2
        down = np.clip(-y, 0.0, 1.0)[:, None]
        col = col * (1.0 - down) + np.array([0.050, 0.040, 0.050]) * down
        # soft warm glow toward the key light
        s = np.clip(rd @ self.sun_dir, 0.0, 1.0)[:, None]
        col = col + np.array([1.0, 0.65, 0.35]) * (0.08 * s ** 6 + 1.00 * s ** 300)
        return col


# ---- geometry ---------------------------------------------------------
def intersect(scene, ro, rd):
    """Nearest hit along rays. Returns (t, obj_id); obj_id -1 = miss."""
    n = rd.shape[0]
    best_t = np.full(n, np.inf)
    best_id = np.full(n, -1, dtype=np.int32)

    # floor plane y = floor_y
    dy = rd[:, 1]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (scene.floor_y - ro[:, 1]) / dy
    valid = (np.abs(dy) > 1e-12) & (t > EPS)
    if valid.any():
        best_t[valid] = t[valid]
        best_id[valid] = len(scene.spheres)  # floor id

    # spheres
    for i, s in enumerate(scene.spheres):
        oc = ro - s.center
        b = np.einsum("ij,ij->i", oc, rd)
        c = np.einsum("ij,ij->i", oc, oc) - s.radius * s.radius
        disc = b * b - c
        m = disc > 0.0
        if not m.any():
            continue
        mm = np.nonzero(m)[0]
        sq = np.sqrt(disc[mm])
        t0 = -b[mm] - sq
        t1 = -b[mm] + sq
        tt = np.where(t0 > EPS, t0, t1)
        tt = np.where(tt > EPS, tt, np.inf)
        upd = tt < best_t[mm]
        if upd.any():
            ii = mm[upd]
            best_t[ii] = tt[upd]
            best_id[ii] = i
    return best_t, best_id


def normals(scene, oid, P):
    n = np.empty_like(P)
    for i, s in enumerate(scene.spheres):
        m = oid == i
        if m.any():
            n[m] = (P[m] - s.center) / s.radius
    m = oid == len(scene.spheres)
    if m.any():
        n[m] = (0.0, 1.0, 0.0)
    return n


def surface(scene, oid, P):
    """Per-hit albedo and material parameters."""
    n = P.shape[0]
    alb = np.empty((n, 3))
    kd = np.empty(n)
    ks = np.empty(n)
    shin = np.empty(n)
    refl = np.empty(n)
    tint = np.empty((n, 3))
    for i, s in enumerate(scene.spheres):
        m = oid == i
        if m.any():
            alb[m] = s.albedo
            kd[m] = s.mat["kd"]
            ks[m] = s.mat["ks"]
            shin[m] = s.mat["shininess"]
            refl[m] = s.mat["refl"]
            tint[m] = s.mat["tint"]
    m = oid == len(scene.spheres)
    if m.any():
        p = P[m]
        parity = (np.floor(p[:, 0]) + np.floor(p[:, 2])).astype(np.int64) & 1
        c = np.where((parity == 0)[:, None], scene.floor_c1, scene.floor_c2)
        # fade the checker toward its average with distance (less moire, softer horizon)
        dist = np.linalg.norm(p - scene.cam, axis=1)
        fade = np.clip((dist - 9.0) / 14.0, 0.0, 1.0)[:, None]
        avg = 0.5 * (scene.floor_c1 + scene.floor_c2)
        alb[m] = c * (1.0 - fade) + avg * fade
        mm = MATS["floor"]
        kd[m] = mm["kd"]
        ks[m] = mm["ks"]
        shin[m] = mm["shininess"]
        refl[m] = mm["refl"]
        tint[m] = mm["tint"]
    return alb, kd, ks, shin, refl, tint


# ---- shading ----------------------------------------------------------
def shade_local(scene, P, nr, V, oid):
    """Ambient + sun diffuse + Phong specular with hard shadows."""
    alb, kd, ks, shin, refl, tint = surface(scene, oid, P)

    # hemispheric ambient
    w = (0.5 + 0.5 * nr[:, 1])[:, None]
    amb = scene.sky_amb * w + scene.gnd_amb * (1.0 - w)
    col = alb * amb * (0.55 * kd[:, None])

    L = scene.sun_dir
    ndl = np.clip(nr @ L, 0.0, 1.0)

    # shadow rays toward the sun: one ray (hard), or a small cone (soft)
    src = P + nr * 1e-4
    if scene.sun_samples <= 1:
        _, sid = intersect(scene, src, np.broadcast_to(L, P.shape))
        lit = (sid < 0).astype(np.float64)
    else:
        up = np.array([0.0, 1.0, 0.0])
        u = np.cross(L, up)
        if np.linalg.norm(u) < 1e-6:
            u = np.array([1.0, 0.0, 0.0])
        u = norm(u)
        v = np.cross(L, u)
        tan_a = math.tan(scene.sun_angle)
        lit = np.zeros(P.shape[0])
        for du, dv in _sun_disk(scene.sun_samples):
            Ld = norm(L + tan_a * (du * u + dv * v))
            _, sid = intersect(scene, src, np.broadcast_to(Ld, P.shape))
            lit += (sid < 0)
        lit /= scene.sun_samples

    diff = alb * (kd * ndl * lit)[:, None] * scene.sun_col
    H = L + V
    H /= np.maximum(np.linalg.norm(H, axis=1, keepdims=True), 1e-12)
    ndh = np.clip(np.einsum("ij,ij->i", nr, H), 0.0, 1.0)
    spec = (ks * lit * np.where(ndl > 0, ndh ** shin, 0.0))[:, None] * scene.sun_col

    # cool fill light (no shadows)
    Lf = scene.fill_dir
    ndl_f = np.clip(nr @ Lf, 0.0, 1.0)
    fill = alb * (kd * ndl_f)[:, None] * scene.fill_col
    return col + diff + spec + fill, refl, tint


def refract_glass(d, n_out, ior):
    """Snell refraction + Schlick fresnel at a glass/air interface.

    d: unit incoming directions (N,3); n_out: outward surface normals (N,3);
    ior: refractive index of the glass (array, N). Handles entering/exiting
    automatically (normal is oriented against the ray) and total internal
    reflection. Returns (n_or, tir, fres, rdir, tdir).
    """
    d = np.asarray(d, dtype=np.float64)
    n_out = np.asarray(n_out, dtype=np.float64)
    ior = np.asarray(ior, dtype=np.float64)
    entering = np.einsum("ij,ij->i", d, n_out) < 0.0
    n_or = np.where(entering[:, None], n_out, -n_out)
    cos_i = np.clip(-np.einsum("ij,ij->i", d, n_or), 0.0, 1.0)
    eta = np.where(entering, 1.0 / ior, ior)
    f0 = ((ior - 1.0) / (ior + 1.0)) ** 2
    fres = f0 + (1.0 - f0) * (1.0 - cos_i) ** 5
    sin2_t = eta ** 2 * (1.0 - cos_i ** 2)
    tir = sin2_t >= 1.0
    cos_t = np.sqrt(np.clip(1.0 - sin2_t, 0.0, 1.0))
    tdir = eta[:, None] * d + (eta * cos_i - cos_t)[:, None] * n_or
    tdir /= np.maximum(np.linalg.norm(tdir, axis=1, keepdims=True), 1e-12)
    rdir = d - 2.0 * np.einsum("ij,ij->i", d, n_or)[:, None] * n_or
    rdir /= np.maximum(np.linalg.norm(rdir, axis=1, keepdims=True), 1e-12)
    return n_or, tir, fres, rdir, tdir


def trace(scene, ro, rd, depth=2):
    """Trace rays: opaque surfaces reflect (fresnel); glass refracts."""
    n = rd.shape[0]
    if ro.ndim == 1:
        ro = np.broadcast_to(ro, rd.shape)
    t, oid = intersect(scene, ro, rd)
    hit = oid >= 0
    out = np.empty((n, 3))
    if not hit.all():
        out[~hit] = scene.sky(rd[~hit])
    if not hit.any():
        return out

    idx = np.nonzero(hit)[0]
    P = ro[idx] + rd[idx] * t[idx, None]
    nr = normals(scene, oid[idx], P)
    V = -rd[idx]

    glass_ids = [i for i, s in enumerate(scene.spheres) if "ior" in s.mat]
    gmask = np.isin(oid[idx], glass_ids) if glass_ids else np.zeros(len(idx), bool)

    # shade every hit (for glass this yields only the specular glint)
    local, refl, tint = shade_local(scene, P, nr, V, oid[idx])

    # opaque surfaces: fresnel-weighted one-bounce reflection
    if depth > 1 and (~gmask).any():
        oi = np.nonzero(~gmask)[0]
        cos_i = np.clip(np.einsum("ij,ij->i", V[oi], nr[oi]), 0.0, 1.0)
        fres = np.clip(refl[oi] + (1.0 - refl[oi]) * (1.0 - cos_i) ** 5, 0.0, 1.0)
        m = fres > 1e-3
        if m.any():
            mi = oi[m]
            d = rd[idx][mi]
            nm = nr[mi]
            R = d - 2.0 * np.einsum("ij,ij->i", d, nm)[:, None] * nm
            rcol = trace(scene, P[mi] + nm * 1e-3, R, depth - 1)
            f = fres[m][:, None]
            local[mi] = local[mi] * (1.0 - f) + rcol * tint[mi] * f

    # glass: schlick fresnel + snell refraction (handles entering/exiting + TIR)
    if depth > 1 and gmask.any():
        gi = np.nonzero(gmask)[0]
        s_ior = np.array([scene.spheres[o].mat["ior"] for o in oid[idx][gi]])
        n_or, tir, fres, rdir, tdir = refract_glass(rd[idx][gi], nr[gi], s_ior)

        glint = local[gi].copy()
        gtint = tint[gi]
        rcol = trace(scene, P[gi] + n_or * 1e-3, rdir, depth - 1)
        tcol = trace(scene, P[gi] + tdir * 1e-3, tdir, depth - 1)
        fr = np.where(tir, 1.0, fres)[:, None]
        tr = np.where(tir, 0.0, 1.0 - fres)[:, None]
        local[gi] = glint + fr * rcol + tr * tcol * gtint

    out[idx] = local
    return out


# ---- camera + image ---------------------------------------------------
def tonemap(rgb, exposure=1.0):
    """Luminance-preserving Reinhard: compresses highlights without killing hue."""
    c = np.clip(rgb * exposure, 0.0, None)
    lum = 0.2126 * c[:, 0] + 0.7152 * c[:, 1] + 0.0722 * c[:, 2]
    lum_t = lum / (1.0 + lum)
    scale = lum_t / np.maximum(lum, 1e-9)
    c = np.clip(c * scale[:, None], 0.0, 1.0)
    return c ** (1.0 / 2.2)


def render(scene, width, height, ss=2, depth=2, exposure=1.0, chunk=60000,
           y0=0, y1=None):
    """Render rows [y0, y1) of the image (default: all); returns uint8 (h, w, 3)."""
    if y1 is None:
        y1 = height
    y0 = max(0, min(height, int(y0)))
    y1 = max(y0, min(height, int(y1)))
    iw, ih = width * ss, height * ss
    fwd = norm(scene.look_at - scene.cam)
    right = norm(np.cross(fwd, np.array([0.0, 1.0, 0.0])))
    up = np.cross(right, fwd)
    tan_f = math.tan(math.radians(scene.fov) * 0.5)
    aspect = iw / ih

    xs = ((np.arange(iw) + 0.5) / iw * 2.0 - 1.0) * aspect * tan_f
    ys = (1.0 - (np.arange(ih) + 0.5) / ih * 2.0) * tan_f
    out = np.empty((y1 - y0, width, 3))
    rows_out = max(1, chunk // (iw * ss))  # output rows per internal chunk
    aperture = float(getattr(scene, "aperture", 0.0) or 0.0)
    focus = getattr(scene, "focus_dist", None)
    if focus is None:
        focus = float(np.linalg.norm(scene.look_at - scene.cam))
    # per-subpixel lens coordinates: Vogel disk, deterministic, rotated per pixel
    sy_i, sx_i = np.meshgrid(np.arange(ss), np.arange(ss), indexing="ij")
    k_sub = (sy_i * ss + sx_i).ravel().astype(np.float64)
    rad = np.sqrt((k_sub + 0.5) / float(ss * ss))
    ang = k_sub * 2.399963229728653

    for oy0 in range(y0, y1, rows_out):
        oy1 = min(y1, oy0 + rows_out)
        iy0, iy1 = oy0 * ss, oy1 * ss
        X, Y = np.meshgrid(xs, ys[iy0:iy1])
        rd = fwd[None, :] + X.reshape(-1, 1) * right[None, :] + Y.reshape(-1, 1) * up[None, :]
        rd /= np.linalg.norm(rd, axis=1, keepdims=True)
        if aperture > 0.0:
            ix = np.tile(np.arange(iw), iy1 - iy0)
            iy = np.repeat(np.arange(iy0, iy1), iw)
            k = (iy % ss) * ss + (ix % ss)
            rot = ((ix // ss) * 0.7548776662 + (iy // ss) * 0.5698402910) * 6.283185307
            r = rad[k]
            a = ang[k] + rot
            lens_pt = (scene.cam[None, :]
                       + (r * np.cos(a) * aperture)[:, None] * right[None, :]
                       + (r * np.sin(a) * aperture)[:, None] * up[None, :])
            focus_pt = scene.cam[None, :] + rd * focus
            rd = focus_pt - lens_pt
            rd /= np.linalg.norm(rd, axis=1, keepdims=True)
            res = trace(scene, lens_pt, rd, depth=depth).reshape(oy1 - oy0, ss, width, ss, 3)
        else:
            res = trace(scene, scene.cam, rd, depth=depth).reshape(oy1 - oy0, ss, width, ss, 3)
        if ss > 1:
            res = res.mean(axis=(1, 3))
        else:
            res = res.reshape(oy1 - oy0, width, 3)
        out[oy0 - y0:oy1 - y0] = res

    flat = (tonemap(out.reshape(-1, 3), exposure=exposure) * 255.0 + 0.5).astype(np.uint8)
    return flat.reshape(y1 - y0, width, 3)


def ascii_preview(img, cols=100):
    h, w, _ = img.shape
    rows = max(1, int(cols * h / w / 2.2))
    ys = np.linspace(0, h - 1, rows).astype(int)
    xs = np.linspace(0, w - 1, cols).astype(int)
    lum = (img[ys][:, xs].astype(np.float64).mean(axis=2) / 255.0) ** 0.7
    ramp = " .:-=+*#%@"
    idx = np.clip((lum * (len(ramp) - 1) + 0.5).astype(int), 0, len(ramp) - 1)
    return "\n".join("".join(ramp[i] for i in row) for row in idx)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="800x600")
    ap.add_argument("--ss", type=int, default=2, help="supersampling factor per axis")
    ap.add_argument("--depth", type=int, default=2, help="1=local, 2=one bounce, 4+=glass in/out")
    ap.add_argument("--soft", type=int, default=1, help="sun samples: 1=hard shadows, >1=soft")
    ap.add_argument("--soft-angle", type=float, default=0.06,
                    help="sun angular radius in radians for soft shadows")
    ap.add_argument("--out", default=None)
    ap.add_argument("--aperture", type=float, default=0.0,
                    help="camera aperture radius (0 = pinhole, sharp)")
    ap.add_argument("--focus", type=float, default=None,
                    help="focus distance in world units (default: look_at)")
    ap.add_argument("--exposure", type=float, default=1.0, help="tone-map exposure")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()

    w, h = map(int, args.size.lower().split("x"))
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(__file__)), "lumen.png")
    scene = Scene()
    scene.sun_samples = max(1, args.soft)
    scene.sun_angle = args.soft_angle
    scene.aperture = args.aperture
    scene.focus_dist = args.focus
    t0 = time.time()
    img = render(scene, w, h, ss=args.ss, depth=args.depth, exposure=args.exposure)
    write_png(out, img)
    dt = time.time() - t0
    print(f"{out}: {w}x{h}, ss={args.ss}, depth={args.depth}, soft={scene.sun_samples}, "
          f"aperture={args.aperture}, exposure={args.exposure}, "
          f"{os.path.getsize(out) / 1024:.0f} KiB, {dt:.1f}s")
    if args.preview:
        print(ascii_preview(img, cols=min(110, w)))


if __name__ == "__main__":
    main()
