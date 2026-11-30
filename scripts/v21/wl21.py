"""V2.1 wordline-driver comparison for the full-VDD split wordline (transistor level).

Drivers: wldrv_dual (15 T, validated; wmode = 1 full-VDD path) and wldrv2 (4 T two-stage) at three
sizings. Each drives the left wordline of C explicit sram6t_split cells on a distributed RC line
(parasitics.json), every cell with its own precharged 16-row bitline capacitance (as in
scripts/v2/audit/splitwl_scale.py). Ideal 30 ps input edge from a source whose charge gives the
driver INPUT load.

Measured: near / far 50 % rise and fall delay, far 10-90 % rise / fall, far settled level, driver
energy per pulse, input capacitance, far-end disturbance (cells 0 / 1 at near, C-2 / C-1 at far).

  python3 wl21.py -> results/v2.1/wl21.json
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import macro21 as M                               # noqa: E402
import simlib as S                                # noqa: E402

OUT = os.path.join(M.REPO, "results", "v2.1")
SEG = M.SEG
T_ON, T_OFF = 0.2e-9, 1.7e-9
DRIVERS = {"dual_3.0": ("dual", 3.0, 1.5, None, None), "inv2_3.0": ("inv2", 3.0, 1.5, 0.3, 0.6),
           "inv2_1.5": ("inv2", 1.5, 0.75, 0.3, 0.6), "inv2_4.5": ("inv2", 4.5, 2.25, 0.6, 1.2)}


def job(dname, cols, corner, vdd, temp):
    kind, wp, wn, w1n, w1p = DRIVERS[dname]
    L = [f"Vdd vdd 0 {vdd}", f"Vdrv vdrv 0 {vdd}", "Vz z 0 0", f"Vone one 0 {vdd}",
         f"Vin in 0 {S.pwl([(0, 0), (T_ON, 0), (T_ON + 30e-12, vdd), (T_OFF, vdd), (T_OFF + 30e-12, 0)])}"]
    if kind == "dual":
        L.append(f"XWL in one wl vdrv vdrv 0 wldrv_dual wp={wp}u wn={wn}u")
    else:
        L.append(f"XWL in wl vdrv 0 wldrv2 wp={wp}u wn={wn}u w1n={w1n}u w1p={w1p}u")
    prev = "wl"
    cbl = 16 * SEG["bl_c_fF_per_row"] * 1e-15
    ic = []
    for c in range(cols):
        L += [f"RW{c} {prev} wl_{c} {SEG['wl_r_ohm_per_col']}", f"CW{c} wl_{c} 0 {SEG['wl_c_fF_per_col'] * 1e-15}",
              f"XC{c} bl{c} blb{c} wl_{c} z q{c} qb{c} vdd 0 sram6t_split wpd=0.30e-6 wpu=0.15e-6 wax=0.15e-6 l=0.13e-6",
              f"CB{c} bl{c} 0 {cbl}", f"CBB{c} blb{c} 0 {cbl}"]
        ic += [f"v(q{c})={vdd * (c % 2)}", f"v(qb{c})={vdd * (1 - c % 2)}", f"v(bl{c})={vdd}", f"v(blb{c})={vdd}"]
        prev = f"wl_{c}"
    L.append(".ic " + " ".join(ic))
    probe = sorted({0, 1, cols - 2, cols - 1})
    vec = ["v(wl)", f"v(wl_{cols - 1})", "i(Vdrv)", "i(Vin)"] + [f"v({n}{c})" for c in probe for n in ("q", "qb")]
    return (dict(body="\n".join(L), analysis="tran 2p 2.4n", vectors=vec, tag="wl21", corner=corner, temp=temp,
                 libs=M.LIBS), {"driver": dname, "cols": cols, "corner": corner, "vdd": vdd, "temp": temp, "probe": probe})


def reduce(w, info):
    t, vdd = w["time"], info["vdd"]
    far, near = w[f"v(wl_{info['cols'] - 1})"], w["v(wl)"]
    win = (t > 1.4e-9) & (t < T_OFF)
    vf = float(far[win].mean())
    c = lambda x, lv, r, after: S.cross(t, x, lv, r, after=after)
    r = {k: v for k, v in info.items() if k != "probe"}
    r.update({"t50_near_rise_ps": (c(near, vdd / 2, True, T_ON) - T_ON) * 1e12,
              "t50_far_rise_ps": (c(far, vdd / 2, True, T_ON) - T_ON) * 1e12,
              "t50_far_fall_ps": (c(far, vdd / 2, False, T_OFF) - T_OFF) * 1e12,
              "far_rise_10_90_ps": (c(far, 0.9 * vf, True, T_ON) - c(far, 0.1 * vf, True, T_ON)) * 1e12,
              "far_fall_90_10_ps": (c(far, 0.1 * vf, False, T_OFF) - c(far, 0.9 * vf, False, T_OFF)) * 1e12,
              "far_settled_V": vf,
              "driver_energy_fJ": S.energy(t, w["i(Vdrv)"], vdd, 0, t[-1]) * 1e15,
              "input_C_fF": abs(S.energy(t, w["i(Vin)"], 1.0, T_ON - 0.05e-9, T_OFF - 0.05e-9)) / vdd * 1e15})
    dist = {}
    for cc in info["probe"]:
        v = cc % 2
        q, qb = w[f"v(q{cc})"], w[f"v(qb{cc})"]
        low, high = (q, qb) if v == 0 else (qb, q)
        dist[cc] = float(np.max(np.maximum(low, vdd - high)))
    r["disturb_near_V"] = max(dist[x] for x in info["probe"][:2])
    r["disturb_far_V"] = max(dist[x] for x in info["probe"][-2:])
    return r


def main():
    from common import run_eval
    # optional: python3 wl21.py <cols,cols> <corner:vdd:temp,...> <out.json>  (default: 16 / 64 x TT / SS / FF -> wl21.json)
    cols = [int(x) for x in sys.argv[1].split(",")] if len(sys.argv) > 1 else [16, 64]
    pvts = [(c, float(v), int(t)) for c, v, t in (x.split(":") for x in sys.argv[2].split(","))] if len(sys.argv) > 2 \
        else [("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125)]
    outn = sys.argv[3] if len(sys.argv) > 3 else "wl21.json"
    pts = [job(d, c, *pvt) for d in DRIVERS for c in cols for pvt in pvts]
    res = run_eval([j for j, _ in pts], lambda i, w: reduce(w, pts[i][1]), chunk=8)
    json.dump(res, open(os.path.join(OUT, outn), "w"), indent=1)
    for r in res:
        print(f"{r['driver']:9s} C={r['cols']:2d} {r['corner']} rise far {r['t50_far_rise_ps']:5.0f} fall {r['t50_far_fall_ps']:5.0f} "
              f"10-90 {r['far_rise_10_90_ps']:4.0f}/{r['far_fall_90_10_ps']:4.0f} V {r['far_settled_V']:.3f} E {r['driver_energy_fJ']:5.1f} "
              f"Cin {r['input_C_fF']:.2f} dist {r['disturb_far_V']:.3f}")


if __name__ == "__main__":
    main()
