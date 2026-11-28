"""V2 electrical characterization of the representative 16 x 4 macro (make spice-characterize).

Every point is the three-level chain: a V2 program runs through the RTL controller and
its control trace drives the generated SG13G2 macro (macro_tb.py). Operands are
written with real write cycles into a defined power-up pattern; the two-row
computation is followed by single-row reads that must return the stored values.

Stages (CIM_LEVEL quick | standard | extended):
  A  operating-region screen: VWL x development time            (tt, 27 C)
  B  decision window: Vref swept at the selected point          (tt, 27 C)
  C  PVT: 5 corners x {-40, 27, 125} C at 1.2 V, VDD {1.08, 1.32} x temps at tt,
     plus targeted worst cases
  D  row position, unselected-row data pattern, bitline loading (virtual rows)
  E  Monte Carlo (combined mismatch of every device) at the selected point
Failure categories are kept separate: sensing (a resolved wrong or unresolved SA
decision), destructive (any stored bit changes when it should not), write (a
written bit does not take the value), latch (RES/CAR/TAG mismatch).
"""
import os
import sys
from dataclasses import replace

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, LEVEL, run_eval, save, load      # noqa: E402
import arraygen as G                                    # noqa: E402
import macro_tb as M                                    # noqa: E402
from cim.v2 import isa as I                             # noqa: E402

ROWS, COLS = 16, 4
COMBOS = [(0, 0), (0, 1), (1, 0), (1, 1)]


def pattern_ic(rows, cols, pattern, ra, rb):
    """Power-up content: operand rows start at the complement of what will be written."""
    ic = {}
    for c in range(cols):
        for r in range(rows):
            if pattern == "q0":
                b = 0                     # unselected cells leak BL (q side) low
            elif pattern == "q1":
                b = 1                     # unselected cells leak BLB low
            else:
                b = (r * 7 + c * 3 + r * c) % 2
            ic[(r, c)] = b
        ic[(ra, c)] = 1 - COMBOS[c % 4][0]
        ic[(rb, c)] = 1 - COMBOS[c % 4][1]
    return ic


RC = 8      # destination of the tag-masked writeback (columns 0, 1 half-selected)


def program(ra, rb):
    """Real writes, two-row AND/NOR, re-reads, then a tag-masked writeback whose destination
    wordline (write level) half-selects the masked-off columns, and a read of that row."""
    a = [COMBOS[c % 4][0] for c in range(COLS)]
    b = [COMBOS[c % 4][1] for c in range(COLS)]
    return [I.WRITE(ra, a), I.WRITE(rb, b), I.LOGIC("AND", ra, rb), I.READ(ra), I.READ(rb),
            I.TAG_SET("COPY", ra), I.LOGIC("NOT", rb), I.WRITEBACK(RC, "TAG"), I.READ(RC)]


def point_job(o, ra=0, rb=15, pattern="q0", rows=ROWS, cols=COLS, tag="ch"):
    prog = program(ra, rb)
    ic = pattern_ic(rows, cols, pattern, ra, rb)
    j, info = M.job(prog, rows, cols, o, ic, tag=tag)
    return j, info


def classify(ev, info):
    """Separate failure categories from the decoded states and metrics."""
    st, mism = ev["states"], ev["mismatches"]
    prog = info["program"]
    gold = M.golden(info)
    cat = {"sensing": 0, "destructive": 0, "write": 0, "latch": 0}
    for m in mism:
        i, f = m.get("i"), m.get("field")
        if f == "mem":
            op = prog[i].op
            # bits that differ: in the written row (write failure) or elsewhere (destructive)
            for r, (sr, gr) in enumerate(zip(m["spice"], m["python"])):
                if sr != gr:
                    if op in ("WRITE", "WRITEBACK", "BROADCAST", "MOVE") and r == prog[i].d:
                        cat["write"] += 1
                    else:
                        cat["destructive"] += 1
        elif f == "res" and prog[i].op in ("LOGIC", "READ", "ADD_BIT"):
            cat["sensing"] += 1
        elif f in ("res", "car", "tag"):
            cat["latch"] += 1
    return cat


def summarize(ev, info):
    mt = ev["metrics"]
    comp = mt[2]
    reads = mt[3:5]
    fails = classify(ev, info)
    unres = sum(x.get("sa_unresolved", 0) for x in mt)
    fails["sensing_unresolved"] = unres
    half = [x["half_select_disturb_V"] for x in mt if x.get("masked_off_columns")]
    return {
        "functional": not ev["mismatches"] and unres == 0, "failures": fails,
        "half_select_disturb_V": max(half) if half else None,
        "guard_high_mV": comp.get("guard_high_mV"), "guard_low_mV": comp.get("guard_low_mV"),
        "guard_high_eval_min_mV": comp.get("guard_high_min_during_eval_mV"),
        "read_guard_high_mV": min(r["guard_high_mV"] for r in reads),
        "read_guard_low_mV": min(r["guard_low_mV"] for r in reads),
        "disturb_2row_V": comp["disturb_max_V"], "disturb_read_V": max(r["disturb_max_V"] for r in reads),
        "v_bl": comp["v_bl"], "v_blb": comp["v_blb"], "v_ref_local": comp["v_ref_local"],
        "t_wl_to_sae_ps": comp.get("t_wl_to_sae_ps"), "sa_delay_ps": comp.get("sa_delay_max_ps"),
        "write_flip_ps": max(x["write_flip_ps_max"] or 0 for x in mt[:2]),
        "energy_2row_fJ": comp["energy_fJ"], "min_cell_split_V": ev["min_cell_split_V"],
    }


def run_points(opts_list, **kw):
    jobs = [point_job(o, **{**kw, **extra}) for o, extra in opts_list]
    return run_eval([j for j, _ in jobs], lambda i, w: summarize(M.evaluate(w, jobs[i][1]), jobs[i][1]))


def robust(s, guard):
    return (s["functional"] and s["guard_low_mV"] is not None and s["guard_high_mV"] is not None
            and min(s["guard_low_mV"], s["guard_high_mV"]) >= guard)


D_LIM = 0.30        # storage-node disturbance budget (V): half of the cell inverter trip (~0.62 V)


def separation(s):
    hi = [v for v, e in zip(s["v_bl"], (0, 0, 0, 1)) if e] + [v for v, e in zip(s["v_blb"], (1, 0, 0, 0)) if e]
    lo = [v for v, e in zip(s["v_bl"], (0, 0, 0, 1)) if not e] + [v for v, e in zip(s["v_blb"], (1, 0, 0, 0)) if not e]
    return min(hi) - max(lo), min(hi), max(lo)


def score(s, guard):
    sep, _, _ = separation(s)
    return min(sep / 2 - guard / 1e3, D_LIM - s["disturb_2row_V"]) if s["functional"] else -9


def stage_a(base, guard):
    vwls = [0.9, 0.95, 1.0, 1.05, 1.1, 1.2] if LEVEL != "quick" else [0.95, 1.0]
    devs = [10, 12, 14, 16] if LEVEL != "quick" else [14]
    pts = [(replace(base, vwl=v, t_dev=d), {}) for v in vwls for d in devs]
    res = run_points(pts)
    out = []
    for (o, _), s in zip(pts, res):
        sep, hi, lo = separation(s)
        out.append({"vwl": o.vwl, "t_dev": o.t_dev, **s, "separation_V": sep, "lowest_high_V": hi,
                    "highest_low_V": lo, "score_V": score(s, guard)})
    return out


def pvt_points(o, full=False):
    """Representative, non-exhaustive PVT set (Vref scaled with VDD)."""
    pts = []
    if full:
        pts += [(c, 1.2, t) for c in ("tt", "ss", "ff", "sf", "fs") for t in (-40, 27, 125)]
        pts += [("tt", v, t) for v in (1.08, 1.32) for t in (-40, 27, 125)]
    pts += [("ss", 1.08, -40), ("ss", 1.08, 125), ("ff", 1.32, -40), ("ff", 1.32, 125),
            ("fs", 1.32, -40), ("sf", 1.08, -40), ("fs", 1.08, 125), ("sf", 1.32, 125)]
    seen, out = set(), []
    for c, v, t in pts:
        if (c, v, t) in seen:
            continue
        seen.add((c, v, t))
        out.append((replace(o, corner=c, vdd=v, temp=t, vwl=o.vwl * v / 1.2, vref=o.vref * v / 1.2),
                    {"corner": c, "vdd": v, "temp": t}))
    return out


def stage_pvt(o, guard, full):
    pts = pvt_points(o, full)
    res = run_points([(p, {}) for p, _ in pts])
    return [{**lab, **s, "robust": robust(s, guard)} for (p, lab), s in zip(pts, res)]


def stage_window(o):
    step = 0.025 if LEVEL != "quick" else 0.1
    vrefs = [round(x, 3) for x in np.arange(0.40, 1.275 + 1e-9, step)]
    res = run_points([(replace(o, vref=v), {}) for v in vrefs])
    ok = [s["functional"] for s in res]
    good = [v for v, k in zip(vrefs, ok) if k]
    lo, hi = (min(good), max(good)) if good else (None, None)
    contiguous = bool(good) and all(k for v, k in zip(vrefs, ok) if lo <= v <= hi)
    return {"vref_V": vrefs, "functional": ok, "window_lo_V": lo, "window_hi_V": hi,
            "contiguous": contiguous, "points": [{k: s[k] for k in ("failures", "guard_low_mV", "guard_high_mV")}
                                                 for s in res]}


def stage_d(o, guard):
    pts, labels = [], []
    for ra, rb in ((0, 1), (0, 15), (14, 15)):
        pts.append((o, {"ra": ra, "rb": rb}))
        labels.append({"kind": "row_position", "rows": [ra, rb]})
    for pat in ("q0", "q1", "mixed"):
        pts.append((o, {"pattern": pat}))
        labels.append({"kind": "data_pattern", "pattern": pat})
    for vr in (16, 48, 112, 240):
        pts.append((replace(o, virtual_rows=vr), {}))
        labels.append({"kind": "bitline_rows", "rows": 16 + vr, "virtual_rows": vr})
    for d in (o.t_dev + 4, o.t_dev + 8):
        for vr in (48, 112):
            pts.append((replace(o, virtual_rows=vr, t_dev=d), {}))
            labels.append({"kind": "bitline_rows_longer_dev", "rows": 16 + vr, "virtual_rows": vr, "t_dev": d})
    res = []
    jobs = [point_job(p, **kw) for p, kw in pts]
    sums = run_eval([j for j, _ in jobs], lambda i, w: summarize(M.evaluate(w, jobs[i][1]), jobs[i][1]))
    for s, lab in zip(sums, labels):
        sep, _, _ = separation(s)
        res.append({**lab, **s, "separation_V": sep, "robust": robust(s, guard)})
    return res


def stage_mc(o, n, guard):
    pts = [(replace(o, mismatch=True, seed=1000 + k), {}) for k in range(n)]
    res = run_points(pts)
    cat = {"sensing": 0, "sensing_unresolved": 0, "destructive": 0, "write": 0, "latch": 0}
    samples_failed = 0
    for s in res:
        for k in cat:
            cat[k] += s["failures"].get(k, 0)
        samples_failed += not s["functional"]
    g = [min(s["guard_low_mV"], s["guard_high_mV"]) for s in res if s["guard_low_mV"] is not None]
    return {"samples": n, "column_instances": n * COLS, "samples_failed": samples_failed,
            "failures_by_category": cat,
            "guard_min_mV": float(min(g)) if g else None, "guard_mean_mV": float(np.mean(g)) if g else None,
            "disturb_2row_max_V": float(max(s["disturb_2row_V"] for s in res)),
            "disturb_read_max_V": float(max(s["disturb_read_V"] for s in res)),
            "half_select_max_V": float(max(s["half_select_disturb_V"] or 0 for s in res)),
            "min_cell_split_V": float(min(s["min_cell_split_V"] for s in res)),
            "per_sample": [{k: s[k] for k in ("functional", "failures", "guard_low_mV", "guard_high_mV",
                                              "disturb_2row_V", "half_select_disturb_V")} for s in res],
            "statistics_note": f"0 failures in {n} samples bounds the per-sample failure probability below "
                               f"~{300 / n:.1f} % (95 % confidence); no yield claim"}


def main():
    sa = load("sa_selection.json")
    guard = sa["guard_band_mV"]
    base = G.Opts(sa=sa["selected_params"], dvref=0.30)
    out = {"level": LEVEL, "sa_selected": sa["selected"], "guard_mV": guard, "D_lim_V": D_LIM,
           "tools": S.tool_versions(), "base": {k: v for k, v in vars(base).items()}}
    out["A"] = stage_a(base, guard)
    save("char_v2.json", out)
    ranked = sorted([p for p in out["A"] if p["score_V"] > 0], key=lambda p: -p["score_V"])
    if not ranked:
        raise SystemExit("no functional candidate with positive score in stage A")
    # PVT screen of the best candidates (worst-case subset), first robust one wins
    chosen = None
    out["candidates"] = []
    for p in ranked[:3]:
        o = replace(base, vwl=p["vwl"], t_dev=p["t_dev"])
        # Vref at the middle of the bitline separation (refined by the decision window below)
        o = replace(o, vref=round((p["lowest_high_V"] + p["highest_low_V"]) / 2 / 0.025) * 0.025)
        scr = stage_pvt(o, guard, full=False)
        rob = all(x["robust"] for x in scr)
        out["candidates"].append({"vwl": o.vwl, "t_dev": o.t_dev, "vref": o.vref, "score_V": p["score_V"],
                                  "pvt_screen_robust": rob, "pvt_screen": scr})
        save("char_v2.json", out)
        print("candidate", o.vwl, o.t_dev, o.vref, "robust" if rob else "not robust")
        if rob:
            chosen = o
            break
    if chosen is None:
        raise SystemExit("no candidate robust over the PVT screen")
    win = stage_window(chosen)
    out["B_window"] = win
    if win["window_lo_V"] is None:
        raise SystemExit("empty decision window")
    vref = round((win["window_lo_V"] + win["window_hi_V"]) / 2 / 0.025) * 0.025
    chosen = replace(chosen, vref=vref)
    out["B_window"]["vref_selected"] = vref
    out["B_window"]["margin_lo_mV"] = (vref - win["window_lo_V"]) * 1e3
    out["B_window"]["margin_hi_mV"] = (win["window_hi_V"] - vref) * 1e3
    save("char_v2.json", out)
    out["C_pvt"] = stage_pvt(chosen, guard, full=True)
    save("char_v2.json", out)
    out["D_position_pattern_scaling"] = stage_d(chosen, guard)
    save("char_v2.json", out)
    n = {"quick": 8, "standard": 200, "extended": 500}[LEVEL]
    out["E_mc"] = stage_mc(chosen, n, guard)
    op = {k: v for k, v in vars(chosen).items() if k in (
        "vdd", "vwl", "vref", "sa", "t_pre", "t_dev", "t_sa", "t_wr", "t_gap", "tick", "virtual_cols", "virtual_rows")}
    save("operating_point_v2.json", {"opts": op, "selected_from": "results/v2/char_v2.json",
                                     "rule": "stage A score = min(separation/2 - guard, D_lim - disturbance); "
                                             "first of the top-3 robust on the PVT screen; Vref = decision-window centre"})
    out["selected"] = op
    out["pass"] = (all(x["robust"] for x in out["C_pvt"]) and out["E_mc"]["samples_failed"] == 0
                   and win["contiguous"])
    save("char_v2.json", out)
    print("selected", op, "PVT robust", all(x["robust"] for x in out["C_pvt"]), "MC", out["E_mc"]["samples_failed"])


if __name__ == "__main__":
    main()
