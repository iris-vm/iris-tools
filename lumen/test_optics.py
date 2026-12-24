#!/usr/bin/env python3
"""Optics checks for the glass code in raytrace.py (no test framework needed).

    python3 test_optics.py

Checks:
  1. Snell's law at a single air->glass interface.
  2. Fresnel reflectance at normal incidence == ((n-1)/(n+1))^2.
  3. Total internal reflection for a ray inside glass hitting at 60 deg.
  4. A glass sphere is a ball lens: paraxial focus is at nR/(2(n-1)) from centre.
  5. The reflected direction is the mirror reflection of the incident ray.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from raytrace import refract_glass  # noqa: E402


def check(name, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        raise SystemExit(1)


print("test_optics: glass refraction / ball lens")

# 1) Snell: 45 deg incidence from air into glass n=1.5
n = 1.5
th_i = math.radians(45.0)
d = np.array([[math.sin(th_i), 0.0, -math.cos(th_i)]])   # travelling into the glass
n_out = np.array([[0.0, 0.0, 1.0]])                      # surface normal points to air
n_or, tir, fres, rdir, tdir = refract_glass(d, n_out, np.array([n]))
th_t = math.asin(math.sin(th_i) / n)
want = np.array([math.sin(th_t), 0.0, -math.cos(th_t)])  # refracted, still into glass
check("Snell n1 sin i = n2 sin t", np.allclose(tdir[0], want, atol=1e-12),
      f"(theta_t={math.degrees(math.atan2(tdir[0,0], -tdir[0,2])):.4f} deg, want {math.degrees(th_t):.4f})")
check("not TIR at 45 deg", not bool(tir[0]))
check("normal opposes the entering ray (no flip)", np.allclose(n_or[0], n_out[0]))

# 2) Fresnel at normal incidence
d0 = np.array([[0.0, 0.0, -1.0]])
_, _, f0, _, _ = refract_glass(d0, np.array([[0.0, 0.0, 1.0]]), np.array([n]))
want_f0 = ((n - 1) / (n + 1)) ** 2
check("Fresnel normal incidence", abs(f0[0] - want_f0) < 1e-12,
      f"(F={f0[0]:.5f}, want {want_f0:.5f})")

# 3) TIR inside glass, 60 deg from the normal
th = math.radians(60.0)
d_in = np.array([[math.sin(th), 0.0, math.cos(th)]])     # inside, heading out
_, tir, _, rdir_tir, _ = refract_glass(d_in, np.array([[0.0, 0.0, 1.0]]), np.array([n]))
check("TIR at 60 deg inside glass", bool(tir[0]))
check("TIR reflects (no transmitted energy)",
      np.allclose(rdir_tir[0], [math.sin(th), 0.0, -math.cos(th)], atol=1e-12))

# 4) Ball lens: paraxial parallel rays focus at nR/(2(n-1)) from the centre
R, ior = 0.38, 1.45
f_theory = ior * R / (2.0 * (ior - 1.0))
for h_rel, tol in [(1e-3, 1e-3), (1e-2, 1e-2), (0.5, 0.25)]:
    h = h_rel * R
    P1 = np.array([[h, 0.0, -math.sqrt(R * R - h * h)]])
    n1 = P1 / R
    tdir = refract_glass(np.array([[0.0, 0.0, 1.0]]), n1, np.array([ior]))[4]
    t_exit = -2.0 * float(P1[0] @ tdir[0])               # |P1 + t*t| = R
    P2 = P1 + t_exit * tdir
    n2 = P2 / R
    d2 = refract_glass(tdir, n2, np.array([ior]))[4]
    s = -P2[0, 0] / d2[0, 0]
    z_focus = P2[0, 2] + s * d2[0, 2]
    rel = abs(z_focus - f_theory) / f_theory
    check(f"ball lens focus (h={h_rel:g}R)", rel < tol,
          f"(z={z_focus:.4f}, theory {f_theory:.4f}, err {100*rel:.2f}%)")

# 5) Mirror reflection
d_m = np.array([[0.3, 0.4, -math.sqrt(1 - 0.25)]])
d_m /= np.linalg.norm(d_m)
n_m = np.array([[0.0, 0.0, 1.0]])
_, _, _, rdir_m, _ = refract_glass(d_m, n_m, np.array([ior]))
want_r = d_m - 2.0 * (d_m @ n_m.T) * n_m
check("mirror reflection direction", np.allclose(rdir_m, want_r, atol=1e-12))

print("all optics checks passed")
