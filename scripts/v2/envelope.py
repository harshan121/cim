"""Passive voltage-envelope characterization (pre-Monte-Carlo study, experiments E1/E2/E5).

The generated 16 x 4 SG13G2 macro (arraygen.build: real cells, distributed RC, row
decoders, finite wordline drivers, sense amplifiers present as input load) is driven
directly - precharge, then the two operand wordlines with a chosen schedule - and the
sense amplifiers are never enabled. Column c holds operand pair COMBOS[c] in rows
(ra, rb): 00, 01, 10, 11, so one run gives all four Boolean input combinations.

Observed (selected rows use the instrumented cell spice/cells/sram_6t_obs.spice):
  bitlines at the sense-amplifier input and at the far end, both wordlines at the
  driver and at the far column, all four storage nodes of every selected cell, access /
  pull-up / pull-down currents of the selected cells, rail currents (cells+precharge,
  wordline drivers, sense amplifiers, Vref pin).

Reduced on a 10 ps grid, time measured from the wordline-enable command (controller time):
  H(t)  lowest expected-high bitline   (BL of 11, BLB of 00)
  L(t)  highest expected-low bitline   (BL of 00/01/10, BLB of 01/10/11)
  D_xy(t) = V_BL - V_BLB per combination
  disturbance, cumulative from the first wordline rise:
    rise of an initially low storage node, droop of an initially high node,
    minimum complementary separation |q - qb|; final state after the wordlines are off
    (recovery, permanent upset)
Passive waveforms are a design-sensitivity tool, not a validation of a sensing instant:
regeneration, kickback and wordline-off timing are validated by full transient runs.
"""
import os
import sys
from dataclasses import replace

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, run_eval                      # noqa: E402
import arraygen as G                                # noqa: E402
import macro_tb as M                                # noqa: E402

ROWS, COLS = 16, 4
COMBOS = [(0, 0), (0, 1), (1, 0), (1, 1)]          # (row a, row b) value in column c
GRID = 10e-12


def ic(ra, rb, background="worst"):
    """Operands per COMBOS; unselected rows chosen to leak the expected-high line
    ('worst'), or all 0 / all 1."""
    m = {}
    for c, (va, vb) in enumerate(COMBOS):
        for r in range(ROWS):
            if r == ra:
                m[(r, c)] = va
            elif r == rb:
                m[(r, c)] = vb
            elif background == "worst":
                # 11: BL is expected high -> unselected q = 0 leaks BL; 00: BLB high -> q = 1
                m[(r, c)] = {(1, 1): 0, (0, 0): 1}.get((va, vb), r % 2)
            else:
                m[(r, c)] = int(background)
    return m


def events(ra, rb, sched, t_pre=12, t0=14, tail=24):
    """Controller pin events (tick, pins) for one passive evaluation.

    sched: dict(kind=SIM|STAG|SEQ, w=ticks of A, wb=ticks of B, delay=ticks B after A
           start (STAG/SEQ), order='ab'|'ba')
    """
    base = dict(pre_en=0, sae=0, car_clr=1, we=0, wsrc=0, msrc=0, wl_wmode=0, wl_a_en=0, wl_b_en=0,
                fsel=0, wl_a_addr=ra, wl_b_addr=rb, wdata=0, wmask=0, ck_res=0, ck_car=0, ck_tag=0)
    w, wb = sched["w"], sched.get("wb", sched["w"])
    k = sched["kind"]
    d = 0 if k in ("SIM", "ONE") else sched["delay"]
    if k == "ONE":                                   # single-row conventional read (E7 baseline)
        wb = 0
    first, second = ("wl_a_en", "wl_b_en") if sched.get("order", "ab") == "ab" else ("wl_b_en", "wl_a_en")
    n = t0 + max(w, d + wb) + tail
    ev = []
    for t in range(n):
        p = dict(base, pre_en=int(t < t_pre))
        p[first] = int(t0 <= t < t0 + w)
        p[second] = int(t0 + d <= t < t0 + d + wb)
        ev.append((t, p))
    out, last = [], None
    for t, p in ev:
        if p != last:
            out.append((t, p))
            last = p
    return out, n, t0


def job(o, ra=0, rb=15, sched=None, background="worst", tag="env"):
    sched = sched or dict(kind="SIM", w=60)
    ev, n, t0 = events(ra, rb, sched)
    o = replace(o, obs_rows=(ra, rb))
    stim = M.stimulus(ev, ROWS, COLS, o)
    body = G.build(ROWS, COLS, o, stim, ic(ra, rb, background)) + "\n.options interp"
    v = ["v(pchb)", f"v(wl{ra})", f"v(wl{rb})", f"v(wl{ra}_{COLS - 1})", f"v(wl{rb}_{COLS - 1})"]
    v += [f"i({r})" for r in ("Vdd", "Vwl", "Vddwl", "Vdds", "Vref")]
    for c in range(COLS):
        v += [f"v(bl{c})", f"v(blb{c})", f"v(bl{c}_{ROWS - 1})", f"v(blb{c}_{ROWS - 1})", f"v(vref{c})"]
        for r in (ra, rb):
            v += [f"v(q{r}_{c})", f"v(qb{r}_{c})"]
            v += [f"i(v.xc{r}_{c}.{d})" for d in ("vax1", "vax2", "vpd1", "vpd2", "vpu1", "vpu2")]
    j = dict(body=body, analysis=f"tran 5p {n * o.tick}", vectors=v, tag=tag, corner=o.corner, temp=o.temp,
             libs=G.V2_LIBS)
    return j, {"o": o, "ra": ra, "rb": rb, "sched": sched, "t_en": t0 * o.tick, "t_end": n * o.tick,
               "background": background}


def reduce(w, info):
    o, ra, rb = info["o"], info["ra"], info["rb"]
    t = w["time"]
    t_en = info["t_en"]
    sched = info["sched"]
    wa, wb = f"v(wl{ra})", f"v(wl{rb})"
    t_on = [S.cross(t, w[x], o.vwl / 2, True, after=t_en - 50e-12) for x in (wa, wb)]
    t_off = [S.cross(t, w[x], o.vwl / 2, False, after=(tt or t_en)) if tt else None for x, tt in zip((wa, wb), t_on)]
    t_first = min(x for x in t_on if x is not None)
    t_last_off = max(x for x in t_off if x is not None)
    grid = np.arange(t_en, t_last_off + 0.2e-9, GRID)
    g = lambda name: np.interp(grid, t, w[name])
    bl = np.array([g(f"v(bl{c})") for c in range(COLS)])
    blb = np.array([g(f"v(blb{c})") for c in range(COLS)])
    if sched["kind"] == "ONE":                       # read of row a: BL high iff a = 1
        exp_and = [va for va, vb in COMBOS]
        exp_nor = [1 - va for va, vb in COMBOS]
    else:
        exp_and = [int(va and vb) for va, vb in COMBOS]
        exp_nor = [int(not (va or vb)) for va, vb in COMBOS]
    hi = [bl[c] for c in range(COLS) if exp_and[c]] + [blb[c] for c in range(COLS) if exp_nor[c]]
    lo = [bl[c] for c in range(COLS) if not exp_and[c]] + [blb[c] for c in range(COLS) if not exp_nor[c]]
    H, L = np.min(hi, axis=0), np.max(lo, axis=0)
    D = {f"{va}{vb}": (bl[c] - blb[c]) for c, (va, vb) in enumerate(COMBOS)}
    # storage-node disturbance (cumulative from the first wordline rise)
    on = grid >= t_first
    rise, droop, sep = np.zeros_like(grid), np.zeros_like(grid), np.full_like(grid, o.vdd)
    per_cell = {}
    for c, (va, vb) in enumerate(COMBOS):
        for r, val in ((ra, va), (rb, vb)):
            if sched["kind"] == "ONE" and r == rb:
                continue
            q, qb = g(f"v(q{r}_{c})"), g(f"v(qb{r}_{c})")
            low, high = (q, qb) if val == 0 else (qb, q)
            lr = np.where(on, low, 0.0)
            hd = np.where(on, o.vdd - high, 0.0)
            sp = np.where(on, high - low, o.vdd)
            rise = np.maximum(rise, np.maximum.accumulate(lr))
            droop = np.maximum(droop, np.maximum.accumulate(hd))
            sep = np.minimum(sep, np.minimum.accumulate(sp))
            tf = t[-1]
            per_cell[f"r{r}c{c}"] = {
                "stored": val, "combo": f"{va}{vb}",
                "low_rise_max_V": float(lr.max()), "high_droop_max_V": float(hd.max()),
                "min_separation_V": float(sp.min()),
                "final_q_V": float(S.at(t, w[f"v(q{r}_{c})"], tf)), "final_qb_V": float(S.at(t, w[f"v(qb{r}_{c})"], tf)),
                "upset": int((S.at(t, w[f"v(q{r}_{c})"], tf) > o.vdd / 2) != bool(val)),
                "access_peak_uA": float(max(abs(w[f"i(v.xc{r}_{c}.vax1)"]).max(), abs(w[f"i(v.xc{r}_{c}.vax2)"]).max()) * 1e6),
                "pulldown_peak_uA": float(max(w[f"i(v.xc{r}_{c}.vpd1)"].max(), w[f"i(v.xc{r}_{c}.vpd2)"].max()) * 1e6),
            }
    disturb = np.maximum(rise, droop)
    ewin = lambda r_, a_, b_: S.energy(t, w[f"i({r_})"], {"Vwl": o.vwl}.get(r_, o.vdd), a_, b_) * 1e15
    t_pre_end = info["t_en"]
    energy = {"precharge_fJ": ewin("Vdd", 0, t_pre_end), "cells_during_eval_fJ": ewin("Vdd", t_pre_end, t[-1]),
              "wordline_fJ": ewin("Vwl", 0, t[-1]) + ewin("Vddwl", 0, t[-1]),
              "sa_static_fJ": ewin("Vdds", 0, t[-1]), "vref_pin_fC": float(np.trapezoid(w["i(Vref)"], t) * 1e15)}
    wl = {}
    for name, r in (("a", ra), ("b", rb)):
        near, far = w[f"v(wl{r})"], w[f"v(wl{r}_{COLS - 1})"]
        wl[name] = {"near_peak_V": float(near.max()), "far_peak_V": float(far.max()),
                    "t_on_ns": None if t_on[0 if name == 'a' else 1] is None else (t_on[0 if name == 'a' else 1] - t_en) * 1e9}
    return {
        "corner": o.corner, "vdd": o.vdd, "temp": o.temp, "vwl": o.vwl, "wl_ratio": round(o.vwl / o.vdd, 4),
        "ra": ra, "rb": rb, "sched": sched, "background": info["background"],
        "t_ns": ((grid - t_en) * 1e9).round(4).tolist(),
        "t_first_wl_ns": (t_first - t_en) * 1e9, "t_last_wl_off_ns": (t_last_off - t_en) * 1e9,
        "H": H.round(5).tolist(), "L": L.round(5).tolist(),
        "D": {k: v.round(5).tolist() for k, v in D.items()},
        "BL": bl.round(5).tolist(), "BLB": blb.round(5).tolist(),
        "rise": rise.round(5).tolist(), "droop": droop.round(5).tolist(), "sep": sep.round(5).tolist(),
        "disturb": disturb.round(5).tolist(), "cells": per_cell,
        "upsets": sum(x["upset"] for x in per_cell.values()),
        "energy": energy, "wl": wl,
        "vref_local_V": [float(S.at(t, w[f"v(vref{c})"], t_last_off)) for c in range(COLS)],
    }


def run(points, chunk=None, partial=None):
    """points: list of (Opts, kwargs for job). Returns reduced records."""
    jobs = [job(o, **kw) for o, kw in points]
    return run_eval([j for j, _ in jobs], lambda i, w: reduce(w, jobs[i][1]), chunk=chunk, partial=partial)


# ---- analysis helpers -------------------------------------------------------------
D_LIM = 0.30


def window(rec, G_mV):
    """Single-ended reference window vs evaluation time for guard G.

    Returns earliest feasible time, latest disturbance-safe time, best margin within the
    safe region, and the Vref interval at the best point (all on the record's grid)."""
    t = np.array(rec["t_ns"])
    H, L, dist = np.array(rec["H"]), np.array(rec["L"]), np.array(rec["disturb"])
    Gv = G_mV / 1e3
    feas = (H - L) >= 2 * Gv
    safe = dist <= D_LIM
    ok = feas & safe
    t_feas = float(t[feas][0]) if feas.any() else None
    t_safe = float(t[~safe][0]) if (~safe).any() else float(t[-1])
    half = np.where(safe, (H - L) / 2, -1)
    k = int(np.argmax(half))
    return {"G_mV": G_mV, "t_earliest_ns": t_feas, "t_latest_safe_ns": t_safe,
            "feasible": bool(ok.any()), "window_ns": float(ok.sum() * GRID * 1e9),
            "best_half_sep_mV": float(half[k] * 1e3), "t_best_ns": float(t[k]),
            "vref_lo_V": float(L[k] + Gv), "vref_hi_V": float(H[k] - Gv)}


def diff_window(rec, G_mV):
    """Asymmetric differential sensing feasibility: AND = D > TP, NOR = D < -TN."""
    t = np.array(rec["t_ns"])
    D = {k: np.array(v) for k, v in rec["D"].items()}
    dist = np.array(rec["disturb"])
    Gv = G_mV / 1e3
    and_gap = D["11"] - np.max([D["00"], D["01"], D["10"]], axis=0)          # >= 2G needed
    nor_gap = np.min([D["01"], D["10"], D["11"]], axis=0) - D["00"]          # >= 2G needed
    ok = (and_gap >= 2 * Gv) & (nor_gap >= 2 * Gv) & (dist <= D_LIM)
    k = int(np.argmax(np.where(dist <= D_LIM, np.minimum(and_gap, nor_gap), -9)))
    return {"G_mV": G_mV, "feasible": bool(ok.any()),
            "t_earliest_ns": float(t[ok][0]) if ok.any() else None,
            "window_ns": float(ok.sum() * GRID * 1e9),
            "best_min_gap_mV": float(min(and_gap[k], nor_gap[k]) * 1e3), "t_best_ns": float(t[k]),
            "TP_range_mV": [float((max(D["00"][k], D["01"][k], D["10"][k]) + Gv) * 1e3), float((D["11"][k] - Gv) * 1e3)],
            "TN_range_mV": [float((-min(D["01"][k], D["10"][k], D["11"][k]) + Gv) * 1e3), float((-D["00"][k] - Gv) * 1e3)],
            "mixed_D_mV_at_best": [float(D["01"][k] * 1e3), float(D["10"][k] * 1e3)]}
