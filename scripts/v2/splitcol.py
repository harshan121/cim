"""Architectures I and G: split-wordline 6T column, deterministic (no Monte Carlo).

One column of N explicitly instantiated split-WL cells (spice/cells/sram_6t.spice
sram6t_split) on distributed RC bitlines, loaded by the full V2 column unit (precharge,
both SAs passive, write driver, latches) and, optionally, a readout inverter per bitline.
Each wordline (left or right of a row) has its own V2 dual-level driver and a distributed
load of `wl_cols` columns (one access gate per column per wordline).

Dual-operand access (I): left wordline of row a (BL reads q_a) + right wordline of row b
(BLB reads qb_b = not b). Each bitline is driven by exactly one cell. Same row (a == b):
both wordlines of the row - an ordinary differential read.
Precharged (I1) or non-precharged (G: bitlines start at their previous state prev_bl).

  python3 splitcol.py screen     I1 / same-row / positions at the screening PVT points
  python3 splitcol.py g          G: short bitlines, non-precharged, previous-state stress
  python3 splitcol.py rows       I: row scaling 16 ... 512 cells per bitline (3 PVT points)
Results: results/v2/premc/split_<what>.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, RESULTS, run_eval             # noqa: E402
import arraygen as G                                # noqa: E402

SEG = G.SEG
OUT = os.path.join(RESULTS, "premc")
LIBS = G.V2_LIBS + ["periphery/sense_amp_skew.spice"]
T_PRE, T_EN = 0.6e-9, 0.7e-9
SCREEN = [("tt", 1.2, 27), ("ss", 1.08, -40), ("ss", 1.08, 125), ("ff", 1.32, 125), ("ff", 1.32, -40),
          ("fs", 1.08, -40), ("sf", 1.08, -40), ("fs", 1.32, 125), ("sf", 1.32, 125)]


def pulse(v, t0, t1, e=20e-12):
    return S.pwl([(0, 0), (t0, 0), (t0 + e, v), (t1, v), (t1 + e, 0)])


def job(n, va, vb, ra, rb, o, t_wl=1.5e-9, pre=True, prev_bl=None, prev_blb=None, wl_cols=64, inv=True,
        tag="split"):
    vdd = o.vdd
    t_end = T_EN + t_wl + 1.0e-9
    pch = f"PWL(0 0 {T_PRE} 0 {T_PRE + 20e-12} {vdd})" if pre else f"{vdd}"
    L = [f"Vdd vdd 0 {vdd}", f"Vwl vwl 0 {o.vwl}", f"Vddwl vddwl 0 {vdd}", f"Vdds vdds 0 {vdd}",
         f"Vddp vddp 0 {vdd}", f"Vddw vddw 0 {vdd}", f"Vref vref 0 {o.vref}",
         f"Vpchb pchb 0 {pch}", "Vsae sae 0 0", "Vz z 0 0", f"Vone one 0 {vdd}"]
    # wordlines: (row, side) -> driven
    active = {(ra, "l"), (rb, "r")} if ra != rb else {(ra, "l"), (ra, "r")}
    for (r, side) in sorted(active):
        nm = f"{side}{r}"
        L.append(f"Vin{nm} in{nm} 0 {pulse(vdd, T_EN, T_EN + t_wl)}")
        L.append(f"XWL{nm} in{nm} z wld{nm} vddwl vwl 0 wldrv_dual wp={o.wl_wp}u wn={o.wl_wn}u")
        prev = f"wld{nm}"
        nv = wl_cols - 1
        for k in range(8):
            a = nv / 8
            L += [f"RWS{nm}_{k} {prev} wls{nm}_{k} {SEG['wl_r_ohm_per_col'] * a}",
                  f"CWS{nm}_{k} wls{nm}_{k} 0 {a * (SEG['wl_c_fF_per_col'] + SEG['wl_gate_c_fF_per_col'] / 2) * 1e-15}"]
            prev = f"wls{nm}_{k}"
        L.append(f"RWL{nm} {prev} wl{nm} {SEG['wl_r_ohm_per_col']}")
    for line in ("bl", "blb"):
        prev = line
        for r in range(n):
            L.append(f"R{line}{r} {prev} {line}_{r} {SEG['bl_r_ohm_per_row']}")
            L.append(f"C{line}{r} {line}_{r} 0 {SEG['bl_c_fF_per_row'] * 1e-15}")
            prev = f"{line}_{r}"
    cell = f"wpd={o.wpd} wpu={o.wpu} wax={o.wax} l={o.l}"
    ic = []
    for r in range(n):
        wll = f"wll{r}" if (r, "l") in active else "0"
        wlr = f"wlr{r}" if (r, "r") in active else "0"
        L.append(f"XC{r} bl_{r} blb_{r} {wll} {wlr} q{r} qb{r} vdd 0 sram6t_split {cell}")
        if r == ra:
            b = va
        elif r == rb:
            b = vb
        else:
            # worst-case background: unselected cells leak the expected-high line(s)
            # (BL high when a = 1 -> q = 0 leaks BL; BLB high when b = 0 -> q = 1 leaks BLB)
            b = {(1, 1): 0, (0, 0): 1}.get((va, vb), r % 2)
        ic += [f"v(q{r})={vdd * b}", f"v(qb{r})={vdd * (1 - b)}"]
    sel = " ".join(["z"] * 7)
    L.append(f"XU bl blb pchb sae vref {sel} z z one z z z z z z s_and s_nor f res car tag wen "
             f"vdd vdds vddp vddw 0 column_unit_v2 {' '.join(f'{k}={v}u' for k, v in o.sa.items())}")
    if inv:
        L += ["XIA bl inva vdd 0 inv", "XIB blb invb vdd 0 inv", "Cia inva 0 2f", "Cib invb 0 2f"]
    blv = vdd if pre or prev_bl is None else prev_bl
    blbv = vdd if pre or prev_blb is None else prev_blb
    ic += [f"v(bl)={blv}", f"v(blb)={blbv}", f"v(res)={vdd}", f"v(car)={vdd}", f"v(tag)={vdd}"]
    ic += [f"v(bl_{r})={blv}" for r in range(n)] + [f"v(blb_{r})={blbv}" for r in range(n)]
    L.append(".ic " + " ".join(ic))
    L.append(".options interp")
    vec = ["v(bl)", "v(blb)", f"v(bl_{n - 1})", "i(Vdd)", "i(Vwl)", "i(Vddwl)", f"v(q{ra})", f"v(qb{ra})",
           f"v(q{rb})", f"v(qb{rb})"] + [f"v(wl{s}{r})" for (r, s) in sorted(active)]
    if inv:
        vec += ["v(inva)", "v(invb)"]
    return (dict(body="\n".join(L), analysis=f"tran 5p {t_end}", vectors=vec, tag=tag, corner=o.corner,
                 temp=o.temp, libs=LIBS),
            {"n": n, "va": va, "vb": vb, "ra": ra, "rb": rb, "o": o, "pre": pre, "prev_bl": prev_bl,
             "prev_blb": prev_blb, "t_wl": t_wl, "inv": inv})


def reduce(w, info):
    o, ra, rb = info["o"], info["ra"], info["rb"]
    t = w["time"]
    grid = np.arange(T_EN, T_EN + info["t_wl"], 10e-12)
    g = lambda k: np.interp(grid, t, w[k])
    bl, blb = g("v(bl)"), g("v(blb)")
    va, vb = info["va"], info["vb"]
    # expected: BL follows a (high if a = 1), BLB follows not b (high if b = 0)
    hi = [x for x, e in ((bl, va == 1), (blb, vb == 0)) if e]
    lo = [x for x, e in ((bl, va == 0), (blb, vb == 1)) if e]
    H = np.min(hi, axis=0) if hi else np.full_like(grid, np.nan)
    L = np.max(lo, axis=0) if lo else np.full_like(grid, np.nan)
    dist = np.zeros_like(grid)
    ups = 0
    cells = [(ra, va)] + ([(rb, vb)] if rb != ra else [])
    for r, val in cells:
        q, qb = g(f"v(q{r})"), g(f"v(qb{r})")
        low, high = (q, qb) if val == 0 else (qb, q)
        d = np.maximum(low, o.vdd - high)
        dist = np.maximum(dist, np.maximum.accumulate(d))
        ups += int((S.at(t, w[f"v(q{r})"], t[-1]) > o.vdd / 2) != bool(val))
    out = {"n": info["n"], "a": va, "b": vb, "ra": ra, "rb": rb, "pre": info["pre"], "prev_bl": info["prev_bl"],
           "prev_blb": info["prev_blb"], "corner": o.corner, "vdd": o.vdd, "temp": o.temp, "vwl": o.vwl,
           "t_ns": ((grid - T_EN) * 1e9).round(3).tolist(), "bl": bl.round(5).tolist(), "blb": blb.round(5).tolist(),
           "H": None if not hi else H.round(5).tolist(), "L": None if not lo else L.round(5).tolist(),
           "disturb": dist.round(5).tolist(), "upsets": ups,
           "bl_final_V": float(bl[-1]), "blb_final_V": float(blb[-1]),
           "wl_energy_fJ": (S.energy(t, w["i(Vwl)"], o.vwl, 0, t[-1]) + S.energy(t, w["i(Vddwl)"], o.vdd, 0, t[-1])) * 1e15,
           "cell_energy_fJ": S.energy(t, w["i(Vdd)"], o.vdd, T_EN, t[-1]) * 1e15}
    if info["inv"]:
        ia, ib = g("v(inva)"), g("v(invb)")
        # inverter output correct when inva = not a  and invb = b (BLB = not b, inverted)
        ok = ((ia > 0.8 * o.vdd) == (va == 0)) & ((ia < 0.2 * o.vdd) == (va == 1)) & \
             ((ib > 0.8 * o.vdd) == (vb == 1)) & ((ib < 0.2 * o.vdd) == (vb == 0))
        out["inv_correct_from_ns"] = float(out["t_ns"][int(np.nonzero(ok)[0][0])]) if ok.any() and ok[-1] else None
        out["inv_correct_at_end"] = bool(ok[-1])
    return out


def screen():
    pts = []
    for c, v, t in SCREEN:
        for ratio in (1.0, 0.9, 0.8):
            o = G.Opts(corner=c, vdd=v, temp=t, vwl=round(ratio * v, 4), vref=round(0.70 * v, 4))
            for va in (0, 1):
                for vb in (0, 1):
                    pts.append(job(16, va, vb, 0, 15, o))
                    pts.append(job(16, va, vb, 15, 0, o))           # swapped positions
            for va in (0, 1):
                pts.append(job(16, va, va, 7, 7, o))                 # same row
    res = run_eval([j for j, _ in pts], lambda i, w: reduce(w, pts[i][1]), chunk=8,
                   partial=os.path.join(OUT, "partial_split_screen.json"))
    with open(os.path.join(OUT, "split_screen.json"), "w") as f:
        json.dump(res, f)
    print(len(res))


def gshort():
    pts = []
    for c, v, t in [("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125), ("fs", 1.32, 125), ("sf", 1.08, -40)]:
        o = G.Opts(corner=c, vdd=v, temp=t, vwl=v, vref=round(0.70 * v, 4))
        for n in (4, 8, 16, 32, 64):
            for va in (0, 1):
                for vb in (0, 1):
                    # non-precharged, previous bitline states opposite to the value read (worst charge sharing)
                    pb = v if va == 0 else 0.0
                    pbb = v if vb == 1 else 0.0
                    pts.append(job(n, va, vb, 0, n - 1, o, pre=False, prev_bl=pb, prev_blb=pbb, t_wl=1.5e-9))
                    pts.append(job(n, va, vb, 0, n - 1, o, pre=True, t_wl=1.5e-9))
    res = run_eval([j for j, _ in pts], lambda i, w: reduce(w, pts[i][1]), chunk=8,
                   partial=os.path.join(OUT, "partial_split_g.json"))
    with open(os.path.join(OUT, "split_g.json"), "w") as f:
        json.dump(res, f)
    print(len(res))


def rows():
    """Architecture I row scaling: precharged split-WL access, WL = VDD, Vref = 0.70 VDD, operand
    rows at the far end / near end, N = 16 ... 512 cells per bitline (deterministic)."""
    pts = []
    for c, v, t in [("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125)]:
        o = G.Opts(corner=c, vdd=v, temp=t, vwl=v, vref=round(0.70 * v, 4))
        for n in (16, 32, 64, 128, 256, 512):
            for va in (0, 1):
                for vb in (0, 1):
                    pts.append(job(n, va, vb, n - 1, 0, o, t_wl=3.0e-9, inv=False))     # a far, b near
                    pts.append(job(n, va, vb, 0, n - 1, o, t_wl=3.0e-9, inv=False))     # a near, b far
    res = run_eval([j for j, _ in pts], lambda i, w: reduce(w, pts[i][1]), chunk=12,
                   partial=os.path.join(OUT, "partial_split_rows.json"))
    with open(os.path.join(OUT, "split_rows.json"), "w") as f:
        json.dump(res, f)
    print(len(res))


if __name__ == "__main__":
    {"screen": screen, "g": gshort, "rows": rows}[sys.argv[1]]()
