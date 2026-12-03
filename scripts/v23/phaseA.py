"""V2.3 Phase A: differential-sensing feasibility from EXISTING waveforms (no simulation).

Sources
  1. full arrays (every cell explicit, V2.1 scale21 program), stored waveforms:
       results/v2.1/evidence/scale_i21fb_<R>x64_ss_1.08_-40_rs/waveforms.npz   (I+, R = 16, 32)
       results/v2.1/evidence/scale_conv21_<R>x64_ss_1.08_-40/waveforms.npz     (B2, R = 16, 32)
  2. V2.2 reduced-column trajectories (results/v2.2/cache22*.jsonl, mode "traj": no SA fire, WL held,
     BL / BLB on a 10 ps grid, worst-case background leaking the expected-high line), I+ 16-256 rows, B2 16-512.

Split-WL operand mapping (I+ OP2: row a on the LEFT access device -> BL, row b on the RIGHT one -> BLB):
    BL falls  <=> A = 0           BLB falls <=> B = 1
    D = BL - BLB:   00 -> D < 0 (BL falls)     11 -> D > 0 (BLB falls)
                    01 -> D ~ 0 (both fall)    10 -> D ~ 0 (neither falls)
  A positively skewed amplifier (out = 1 iff D > T+) is AND, a negatively skewed one (out = 1 iff D < -T-) is NOR.
  Single-row access (I+ OPR / READ, right port only, BL idle = pseudo-reference): D = BL - BLB > 0 <=> B = 1.

Feasibility at time t (window origin = WL-driver output 50 %, as V2.2):
    positive interval  P(t) = [max D(mixed), min D(11)]      negative interval N(t) = [max D(00), min D(mixed)]
    feasible for guard G  <=>  width(P) > 2G and width(N) > 2G
  (a fixed threshold T+ = centre of P, T- = centre of N then has G on each side). Reported for illustrative G;
  topology-specific guards come from Phase E. Compared with the single-ended I+ comparison against the actual
  (shared, kicked) Vref: margin(t) = min over SAs of the signed (line - Vref), as V2.2.

  python3 scripts/v23/phaseA.py   -> results/v2.3/phaseA.json, docs/research/fig/v23a_*.svg
"""
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts"), os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts", "v2")]
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402

EVD = os.path.join(REPO, "results", "v2.1", "evidence")
OUT = os.path.join(REPO, "results", "v2.3")
GUARDS = (0.025, 0.050, 0.075, 0.100, 0.125, 0.149)
DT = 10e-12
WL_SKEW = 17e-12          # worst left / right wordline 50 % skew of an OP2 in the 16 x 64 I+ array (measured, Phase A)
CM_FLOORS = (0.45, 0.55, 0.65)   # latest window: the mixed-01 common mode (both lines falling) above f x VDD


def earliest(width, ws, g):
    """first window from which width >= 2g holds until the end of the record (None: never)."""
    ok = np.asarray(width) >= 2 * g
    if not ok[-1]:
        return None
    bad = np.nonzero(~ok)[0]
    k = 0 if len(bad) == 0 else bad[-1] + 1
    return float(ws[k]) if k < len(ws) else None


def earliest_se(margin, ws, g):
    ok = np.asarray(margin) >= g
    if not ok[-1]:
        return None
    bad = np.nonzero(~ok)[0]
    k = 0 if len(bad) == 0 else bad[-1] + 1
    return float(ws[k]) if k < len(ws) else None


# ------------------------------------------------------------------------------------------ full arrays
def full_array(arch, R):
    a_, suf = {"iplus": ("i21fb", "_rs"), "b2": ("conv21", "")}[arch]
    d = os.path.join(EVD, f"scale_{a_}_{R}x64_ss_1.08_-40{suf}")
    if not os.path.exists(os.path.join(d, "waveforms.npz")):
        return None
    meta = json.load(open(os.path.join(d, "meta.json")))
    cfg = M.Cfg(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in meta["cfg"].items()})
    prog = [eval(p) for p in meta["program"]]
    ticks, wins, xp = M.schedule(cfg, prog)
    mem0 = M.random_mem(cfg.rows, cfg.cols, seed=7)
    gold = M.golden(cfg, xp, mem0)
    z = np.load(os.path.join(d, "waveforms.npz"))
    t = z["time"]
    vdd = cfg.vdd
    C = cfg.cols
    W = lambda n: z["v_" + n]
    bl = {c: W(f"bl{c}") for c in range(C)}
    blb = {c: W(f"blb{c}") for c in range(C)}
    vref = {c: W(f"vref{c}") for c in range(C)} if arch == "iplus" else None
    sae_n = "sae1" if arch == "iplus" else "sae"
    out = []
    for i, ((s0, s1), p) in enumerate(zip(wins, xp)):
        op = p[0]
        if op in ("WRITE", "WB", "LOCAL"):
            continue
        if op == "READ" and arch == "iplus" and cfg.read_single:
            p = ("OPR", p[1], "B", "logic")
            op = "OPR"
        prev = gold[i - 1] if i else {"mem": mem0, "res": [0] * C}
        t0 = s0 * cfg.tick
        # wordlines of this command and the SAE
        if arch == "iplus":
            if op == "OP2":
                wls = [f"wl{p[1]}", f"wlr{p[2]}"]
            else:
                wls = [f"wlr{p[1]}"]
            sae_k = "sae1_g0" if op == "OP2" else "sae2_g0"
        else:
            wls = [f"wl{p[1]}"]
            sae_k = "sae_g0"
        twl = max(S.cross(t, W(w), vdd / 2, True, after=t0) for w in wls)
        tsae = S.cross(t, W(sae_k), vdd / 2, True, after=t0)
        twoff = S.cross(t, W(wls[0]), vdd / 2, False, after=twl)
        ws = np.round(np.arange(0.0, (tsae - twl) * 1e9 + 0.40001, 0.01), 3)
        tt = twl + ws * 1e-9
        I = lambda v: np.interp(tt, t, v)
        cls = {}
        se_margin = np.full(len(tt), np.inf)
        for c in range(C):
            m = prev["mem"]
            if arch == "iplus" and op == "OP2":
                A, B = m[(p[1], c)], m[(p[2], c)]
                k = f"{A}{B}"
            elif arch == "iplus":                       # OPR: B on BLB, BL idle (pseudo-reference)
                B = m[(p[1], c)]
                k = f"B{B}"
            else:                                       # B2: one row on both lines; q = 1 -> BLB falls
                q = m[(p[1], c)]
                k = f"q{q}"
            b_, bb = I(bl[c]), I(blb[c])
            dd, cm = b_ - bb, (b_ + bb) / 2
            e = cls.setdefault(k, {"cols": [], "dmin": None, "dmax": None, "cmmin": None, "cmmax": None})
            e["cols"].append(c)
            for key, v, f in (("dmin", dd, np.minimum), ("dmax", dd, np.maximum), ("cmmin", cm, np.minimum),
                              ("cmmax", cm, np.maximum)):
                e[key] = v if e[key] is None else f(e[key], v)
            if arch == "iplus":
                vr = I(vref[c])
                if op == "OP2":
                    s1 = (b_ - vr) if A == 1 else (vr - b_)
                    s2 = (bb - vr) if B == 0 else (vr - bb)
                    se_margin = np.minimum(se_margin, np.minimum(s1, s2))
                else:
                    s2 = (bb - vr) if B == 0 else (vr - bb)
                    se_margin = np.minimum(se_margin, s2)
            else:
                se_margin = np.minimum(se_margin, np.abs(dd))
        w_sae = (tsae - twl) * 1e9
        rec = {"i": i, "cmd": str(p), "op": op, "t_wl_ns": twl * 1e9, "t_sae_ns": tsae * 1e9,
               "t_wloff_ns": (twoff or np.nan) * 1e9, "window_asbuilt_ns": w_sae, "w_ns": ws.tolist(),
               "classes": {k: {"n_cols": len(v["cols"]), **{q: np.round(v[q], 5).tolist() for q in
                                                             ("dmin", "dmax", "cmmin", "cmmax")}}
                           for k, v in sorted(cls.items())},
               "se_margin": np.round(se_margin, 5).tolist()}
        pre = ws <= w_sae + 1e-9                 # development part (before SAE)
        if arch == "iplus" and op == "OP2" and all(k in cls for k in ("00", "01", "10", "11")):
            mixmax = np.maximum(cls["01"]["dmax"], cls["10"]["dmax"])
            mixmin = np.minimum(cls["01"]["dmin"], cls["10"]["dmin"])
            wp = cls["11"]["dmin"] - mixmax
            wn = mixmin - cls["00"]["dmax"]
            rec["pos_interval"] = [np.round(mixmax, 5).tolist(), np.round(cls["11"]["dmin"], 5).tolist()]
            rec["neg_interval"] = [np.round(cls["00"]["dmax"], 5).tolist(), np.round(mixmin, 5).tolist()]
            rec["width_pos"], rec["width_neg"] = np.round(wp, 5).tolist(), np.round(wn, 5).tolist()
            wmin = np.minimum(wp, wn)
            rec["earliest_diff_ns"] = {f"{g * 1e3:.0f}": earliest(wmin[pre], ws[pre], g) for g in GUARDS}
            rec["mixed_abs_max_mV_at_sae"] = float(np.max(np.abs([mixmax[pre][-1], mixmin[pre][-1]]))) * 1e3
            rec["d_equal_min_mV_at_sae"] = float(min(cls["11"]["dmin"][pre][-1], -cls["00"]["dmax"][pre][-1])) * 1e3
        elif arch == "iplus" and op == "OPR" and all(k in cls for k in ("B0", "B1")):
            wpr = cls["B1"]["dmin"] - cls["B0"]["dmax"]
            rec["width_pseudo"] = np.round(wpr, 5).tolist()
            rec["earliest_pseudo_ns"] = {f"{g * 1e3:.0f}": earliest(wpr[pre], ws[pre], g) for g in GUARDS}
            rec["b0_abs_max_mV_at_sae"] = float(np.max(np.abs(cls["B0"]["dmax"][pre][-1]))) * 1e3
        rec["earliest_se_ns"] = {f"{g * 1e3:.0f}": earliest_se(se_margin[pre], ws[pre], g) for g in GUARDS}
        # bitlines during regeneration: change of D from SAE to SAE + 0.3 ns, per class (kickback + WL-off)
        k_sae = int(np.searchsorted(ws, w_sae))
        k_end = min(len(ws) - 1, k_sae + 30)
        rec["regen_dD_mV"] = {k: [round(float((v["dmin"][k_end] - v["dmin"][k_sae]) * 1e3), 1),
                                  round(float((v["dmax"][k_end] - v["dmax"][k_sae]) * 1e3), 1)] for k, v in cls.items()}
        out.append(rec)
    summ = json.load(open(os.path.join(d, "summary.json")))
    for rec in out:
        rec["disturb_V"] = summ["commands"][rec["i"]].get("disturb_V")
    return {"arch": arch, "rows": R, "corner": "ss", "vdd": vdd, "commands": out}


# ------------------------------------------------------------------------------------------ trajectories
def trajectories():
    rows = {}
    for f in glob.glob(os.path.join(REPO, "results", "v2.2", "cache22*.jsonl")):
        for line in open(f):
            e = json.loads(line)
            k = json.loads(e["key"])
            if k[-1] != "traj" or k[6] != "foundry" or k[7] != "quiet" or k[8] != "quiet":
                continue
            r = e["res"]
            rows[(k[0], k[1], k[2], k[9])] = r
    out = {}
    for (arch, n, corner, vr), r in sorted(rows.items()):
        ws = np.array(r["w_ns"])
        vdd = r["vdd"]
        bl, blb = np.array(r["bl"]), np.array(r["blb"])
        if arch == "iplus":
            # case a = 0, b = 0: BL falls (one cell), BLB held with the worst-case background leaking it
            low, high = bl, blb
            vref = np.array(r["vref"])
            se = np.minimum(high - vref, vref - low)        # single-ended at this Vref (pre-sense, no offset)
            # differential, constructed by symmetry of the split cell (both ports identical devices):
            #   equal classes: |D| = high - low ; mixed 10: |D| <= vdd - high (leak droop, bound: one line not leaked);
            #   mixed 01: both lines discharge: nominal 0 here (row-position term from the full arrays)
            d_eq = high - low
            slope = np.abs(np.gradient(low, ws * 1e-9))                  # V/s
            d_mix = np.abs(vdd - high) + WL_SKEW * slope                  # 10 leak-droop bound + 01 WL-skew term
            width = d_eq - d_mix
            latest = {f"{f:.2f}": next((float(ws[k - 1]) for k in range(1, len(ws)) if low[k] < f * vdd), None)
                      for f in CM_FLOORS}
            ideal = (high - low)                            # single-ended with an ideal mid reference: width
            rec = {"arch": arch, "n": n, "corner": corner, "vref_ratio": vr, "vdd": vdd,
                   "earliest_diff_ns": {f"{g * 1e3:.0f}": earliest(width, ws, g) for g in GUARDS},
                   "earliest_se_ns": {f"{g * 1e3:.0f}": earliest_se(se, ws, g) for g in GUARDS},
                   "earliest_ideal_ref_ns": {f"{g * 1e3:.0f}": earliest(ideal, ws, g) for g in GUARDS},
                   "latest_cm_ns": latest, "d_mixed": d_mix.round(5).tolist(),
                   "w_ns": ws.tolist(), "low": low.round(5).tolist(), "high": high.round(5).tolist(),
                   "vref": vref.round(5).tolist(), "d_equal": d_eq.round(5).tolist(), "d_mixed10_bound": d_mix.round(5).tolist(),
                   "cm_equal": ((high + low) / 2).round(5).tolist()}
        else:
            # B2 trajectory: case a = 0 -> BL falls, BLB held (normal differential read)
            d = blb - bl
            rec = {"arch": arch, "n": n, "corner": corner, "vdd": vdd,
                   "earliest_diff_read_ns": {f"{g * 1e3:.0f}": earliest_se(d, ws, g) for g in GUARDS},
                   "w_ns": ws.tolist(), "d_read": d.round(5).tolist(), "cm": ((bl + blb) / 2).round(5).tolist()}
        out[f"{arch}|{n}|{corner}|{vr}"] = rec
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    res = {"doc": __doc__, "guards_V": GUARDS, "full": {}, "traj": trajectories()}
    for arch in ("iplus", "b2"):
        for R in (16, 32):
            r = full_array(arch, R)
            if r:
                res["full"][f"{arch}|{R}"] = r
    json.dump(res, open(os.path.join(OUT, "phaseA.json"), "w"))
    # printed summary
    for k, r in res["full"].items():
        print("==", k)
        for c in r["commands"]:
            s = f"  {c['i']:2d} {c['cmd'][:34]:34s} win {c['window_asbuilt_ns']:.2f}"
            if "earliest_diff_ns" in c:
                s += f" | diff {c['earliest_diff_ns']} | Deq@sae {c['d_equal_min_mV_at_sae']:.0f} mix {c['mixed_abs_max_mV_at_sae']:.0f}"
            if "earliest_pseudo_ns" in c:
                s += f" | pseudo {c['earliest_pseudo_ns']} B0@sae {c['b0_abs_max_mV_at_sae']:.0f}"
            s += f" | se {c['earliest_se_ns']}"
            print(s)
    for k, r in res["traj"].items():
        if r["arch"] == "iplus":
            print(k, "latest", r["latest_cm_ns"], "diff", r["earliest_diff_ns"], "\n      se", r["earliest_se_ns"], "\n      ideal", r["earliest_ideal_ref_ns"])
        else:
            print(k, "read", r["earliest_diff_read_ns"])


if __name__ == "__main__":
    main()
