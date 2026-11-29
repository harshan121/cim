"""Split-wordline row-width loading study for architecture I (transistor-level measured,
deterministic, no Monte Carlo).

One selected-design wordline driver (wldrv_dual, wp 3.0 / wn 1.5 um, compute level vwl = VDD)
drives the LEFT wordline of C = 4 ... 256 explicit split-WL cells (sram6t_split) on a
distributed RC line (parasitics.json per-column R / C, the same estimate as the macro). The
right wordline of every cell is held low; the bitlines of every column are separate precharged
lines (C = 0.18 fF/row x 16 rows lumped, held by the cell only - not ideal sources), so the
access devices see the real bitline-to-cell charge sharing and the cells' storage disturbance
is measured at the near and the far end. Cells alternate 0 / 1.

Measured: near / far 50 % delay, 10-90 % rise at the far end, settled level, fall delay,
driver peak current, wordline switching energy, far-end and near-end storage disturbance.

  python3 splitwl_scale.py -> results/v2/audit/splitwl_scale.json
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from common import S, RESULTS, run_eval           # noqa: E402
import arraygen as G                               # noqa: E402

SEG = G.SEG
OUT = os.path.join(RESULTS, "audit")
T_ON, T_OFF = 0.2e-9, 1.7e-9
CBL = 16 * SEG["bl_c_fF_per_row"] * 1e-15


def job(cols, o):
    vdd = o.vdd
    L = [f"Vdd vdd 0 {vdd}", f"Vwl vwl 0 {o.vwl}", f"Vddwl vddwl 0 {vdd}",
         f"Vin in 0 {S.pwl([(0, 0), (T_ON, 0), (T_ON + 20e-12, vdd), (T_OFF, vdd), (T_OFF + 20e-12, 0)])}",
         "Vz z 0 0", f"XWL in z wl vddwl vwl 0 wldrv_dual wp={o.wl_wp}u wn={o.wl_wn}u"]
    prev = "wl"
    cell = f"wpd={o.wpd} wpu={o.wpu} wax={o.wax} l={o.l}"
    ic = []
    for c in range(cols):
        L += [f"RW{c} {prev} wl_{c} {SEG['wl_r_ohm_per_col']}", f"CW{c} wl_{c} 0 {SEG['wl_c_fF_per_col'] * 1e-15}",
              f"XC{c} bl{c} blb{c} wl_{c} z q{c} qb{c} vdd 0 sram6t_split {cell}",
              f"CB{c} bl{c} 0 {CBL}", f"CBB{c} blb{c} 0 {CBL}"]
        ic += [f"v(q{c})={vdd * (c % 2)}", f"v(qb{c})={vdd * (1 - c % 2)}", f"v(bl{c})={vdd}", f"v(blb{c})={vdd}"]
        prev = f"wl_{c}"
    L.append(".ic " + " ".join(ic))
    probe = sorted({0, 1, cols - 2, cols - 1})
    vec = ["v(wl)", f"v(wl_{cols - 1})", "i(Vwl)", "i(Vddwl)", "i(Vdd)"] + \
        [f"v({n}{c})" for c in probe for n in ("q", "qb", "bl")]
    return dict(body="\n".join(L), analysis="tran 2p 2.4n", vectors=vec, tag="swls", corner=o.corner, temp=o.temp,
                libs=G.V2_LIBS), {"cols": cols, "o": o, "probe": probe}


def reduce(w, info):
    o, cols = info["o"], info["cols"]
    t = w["time"]
    far, near = w[f"v(wl_{cols - 1})"], w["v(wl)"]
    win = (t > 1.4e-9) & (t < T_OFF)
    vf = float(far[win].mean())
    c50 = lambda x, rising, after: S.cross(t, x, o.vwl / 2, rising, after=after)
    t50n, t50f = c50(near, True, T_ON), c50(far, True, T_ON)
    t10 = S.cross(t, far, 0.1 * vf, True, after=T_ON)
    t90 = S.cross(t, far, 0.9 * vf, True, after=T_ON)
    tf = c50(far, False, T_OFF)
    e = (S.energy(t, w["i(Vwl)"], o.vwl, 0, t[-1]) + S.energy(t, w["i(Vddwl)"], o.vdd, 0, t[-1])) * 1e15
    dist = {}
    for c in info["probe"]:
        v = c % 2                                   # stored value; the accessed node is q (left device)
        q, qb = w[f"v(q{c})"], w[f"v(qb{c})"]
        low, high = (q, qb) if v == 0 else (qb, q)
        dist[c] = float(np.max(np.maximum(low, o.vdd - high)))
    return {"cols": cols, "corner": o.corner, "vdd": o.vdd, "temp": o.temp, "vwl": o.vwl,
            "near_settled_V": float(near[win].mean()), "far_settled_V": vf,
            "t50_near_ps": (t50n - T_ON) * 1e12 if t50n else None, "t50_far_ps": (t50f - T_ON) * 1e12 if t50f else None,
            "rise_10_90_far_ps": (t90 - t10) * 1e12 if (t10 and t90) else None,
            "fall_t50_far_ps": (tf - T_OFF) * 1e12 if tf else None,
            "peak_driver_current_mA": float(max(abs(w["i(Vwl)"]).max(), abs(w["i(Vddwl)"]).max()) * 1e3),
            "wl_energy_fJ": e, "wl_energy_fJ_per_col": e / cols,
            "disturb_near_V": max(dist[c] for c in info["probe"][:2]),
            "disturb_far_V": max(dist[c] for c in info["probe"][-2:]),
            "bl_far_final_V": float(w[f"v(bl{cols - 1})"][-1])}


def main():
    pvt = [("tt", 1.2, 27), ("ss", 1.08, -40), ("ss", 1.08, 125), ("ff", 1.32, 125)]
    pts = [job(c, G.Opts(corner=k, vdd=v, temp=t, vwl=v)) for c in (4, 16, 32, 64, 128, 256) for k, v, t in pvt]
    res = run_eval([j for j, _ in pts], lambda i, w: reduce(w, pts[i][1]), chunk=8,
                   partial=os.path.join(OUT, "partial_splitwl_scale.json"))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "splitwl_scale.json"), "w") as f:
        json.dump(res, f, indent=1)
    for r in res:
        print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})


if __name__ == "__main__":
    main()
