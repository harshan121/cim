"""V2.2 root-cause analysis of the I+ sensing-margin and row-capacity disadvantage against B2.

  python3 scripts/v22/rootcause22.py      -> results/v2.2/rootcause22.json, docs/research/fig/v22_*.svg

NO new simulation. Every number is re-derived from stored, committed data:
  results/v2/premc/split_rows.json        V2 one-column row study, split-WL 6T, single-ended access, 16..512 rows,
                                          TT 1.2 V 27 C / SS 1.08 V -40 C / FF 1.32 V 125 C, worst-case background
                                          (unselected cells leak the expected-high line), WL = VDD, 3 ns WL window
  results/v2.1/ctrl/rows21.json           V2.1 same-row differential read of the same column (t149, disturbance)
  results/v2.1/evidence/scale_*_16x64_*   full 16 x 64 transistor-level arrays (I+ i21fb_rs, B2 conv21), SS and TT
  characterization/v21_primitive_costs_{ss,tt}64.csv, bench21 workloads (equal-capacity re-pricing)
  results/v2.1/ctrl/strategy21_64_{ss,tt}.json, results/v2.1/ctrl/contract_k.json, results/sense_amp.json (V1 SA MC)

Labels: [M] measured in a stored simulation, [A] analytical from measured data, [E] estimate with stated assumption,
[CF] counterfactual post-processing of measured waveforms (e.g. a different threshold applied to the SAME bitline
waveform; valid only because the bitline development before SAE does not depend on the DC value of Vref, which only
drives SA gates; the coupling of a different Vref at SAE is NOT captured).
"""
import csv
import json
import math
import os
import random
import statistics as st
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts", "v21", "ctrl"), REPO]
OUT = os.path.join(REPO, "results", "v2.2")
FIG = os.path.join(REPO, "docs", "research", "fig")
G = 0.149                                   # deterministic sensing guard (SA offset + Vref error stand-in), V2
WIN = {"ss": 1.10, "tt": 1.20}              # I+ development window from the WL-driver input (V2 scalability audit)
WIN_B2 = {"ss": 0.50, "tt": 0.60}           # B2: t_dev 14 instead of 26 ticks -> window 0.60 ns shorter [A]
VDD = {"ss": 1.08, "tt": 1.2, "ff": 1.32}
NS = (16, 32, 64, 128, 256, 512)
EV = os.path.join(REPO, "results", "v2.1", "evidence")


def held_from(t, ok):
    if not ok[-1]:
        return None
    k = len(ok) - 1
    while k > 0 and ok[k - 1]:
        k -= 1
    return float(t[k])


def n_at(ns, ts, w):
    """continuous row count at which t149(N) reaches the window w (piecewise linear in N; linear extrapolation
    above the last point is flagged)."""
    pts = []
    for n, t in zip(ns, ts):                 # contiguous valid prefix only (None = no guard within 3 ns)
        if t is None:
            break
        pts.append((n, t))
    if not pts or pts[0][1] > w:
        return {"n": None, "note": "fails at the smallest N"}
    for (n0, t0), (n1, t1) in zip(pts, pts[1:]):
        if t1 >= w:
            return {"n": n0 + (w - t0) * (n1 - n0) / (t1 - t0), "note": "interpolated"}
    if len(pts) < 2 or len(pts) < len(ns):
        return {"n": float(pts[-1][0]), "note": "lower bound: last valid N (no guard beyond)"}
    (n0, t0), (n1, t1) = pts[-2], pts[-1]
    return {"n": n1 + (w - t1) * (n1 - n0) / (t1 - t0), "note": "EXTRAPOLATED beyond the last simulated N"}


# ---------------------------------------------------------------------------------------------------------------
def part1_claims():
    """Verify the six stated disadvantages against the stored data, with definitions."""
    o = {}
    m = {}
    for arch, d in (("I+", "scale_i21fb_16x64_{}_rs"), ("B2", "scale_conv21_16x64_{}")):
        for c, p in (("ss", "ss_1.08_-40"), ("tt", "tt_1.2_27")):
            s = json.load(open(os.path.join(EV, d.format(p), "summary.json")))
            m[f"{arch}_{c}"] = {"sense_margin_min_mV": round(s["sense_margin_min_mV"], 1),
                                "t_dev_ticks": s["cfg"]["t_dev"], "t_sa_ticks": s["cfg"]["t_sa"],
                                "disturb_max_V": round(s["disturb_max_V"], 3)}
    o["sense_margin"] = {"values": m, "ratio_ss": m["B2_ss"]["sense_margin_min_mV"] / m["I+_ss"]["sense_margin_min_mV"],
                         "ratio_tt": m["B2_tt"]["sense_margin_min_mV"] / m["I+_tt"]["sense_margin_min_mV"],
                         "definition": "macro21.evaluate: at the SAE 50 % crossing; I+: min over columns of "
                                       "min(|BL - Vref_local|, |BLB - Vref_local|); B2: min over columns of |BL - BLB|. "
                                       "16 rows x 64 columns, random data (seed 7), worst over all sense commands"}
    r = json.load(open(os.path.join(REPO, "results/v2.1/ctrl/rows21.json")))
    rows = {}
    for c in ("ss", "tt"):
        se = [r["single_ended_from_V2_run"][f"{c}_{n}"] for n in NS]
        df = [r["differential"][f"{c}_{n}"]["t149_ns"] for n in NS]
        w, wb = WIN[c], WIN_B2[c]
        a, b = n_at(NS, se, w), n_at(NS, df, w)
        a2, b2 = n_at(NS, se, wb), n_at(NS, df, wb)
        pow2 = lambda ts, ww, gd: max([n for n, t in zip(NS, ts) if t is not None and t <= ww - gd] or [0])
        rows[c] = {"t149_single_ns": dict(zip(map(str, NS), se)), "t149_diff_ns": dict(zip(map(str, NS), df)),
                   "window_Iplus_ns": w, "window_B2_own_ns": wb,
                   "N_max_continuous_at_Iplus_window": {"I+": a, "B2": b, "ratio": b["n"] / a["n"]},
                   "N_max_continuous_at_B2_own_window": {"I+": a2, "B2": b2,
                                                         "ratio": (b2["n"] / a2["n"]) if a2["n"] else None},
                   "N_max_pow2_at_Iplus_window": {f"guard_{int(gd * 1e3)}ps": {"I+": pow2(se, w, gd), "B2": pow2(df, w, gd)}
                                                  for gd in (0.0, 0.1)}}
    o["rows"] = {"per_corner": rows,
                 "definition": "t149 = first time after the WL-driver input from which the expected-low line is <= "
                               "Vref - 149 mV and the expected-high line >= Vref + 149 mV (single-ended, Vref 0.70 VDD), "
                               "or |BL - BLB| >= 149 mV with the correct sign (differential), held to the end of the "
                               "3 ns window; worst over data and near / far row. One column, 64-column wordlines. The "
                               "'B2' curve is a same-row differential read of the split cell (each gate its own driver), "
                               "not the conv21 column."}
    cost = {}
    for c in ("ss", "tt"):
        for rr in csv.DictReader(open(os.path.join(REPO, f"characterization/v21_primitive_costs_{c}64.csv"))):
            if rr["arch"] in ("i21fb", "conv21") and rr["command"] in ("READ", "OPR_logic", "OP2_add", "LOADA", "OPB_add"):
                cost[f"{rr['arch']}_{c}_{rr['command']}"] = float(rr["time_ns"])
    o["single_operand_latency"] = {"command_time_ns": cost,
                                   "delta_ns": cost["i21fb_ss_READ"] - cost["conv21_ss_READ"],
                                   "explained_by_ticks_ns": ((26 - 14) + (28 - 25)) * 0.05,
                                   "note": "I+ t_dev 26 / t_sa 28 vs B2 t_dev 14 / t_sa 25 ticks of 50 ps"}
    wl = {}
    for c in ("ss", "tt"):
        s = json.load(open(os.path.join(REPO, f"results/v2.1/ctrl/strategy21_64_{c}.json")))
        for strat in ("B", "C"):
            g = s["iplus_over_b2"][strat]
            pw = {x["workload"]: round(x["lat"], 3) for x in g["per_workload"] if x["lat"] > 1.0}
            wl[f"{c}_{strat}"] = {"energy_geomean": round(g["geomean"]["E"], 3), "latency_geomean": round(g["geomean"]["lat"], 3),
                                  "edp_geomean": round(g["geomean"]["edp"], 3), "b2_faster": pw, "n": g["n"]}
    o["workloads"] = wl
    sa = json.load(open(os.path.join(REPO, "results/sense_amp.json")))
    o["sa_v1"] = {"offset_sigma_mV": sa["offset_mc"]["sigma_mV"], "samples": sa["offset_mc"]["samples"],
                  "kickback_mV_20fF": sa["kickback"]["kickback_max_dev_mV"],
                  "note": "V1 StrongARM (same subcircuit and sizing as V2.1), TT 1.2 V, 100 samples, 2 unresolved; "
                          "the 149 mV guard is a deterministic stand-in, not an MC result"}
    return o


# ---------------------------------------------------------------------------------------------------------------
def part2_margin():
    """Decompose the measured margin at SAE in the full arrays; kickback asymmetry in the 300 ps after SAE."""
    o = {}
    for c, p in (("ss", "ss_1.08_-40"), ("tt", "tt_1.2_27")):
        vdd = VDD[c]
        for arch, d in (("I+", f"scale_i21fb_16x64_{p}_rs"), ("B2", f"scale_conv21_16x64_{p}")):
            w = np.load(os.path.join(EV, d, "waveforms.npz"))
            s = json.load(open(os.path.join(EV, d, "summary.json")))
            t = w["time"]
            rec = {"hi": [], "lo": [], "vref": [], "margin_hi": [], "margin_lo": [], "diff": [], "kick_hi": [],
                   "kick_sa_input": []}
            for cm in s["commands"]:
                if "t_sae_ns" not in cm:
                    continue
                ts = cm["t_sae_ns"] * 1e-9
                win = (t > ts) & (t < ts + 0.3e-9)
                for col in range(64):
                    bl, blb = w[f"v_bl{col}"], w[f"v_blb{col}"]
                    a, b = np.interp(ts, t, bl), np.interp(ts, t, blb)
                    if arch == "I+":
                        vr = w[f"v_vref{col}"]
                        v = np.interp(ts, t, vr)
                        rec["vref"].append(v)
                        for line, x in ((bl, a), (blb, b)):
                            if x > v:
                                rec["hi"].append(x)
                                rec["margin_hi"].append(x - v)
                                rec["kick_hi"].append(line[win].min() - x)
                                rec["kick_sa_input"].append((line - vr)[win].min() - (x - v))
                            else:
                                rec["lo"].append(x)
                                rec["margin_lo"].append(v - x)
                    else:
                        hi, lo = (bl, blb) if a > b else (blb, bl)
                        xh, xl = max(a, b), min(a, b)
                        rec["hi"].append(xh)
                        rec["lo"].append(xl)
                        rec["diff"].append(xh - xl)
                        rec["kick_hi"].append(hi[win].min() - xh)
                        rec["kick_sa_input"].append((hi - lo)[win].min() - (xh - xl))
            q = {k: (float(np.min(v)), float(np.median(v)), float(np.max(v))) for k, v in rec.items() if v}
            o[f"{arch}_{c}"] = {"min_med_max_V": q, "vdd": vdd}
        # factorisation of the margin ratio (worst-case values)
        I, B = o[f"I+_{c}"]["min_med_max_V"], o[f"B2_{c}"]["min_med_max_V"]
        m_i = min(I["margin_hi"][0], I["margin_lo"][0])
        m_b = B["diff"][0]
        sw_i = I["hi"][0] - I["lo"][2]                    # worst swing seen by I+ (lowest high, highest low)
        sw_b = m_b
        o[f"factorisation_{c}"] = {
            "B2_margin": m_b, "Iplus_margin": m_i, "ratio": m_b / m_i,
            "f1_swing_ratio_B2_over_Iplus": sw_b / sw_i,
            "f2_single_ended_halving": 2.0,
            "f3_reference_off_centre": (sw_i / 2) / m_i,
            "product": (sw_b / sw_i) * 2.0 * (sw_i / 2) / m_i,
            "overshoot_above_VDD_in_Iplus_high_margin_V": I["hi"][0] - VDD[c],
            "vref_ratio_nominal": 0.70,
            "post_kick_margin": {"I+": m_i + I["kick_sa_input"][0], "B2": m_b + min(0.0, B["kick_sa_input"][0])},
            "post_kick_ratio": (m_b + min(0.0, B["kick_sa_input"][0])) / (m_i + I["kick_sa_input"][0])}
    return o


# ---------------------------------------------------------------------------------------------------------------
def part3_rows():
    V = json.load(open(os.path.join(REPO, "results/v2/premc/split_rows.json")))
    R = json.load(open(os.path.join(REPO, "results/v2.1/ctrl/rows21.json")))
    o = {"t149_single_recomputed": {}, "t149_diff_emulated": {}, "t149_diff_rows21": {}, "cf_vref": {},
         "fit": {}, "discharge": {}, "leak": {}, "disturb": {}, "wl_energy_fJ": {}, "overdrive_at_window": {},
         "curves": {}}
    by = {}
    for r in V:
        by.setdefault((r["corner"], r["n"]), []).append(r)
    # --- t149 single-ended (actual Vref 0.70) + counterfactual thresholds
    ratios = [round(x, 2) for x in np.arange(0.60, 0.93, 0.01)]
    for c in ("tt", "ss", "ff"):
        vdd = VDD[c]
        for n in NS:
            recs = by[(c, n)]

            def t_se(ratio):
                vr = ratio * vdd
                ts = []
                for r in recs:
                    t = np.array(r["t_ns"])
                    ok = np.ones_like(t, dtype=bool)
                    if r["L"] is not None:
                        ok &= np.array(r["L"]) <= vr - G
                    if r["H"] is not None:
                        ok &= np.array(r["H"]) >= vr + G
                    ts.append(held_from(t, ok))
                return None if any(x is None for x in ts) else max(ts)
            o["t149_single_recomputed"][f"{c}_{n}"] = t_se(0.70)
            o["cf_vref"][f"{c}_{n}"] = {str(x): t_se(x) for x in ratios}
            # differential emulation: expected-high line minus expected-low line of the SAME access (one cell
            # pulls one line, the other line is held) = the signal of a same-row differential read
            te = []
            for r in recs:
                if r["H"] is not None and r["L"] is not None:
                    t = np.array(r["t_ns"])
                    te.append(held_from(t, np.array(r["H"]) - np.array(r["L"]) >= G))
            o["t149_diff_emulated"][f"{c}_{n}"] = None if any(x is None for x in te) else max(te)
            if c in ("ss", "tt"):
                o["t149_diff_rows21"][f"{c}_{n}"] = R["differential"][f"{c}_{n}"]["t149_ns"]
            # discharge rate of the expected-low line: 0.10 V drop after the first 0.02 V (excludes WL rise)
            rates, v0s = [], []
            for r in recs:
                if r["L"] is None:
                    continue
                t, L = np.array(r["t_ns"]), np.array(r["L"])
                v0 = L[0]
                ia = np.argmax(L <= v0 - 0.02)
                ib = np.argmax(L <= v0 - 0.12)
                if L[ia] <= v0 - 0.02 and L[ib] <= v0 - 0.12 and ib > ia:
                    rates.append(0.10 / (t[ib] - t[ia]))
                v0s.append(v0)
            o["discharge"][f"{c}_{n}"] = {"rate_V_per_ns_min": min(rates) if rates else None,
                                          "rate_V_per_ns_mean": float(np.mean(rates)) if rates else None,
                                          "v_bl_start_V": float(np.mean(v0s))}
            # leakage: droop of the expected-high line from 1.0 ns to the end of the WL window (after the coupling
            # transients), worst record; background = worst case (all unselected cells leak this line)
            dr = []
            for r in recs:
                if r["H"] is None:
                    continue
                t, H = np.array(r["t_ns"]), np.array(r["H"])
                k0, k1 = np.argmin(abs(t - 1.0)), len(t) - 1
                dr.append((H[k0] - H[k1]) / (t[k1] - t[k0]))
            o["leak"][f"{c}_{n}"] = {"droop_V_per_ns_max": max(dr),
                                     "H_min_V": min(min(r["H"]) for r in recs if r["H"] is not None)}
            o["disturb"][f"{c}_{n}"] = {"single_ended": max(max(r["disturb"]) for r in recs),
                                        "differential_rows21": R["differential"].get(f"{c}_{n}", {}).get("disturb_max_V")}
            o["wl_energy_fJ"][f"{c}_{n}"] = max(r["wl_energy_fJ"] for r in recs)
            # SA input overdrive at the I+ window and at the B2 window (worst record)
            if c in WIN:
                od = {}
                for lab, w in (("Iplus_window", WIN[c]), ("B2_window", WIN_B2[c])):
                    vr = 0.70 * vdd
                    se, df = [], []
                    for r in recs:
                        t = np.array(r["t_ns"])
                        h = np.interp(w, t, r["H"]) if r["H"] is not None else None
                        l = np.interp(w, t, r["L"]) if r["L"] is not None else None
                        se += ([h - vr] if h is not None else []) + ([vr - l] if l is not None else [])
                        if h is not None and l is not None:
                            df.append(h - l)
                    od[lab] = {"single_ended_V": min(se), "differential_V": min(df)}
                o["overdrive_at_window"][f"{c}_{n}"] = od
            # representative curves for the waveform plot (far-row a=0 b=0 record: BL low, BLB high)
            rr = [r for r in recs if r["a"] == 0 and r["b"] == 0 and r["ra"] == n - 1]
            if rr:
                o["curves"][f"{c}_{n}"] = {"t": rr[0]["t_ns"][::3], "L": rr[0]["L"][::3], "H": rr[0]["H"][::3]}
    # --- validation gate: the recomputed single-ended t149 must equal rows21 / the V2 summary
    gate = {k: (round(v, 2) if v is not None else None) == R["single_ended_from_V2_run"].get(k)
            for k, v in o["t149_single_recomputed"].items() if k in R["single_ended_from_V2_run"]}
    o["gate_single_matches_rows21"] = all(gate.values())
    # --- linear fit in the bitline-limited region (N >= 128): t149 = t0 + k N
    for c in ("ss", "tt"):
        f = {}
        for lab, src in (("single", o["t149_single_recomputed"]), ("diff", o["t149_diff_rows21"])):
            pts = [(n, src[f"{c}_{n}"]) for n in (128, 256, 512) if src.get(f"{c}_{n}") is not None]
            if len(pts) >= 2:
                k, t0 = np.polyfit([p[0] for p in pts], [p[1] for p in pts], 1)
                f[lab] = {"ps_per_row": k * 1e3, "t0_ns": t0, "points": pts}
        vdd = VDD[c]
        v0 = o["discharge"][f"{c}_256"]["v_bl_start_V"]
        f["slope_ratio"] = f["single"]["ps_per_row"] / f["diff"]["ps_per_row"]
        f["required_swing_V"] = {"single_ended": v0 - (0.70 * vdd - G), "differential": G}
        f["required_swing_ratio"] = f["required_swing_V"]["single_ended"] / G
        o["fit"][c] = f
    # --- C_BL and I_read: 1/rate = (C_p + N c_row) / I  ->  intercept / slope = C_p / c_row (in rows)
    for c in ("tt", "ss", "ff"):
        ns = [n for n in NS if o["discharge"][f"{c}_{n}"]["rate_V_per_ns_mean"]]
        inv = [1 / o["discharge"][f"{c}_{n}"]["rate_V_per_ns_mean"] for n in ns]
        b, a = np.polyfit(ns, inv, 1)
        o["discharge"][f"fit_{c}"] = {"ns_per_V_per_row": b, "ns_per_V_fixed": a, "C_periph_in_rows": a / b}
    # anchor: B2 LOADA precharge-rail energy at SS restores one fully developed line per column
    cost = {r["command"]: r for r in csv.DictReader(open(os.path.join(REPO, "characterization/v21_primitive_costs_ss64.csv")))
            if r["arch"] == "conv21"}
    e_pre = float(cost["LOADA"]["precharge_fJ"]) / 64
    lo_ss = 0.19                                      # B2 low line at SAE, SS (part2, median)
    kick = 0.15                                       # high line restored after kickback (part2)
    c16 = e_pre / (1.08 * ((1.08 - lo_ss) + kick))
    fs = o["discharge"]["fit_ss"]
    c_row = c16 / (16 + fs["C_periph_in_rows"])
    o["cbl"] = {"C_BL_16_fF": c16, "c_row_fF": c_row, "C_periph_fF": fs["C_periph_in_rows"] * c_row,
                "c_row_wire_model_fF": 0.18, "c_row_device_part_fF": c_row - 0.18,
                "I_read_uA_ss": c_row / fs["ns_per_V_per_row"],
                "basis": "[E] C_BL(16) from the B2 LOADA precharge-rail energy (SS, per column, one line restored "
                         "from 0.19 V plus a 0.15 V kickback on the other line); C_periph / c_row from the linear fit of "
                         "1 / discharge rate vs N (split_rows, SS); I_read = c_row / slope (average current over the "
                         "first 0.1 V after a 0.02 V offset)",
                "pex_wire_scale": {"extracted_dense_fF_per_um": [0.258, 0.262], "row_pitch_um_IHP": 1.07,
                                   "c_wire_row_extracted_fF": [round(0.258 * 1.07, 3), round(0.262 * 1.07, 3)],
                                   "note": "FasterCap S3 / S5 victim with min-space neighbours: 84-85 % of it is "
                                           "coupling to the adjacent lines (cap_summary.json); the schematic bitline "
                                           "model has 0.18 fF/row to ground only and NO line-to-line coupling"}}
    for c in ("tt", "ff"):
        f = o["discharge"][f"fit_{c}"]
        o["cbl"][f"I_read_uA_{c}"] = c_row / f["ns_per_V_per_row"]
    # leakage current per unselected cell (FF 125 C is the hot corner)
    for c in ("ff", "tt", "ss"):
        lk = {}
        for n in NS:
            cb = c16 + (n - 16) * c_row
            i_tot = o["leak"][f"{c}_{n}"]["droop_V_per_ns_max"] * cb      # fF * V/ns = uA
            lk[str(n)] = {"I_leak_total_uA": i_tot, "per_cell_nA": i_tot / max(n - 1, 1) * 1e3}
        o["leak"][f"current_{c}"] = lk
    # counterfactual: best single-ended Vref and its row capacity at the SS window
    cf = {}
    for c in ("ss", "tt"):
        best = {}
        for x in ratios:
            ts = [o["cf_vref"][f"{c}_{n}"][str(x)] for n in NS]
            nn = n_at(NS, ts, WIN[c])
            best[str(x)] = nn["n"]
        k = max((v or 0, kx) for kx, v in best.items())
        cf[c] = {"N_max_by_vref_ratio": best, "best_ratio": float(k[1]), "best_N": k[0], "N_at_0.70": best["0.7"]}
    # high-side ceiling: the largest Vref ratio for which the expected-high line keeps the guard at every corner,
    # over the whole 3 ns window, for each N (includes worst-case leakage, no Vref error beyond the guard)
    ceil = {}
    for n in NS:
        ceil[str(n)] = min((o["leak"][f"{c}_{n}"]["H_min_V"] - G) / VDD[c] for c in ("tt", "ss", "ff"))
    cf["high_side_vref_ceiling_ratio"] = ceil
    o["cf_best_vref"] = cf
    return o


# ---------------------------------------------------------------------------------------------------------------
def part4_capacity(rows):
    """Equal usable capacity (256 rows x 64 columns = 16 kb): area per bit and re-priced workload energy / latency."""
    import bench21 as B
    cbl = rows["cbl"]
    C = lambda n: cbl["C_BL_16_fF"] + (n - 16) * cbl["c_row_fF"]
    curves = {}
    V = json.load(open(os.path.join(REPO, "results/v2/premc/split_rows.json")))
    for r in V:
        if r["corner"] == "ss" and r["L"] is not None:
            curves.setdefault(r["n"], []).append((np.array(r["t_ns"]), np.array(r["L"])))

    def dv(n, w):
        """mean developed swing of a discharging line at window w (ns from driver input), SS [M curves]"""
        return float(np.mean([L[0] - np.interp(w, t, L) for t, L in curves[n]]))
    t1 = rows["t149_single_recomputed"]
    t2 = rows["t149_diff_rows21"]

    def ticks(t149, w, guard):
        return max(0, math.ceil(round((t149 + guard - w) / 0.05, 6)))
    cfgs = {}
    for guard in (0.0, 0.1):
        g = f"g{int(guard * 1e3)}"
        cfgs[g] = {
            "B2_1x256": dict(arch="conv21", banks=1, n=256, extra=ticks(t2["ss_256"], WIN_B2["ss"], guard)),
            "B2_1x16_ref": dict(arch="conv21", banks=16, n=16, extra=0),
            "I+_1x256": dict(arch="i21fb_rs", banks=1, n=256, extra=ticks(t1["ss_256"], WIN["ss"], guard)),
            "I+_2x128": dict(arch="i21fb_rs", banks=2, n=128, extra=ticks(t1["ss_128"], WIN["ss"], guard)),
            "I+_4x64": dict(arch="i21fb_rs", banks=4, n=64, extra=ticks(t1["ss_64"], WIN["ss"], guard)),
            "I+_1x16_ref": dict(arch="i21fb_rs", banks=16, n=16, extra=0)}
    T = {"i21fb_rs": 219, "conv21": 224}
    CELL = {"i21fb_rs": 3.007 * 1.1, "conv21": 3.007}
    WLT = {"i21fb_rs": 8, "conv21": 4}                       # wldrv2 (4 T) per wordline; split cell: 2 wordlines / row
    tabs = B.load_table(os.path.join(REPO, "characterization/v21_primitive_costs_ss64.csv"), "ss", 64)
    full = {}
    for rr in csv.DictReader(open(os.path.join(REPO, "characterization/v21_primitive_costs_ss64.csv"))):
        a = rr["arch"] + ("_rs" if rr["read_single"] == "True" else "")
        full.setdefault(a, {})[rr["command"]] = rr
    W = B.workloads(random.Random(1))
    res = {}
    for g, cs in cfgs.items():
        res[g] = {}
        for name, cf in cs.items():
            arch, n, ext = cf["arch"], cf["n"], cf["extra"]
            w0 = WIN["ss"] if arch == "i21fb_rs" else WIN_B2["ss"]
            w = w0 + ext * 0.05
            k_bl = C(n) * dv(n, w) / (C(16) * dv(16, w0))     # bitline energy scale of a sense command [A]
            k_wr = C(n) / C(16)                                # full-swing write / writeback scale [A]
            k_dec = math.log2(n) / math.log2(16)               # predecoder / row gates [E]
            tab = {}
            for k, (e, t) in tabs[arch].items():
                rr = full[arch][k]
                pre, wb = float(rr["precharge_fJ"]), float(rr["writeback_fJ"])
                dec = float(rr["predecoders_fJ"]) + float(rr["row_gates_fJ"])
                if k.startswith("LOCAL"):
                    tab[k] = (e, t)
                elif k.startswith(("WB", "WRITE")):
                    tab[k] = (e + (pre + wb) * (k_wr - 1) + dec * (k_dec - 1), t)
                else:
                    tab[k] = (e + pre * (k_bl - 1) + dec * (k_dec - 1), t + ext * 0.05)
            E, L = [], []
            per = {}
            for wn, f in W.items():
                try:
                    cmds, ok, info = f(arch)
                except ValueError:
                    continue
                e, t, miss = B.price(cmds, tab, arch)
                per[wn] = (e, t)
            area = {a: cf["banks"] * 64 * (T[arch] * a + n * (CELL[arch] + WLT[arch] * a / 64)) for a in (2.5, 4.0)}
            bits = cf["banks"] * n * 64
            res[g][name] = {**cf, "window_ns": w, "k_bitline": k_bl, "k_write": k_wr, "per_workload": per,
                            "area_um2": area, "bits": bits,
                            "bit_per_um2": {a: bits / v for a, v in area.items()},
                            "C_BL_fF": C(n), "swing_V": dv(n, w)}
        # ratios I+ / B2 at equal capacity (each I+ option vs B2_1x256), and the 16-row reference
        for iname in ("I+_1x256", "I+_2x128", "I+_4x64"):
            ri = res[g][iname]
            rb = res[g]["B2_1x256"]
            common = [k for k in ri["per_workload"] if k in rb["per_workload"]]
            er = [ri["per_workload"][k][0] / rb["per_workload"][k][0] for k in common]
            lr = [ri["per_workload"][k][1] / rb["per_workload"][k][1] for k in common]
            ri["vs_B2_1x256"] = {"energy_geomean": st.geometric_mean(er), "latency_geomean": st.geometric_mean(lr),
                                 "edp_geomean": st.geometric_mean([a * b for a, b in zip(er, lr)]),
                                 "area_ratio": {a: ri["area_um2"][a] / rb["area_um2"][a] for a in (2.5, 4.0)},
                                 "b2_faster": sorted(k for k, x in zip(common, lr) if x > 1.0),
                                 "b2_lower_energy": sorted(k for k, x in zip(common, er) if x > 1.0)}
        ri, rb = res[g]["I+_1x16_ref"], res[g]["B2_1x16_ref"]
        common = [k for k in ri["per_workload"] if k in rb["per_workload"]]
        res[g]["ref16_energy_geomean"] = st.geometric_mean([ri["per_workload"][k][0] / rb["per_workload"][k][0] for k in common])
        res[g]["ref16_latency_geomean"] = st.geometric_mean([ri["per_workload"][k][1] / rb["per_workload"][k][1] for k in common])
    # leakage sensitivity: idle banks (only ONE bank active per command at equal SIMD width) [E]
    K = json.load(open(os.path.join(REPO, "results/v2.1/ctrl/contract_k.json")))
    res["idle_power_upper_uW_per_16x64_macro"] = K.get("idle_power_uW_upper")
    for g in cfgs:
        for iname in ("I+_2x128", "I+_4x64"):
            ri, rb = res[g][iname], res[g]["B2_1x256"]
            common = [k for k in ri["per_workload"] if k in rb["per_workload"]]
            # break-even extra standby power of the (banks - 1) idle banks at which the energy geomean reaches 1
            def gm(p_uW):
                return st.geometric_mean([(ri["per_workload"][k][0] + (ri["banks"] - 1) * p_uW * ri["per_workload"][k][1])
                                          / rb["per_workload"][k][0] for k in common])
            lo, hi = 0.0, 1e6
            for _ in range(60):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if gm(mid) < 1 else (lo, mid)
            ri["breakeven_idle_power_per_bank_uW"] = lo
    for g in res:
        if isinstance(res[g], dict):
            for v in res[g].values():
                if isinstance(v, dict):
                    v.pop("per_workload", None)
    return res


# ---------------------------------------------------------------------------------------------------------------
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"


def _ax(plt, title, xl, yl, logx=False):
    fig, ax = plt.subplots(figsize=(6.4, 3.9), dpi=100)
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    ax.set_xlabel(xl, color=INK2, fontsize=9)
    ax.set_ylabel(yl, color=INK2, fontsize=9)
    if logx:
        ax.set_xscale("log", base=2)
        ax.set_xticks(NS)
        ax.set_xticklabels([str(n) for n in NS])
    ax.grid(True, color=GRID, lw=0.8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=INK2, labelsize=8)
    return fig, ax


def _save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, name), format="svg")
    if os.environ.get("V22_PNG"):                       # optional raster preview for visual checks
        fig.savefig(os.path.join(os.environ["V22_PNG"], name.replace(".svg", ".png")), format="png")


def figures(p1, p2, p3, p4):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["font.family"] = "DejaVu Sans"
    mk = dict(lw=2, ms=7, marker="o")
    # 1 sensing margin (SA input overdrive) vs rows at the I+ window, SS
    fig, ax = _ax(plt, "SA input signal at the I+ sensing instant (SS, 1.10 ns window)", "rows per bitline",
                  "worst signal at SAE (V)", logx=True)
    se = [p3["overdrive_at_window"][f"ss_{n}"]["Iplus_window"]["single_ended_V"] for n in NS]
    df = [p3["overdrive_at_window"][f"ss_{n}"]["Iplus_window"]["differential_V"] for n in NS]
    ax.plot(NS, df, color=BLUE, label="differential |H - L| (B2-type)", **mk)
    ax.plot(NS, se, color=ORANGE, label="single-ended vs Vref 0.70 VDD (I+)", **mk)
    ax.axhline(G, color=INK2, lw=1, ls="--")
    ax.text(NS[0], G + 0.02, "149 mV guard", color=INK2, fontsize=8)
    ax.set_ylim(min(se + [0]) - 0.1, 1.2)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    _save(fig, "v22_margin_vs_rows.svg")
    plt.close(fig)
    # 2 bitline voltage vs time, SS
    fig, ax = _ax(plt, "Bitline development, SS 1.08 V -40 C (far row, worst-case background)",
                  "time from WL-driver input (ns)", "bitline voltage (V)")
    cols = {16: BLUE, 64: AQUA, 256: ORANGE, 512: YELLOW}
    for n, col in cols.items():
        cv = p3["curves"][f"ss_{n}"]
        ax.plot(cv["t"], cv["L"], color=col, lw=2, label=f"{n} rows (discharging line)")
        ax.plot(cv["t"], cv["H"], color=col, lw=1, ls=":")
    vr = 0.70 * 1.08
    ax.axhline(vr, color=INK, lw=1)
    ax.text(2.25, vr + 0.015, "Vref 0.756 V", fontsize=8, color=INK)
    ax.axhspan(vr - G, vr + G, color="#999999", alpha=0.12, lw=0)
    ax.text(2.25, vr - G - 0.05, "+/-149 mV guard", fontsize=8, color=INK2)
    ax.axhline(1.084 - G, color=INK2, lw=1, ls="--")
    ax.text(2.25, 1.084 - G + 0.015, "differential needs only this", fontsize=8, color=INK2)
    ax.axvline(WIN["ss"], color=INK2, lw=1, ls="-.")
    ax.text(WIN["ss"] + 0.03, 1.17, "I+ window", fontsize=8, color=INK2)
    ax.axvline(WIN_B2["ss"], color=INK2, lw=1, ls="-.")
    ax.text(WIN_B2["ss"] + 0.03, 1.17, "B2 window", fontsize=8, color=INK2)
    ax.set_xlim(0, 3.0)
    ax.set_ylim(-0.05, 1.25)
    ax.legend(frameon=False, fontsize=7.5, loc="lower left", bbox_to_anchor=(0.42, 0.0))
    _save(fig, "v22_bitline_vs_time.svg")
    plt.close(fig)
    # 3 development time vs rows
    fig, ax = _ax(plt, "Time to a 149 mV guard vs rows (SS)", "rows per bitline", "t149 from WL-driver input (ns)", logx=True)
    s_ = [p3["t149_single_recomputed"][f"ss_{n}"] for n in NS]
    d_ = [p3["t149_diff_rows21"][f"ss_{n}"] for n in NS]
    cfb = p3["cf_best_vref"]["ss"]["best_ratio"]
    c_ = [p3["cf_vref"][f"ss_{n}"][str(cfb)] for n in NS]
    ax.plot([n for n, v in zip(NS, s_) if v], [v for v in s_ if v], color=ORANGE, label="single-ended, Vref 0.70 VDD (I+ as built)", **mk)
    ax.plot([n for n, v in zip(NS, c_) if v], [v for v in c_ if v], color=YELLOW,
            label=f"single-ended, Vref {cfb:.2f} VDD (counterfactual)", **mk)
    ax.plot(NS, d_, color=BLUE, label="differential (same split cell)", **mk)
    ax.axhline(WIN["ss"], color=INK2, lw=1, ls="--")
    ax.text(16, WIN["ss"] + 0.03, "I+ window 1.10 ns", color=INK2, fontsize=8)
    ax.axhline(WIN_B2["ss"], color=INK2, lw=1, ls=":")
    ax.text(16, WIN_B2["ss"] + 0.03, "B2 window 0.50 ns", color=INK2, fontsize=8)
    ax.legend(frameon=False, fontsize=7.5, loc="upper left", bbox_to_anchor=(0.0, 0.88))
    _save(fig, "v22_tdev_vs_rows.svg")
    plt.close(fig)
    # 4 leakage vs rows (FF 125 C only: at TT / SS the droop is below the 10 uV resolution of the stored waveforms)
    fig, ax = _ax(plt, "Leakage onto the expected-high bitline, FF 1.32 V 125 C", "rows per bitline",
                  "current (uA, log scale)", logx=True)
    ax.set_yscale("log")
    ax.plot(NS, [p3["leak"]["current_ff"][str(n)]["I_leak_total_uA"] for n in NS], color=ORANGE,
            label="total leakage of the N-1 unselected cells (worst-case data)", **mk)
    ax.axhline(p3["cbl"]["I_read_uA_ff"], color=BLUE, lw=2)
    ax.text(16, p3["cbl"]["I_read_uA_ff"] * 1.15, f"cell read current, FF ~{p3['cbl']['I_read_uA_ff']:.0f} uA", color=INK2, fontsize=8)
    ax.set_ylim(0.05, 200)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    _save(fig, "v22_leakage_vs_rows.svg")
    plt.close(fig)
    # 5 read (bitline) energy vs rows per two-operand access, each at its own minimal window
    fig, ax = _ax(plt, "Bitline energy per two-operand access, minimal window (SS, model)", "rows per bitline",
                  "energy per column (fJ)", logx=True)
    cb = p3["cbl"]
    Cn = lambda n: cb["C_BL_16_fF"] + (n - 16) * cb["c_row_fF"]
    v0 = 1.084
    e_i = [1.0 * Cn(n) * 1.08 * (v0 - (0.70 * 1.08 - G)) for n in NS]
    e_b = [2.0 * Cn(n) * 1.08 * G for n in NS]
    ax.plot(NS, e_i, color=ORANGE, label="I+: 1 line expected, swing 0.48 V", **mk)
    ax.plot(NS, e_b, color=BLUE, label="B2: 2 sense commands x 1 line, swing 0.149 V", **mk)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    _save(fig, "v22_energy_vs_rows.svg")
    plt.close(fig)
    # 6 disturbance vs rows
    fig, ax = _ax(plt, "Worst storage-node disturbance of the accessed cell", "rows per bitline", "disturbance (V)", logx=True)
    for c, col, lab in (("ff", ORANGE, "single-ended split access, FF"), ("ss", AQUA, "single-ended split access, SS")):
        ax.plot(NS, [p3["disturb"][f"{c}_{n}"]["single_ended"] for n in NS], color=col, label=lab, **mk)
    ax.plot(NS, [p3["disturb"][f"ss_{n}"]["differential_rows21"] for n in NS], color=BLUE, lw=2, ls="--", marker="o",
            ms=9, mfc="none", label="same-row differential, SS (identical to single-ended)")
    ax.axhline(0.30, color=INK2, lw=1, ls="--")
    ax.text(16, 0.305, "0.30 V disturbance limit (V2)", color=INK2, fontsize=8)
    ax.set_ylim(0, 0.34)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    _save(fig, "v22_disturb_vs_rows.svg")
    plt.close(fig)
    # 7 margin decomposition bar (SS): where the 944 / 370 mV come from
    f = p2["factorisation_ss"]
    fig, ax = _ax(plt, "SA input at SAE and after kickback, 16 x 64 full arrays, SS", "", "worst signal (mV)")
    labs = ["B2 at SAE", "B2 after kick", "I+ at SAE", "I+ after kick"]
    vals = [f["B2_margin"] * 1e3, f["post_kick_margin"]["B2"] * 1e3, f["Iplus_margin"] * 1e3, f["post_kick_margin"]["I+"] * 1e3]
    ax.bar(labs, vals, color=[BLUE, BLUE, ORANGE, ORANGE], width=0.55, edgecolor="white", linewidth=2)
    for i, v in enumerate(vals):
        ax.text(i, v + 15, f"{v:.0f}", ha="center", fontsize=9, color=INK)
    ax.axhline(G * 1e3, color=INK2, lw=1, ls="--")
    ax.text(1.5, G * 1e3 + 12, "guard", fontsize=8, color=INK2, ha="center")
    ax.grid(axis="x", visible=False)
    _save(fig, "v22_margin_decomposition.svg")
    plt.close(fig)


def main():
    os.makedirs(OUT, exist_ok=True)
    p1 = part1_claims()
    p2 = part2_margin()
    p3 = part3_rows()
    if not p3["gate_single_matches_rows21"]:
        sys.exit("validation gate failed: recomputed single-ended t149 differs from rows21")
    p4 = part4_capacity(p3)
    curves = p3.pop("curves")
    json.dump({"doc": __doc__, "claims": p1, "margin": p2, "rows": p3, "capacity": p4},
              open(os.path.join(OUT, "rootcause22.json"), "w"), indent=1, default=float)
    p3["curves"] = curves
    figures(p1, p2, p3, p4)
    print("gate:", p3["gate_single_matches_rows21"])
    print("margin factorisation SS:", json.dumps(p2["factorisation_ss"], default=float, indent=1))
    print("fit:", json.dumps(p3["fit"], default=float, indent=1))
    print("cbl:", json.dumps({k: v for k, v in p3["cbl"].items() if k != "pex_wire_scale"}, default=float, indent=1))
    print("cf best vref:", json.dumps({k: (v if k == "high_side_vref_ceiling_ratio" else {kk: vv for kk, vv in v.items() if kk != "N_max_by_vref_ratio"})
                                       for k, v in p3["cf_best_vref"].items()}, default=float, indent=1))
    print("rows claim:", json.dumps({c: {k: v for k, v in d.items() if k.startswith("N_max")} for c, d in p1["rows"]["per_corner"].items()}, default=float, indent=1))
    for g in ("g0", "g100"):
        print(g, "ref16 E", round(p4[g]["ref16_energy_geomean"], 3), "lat", round(p4[g]["ref16_latency_geomean"], 3))
        for k, v in p4[g].items():
            if isinstance(v, dict):
                print("  ", k, "banks", v["banks"], "n", v["n"], "extra", v["extra"], "kbl %.2f" % v["k_bitline"],
                      "bit/um2 %.3f-%.3f" % (v["bit_per_um2"][4.0], v["bit_per_um2"][2.5]),
                      json.dumps(v.get("vs_B2_1x256", ""), default=lambda x: round(x, 3)),
                      "breakeven_uW", round(v.get("breakeven_idle_power_per_bank_uW", -1), 1))


if __name__ == "__main__":
    main()
