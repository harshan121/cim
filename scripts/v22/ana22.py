"""V2.2 analytical part: dual-mode sensing, shared compute periphery, updated equal-capacity cost model.

  python3 scripts/v22/ana22.py   -> results/v2.2/ana22.json

Inputs: measured per-command costs (characterization/v21_primitive_costs_ss64.csv), bench21 workloads (42),
E3 (results/v2.2/e3_rows.json: row capacity / w_min of both real columns), E4 (results/v2.2/e4_standby.json),
rootcause22 C_BL model. Analytical only: no circuit is changed or simulated here.

1. Dual-mode sensing (I+): single-operand commands (READ, OPR) read ONE row; turning on both wordlines of that
   row gives an ordinary differential read of the split cell (BL = q, BLB = not q). Options:
     DM-A  third StrongARM (15 T) on (BL, BLB) + a 2:1 operand select (6 T)                      = +21 T / column
     DM-B  re-use SA1: a CMOS transmission-gate pair switches its reference input from the Vref tap to BLB
           (2 TG = 4 T) + a local control inverter (2 T)                                          = +6 T / column
   Timing: the single-operand commands then use the B2 sense window and t_sa (the differential w_min measured in
   E3 on the real B2 column; the split-cell same-row read was shown equal to it in V2.2 / rootcause22 §4.2):
   READ / OPR take the measured B2 command time (3.25 ns) instead of 4.00 ns. Energy: the I+ measured command
   energy (conservative: DM-B fires one SA instead of two for READ; the TG adds ~2 fF to BLB, < 3 % of C_BL(16)).
2. Shared compute periphery across k shallow banks (D6CIM-like hierarchy, one bank active per command):
   per bank and column: precharge (3 T) + 2 SAs (30 T) + output select TGs (8 T) + write-path bitline switches (4 T)
   shared per column: LUT 32 + carry 22 + result select 18 + operand mux 22 + RES / TAG flip-flops 36 +
   carry latch 24 + write path 32 = 186 T (+ k-way select already counted per bank)
   Lanes stay 64 (one active bank): capacity-oriented, not throughput-oriented.
3. Equal-capacity cost model (16 kb per 64 lanes) with MEASURED standby power (E4, FF 125 C and TT) and the
   re-priced active energy; energy per operation vs duty cycle; break-even idle time.
"""
import csv
import json
import math
import os
import random
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts", "v21", "ctrl"), REPO, HERE]
import bench21 as B          # noqa: E402

OUT = os.path.join(REPO, "results", "v2.2")
CSV = os.path.join(REPO, "characterization", "v21_primitive_costs_ss64.csv")
T_COL = {"i21fb_rs": 219, "conv21": 224}
CELL = {"i21fb_rs": 3.007 * 1.1, "conv21": 3.007}
WLT = {"i21fb_rs": 8, "conv21": 4}
FEEDBACK = ("chain_long", "parity16", "bitmap_filter8", "chain_short")


def tables():
    tabs = B.load_table(CSV, "ss", 64)
    full = {}
    for rr in csv.DictReader(open(CSV)):
        a = rr["arch"] + ("_rs" if rr["read_single"] == "True" else "")
        full.setdefault(a, {})[rr["command"]] = rr
    return tabs, full


def price_all(arch, tab):
    W = B.workloads(random.Random(1))
    per = {}
    for wn, f in W.items():
        try:
            cmds, ok, info = f(arch)
        except ValueError:
            continue
        e, t, miss = B.price(cmds, tab, arch)
        per[wn] = (e, t)
    return per


def ratios(pi, pb):
    common = [k for k in pi if k in pb]
    er = [pi[k][0] / pb[k][0] for k in common]
    lr = [pi[k][1] / pb[k][1] for k in common]
    return {"energy": st.geometric_mean(er), "latency": st.geometric_mean(lr),
            "edp": st.geometric_mean([a * b for a, b in zip(er, lr)]),
            "b2_faster": {k: round(x, 3) for k, x in zip(common, lr) if x > 1.0},
            "feedback": {k: round(pi[k][1] / pb[k][1], 3) for k in FEEDBACK if k in common}}


def dual_mode():
    tabs, full = tables()
    ti, tb = dict(tabs["i21fb_rs"]), tabs["conv21"]
    base = ratios(price_all("i21fb_rs", ti), price_all("conv21", tb))
    out = {"baseline_16rows": base}
    for name, extraT in (("DM-A", 21), ("DM-B", 6)):
        t2 = dict(ti)
        for k, (e, t) in ti.items():
            if k == "READ" or k.startswith("OPR"):
                kb = "READ" if k == "READ" else ("OPR_logic" if "OPR_logic" in tb else k)
                t2[k] = (e, tb.get(k, tb.get(kb))[1])
        r = ratios(price_all("i21fb_rs", t2), price_all("conv21", tb))
        out[name] = {"added_T_per_column": extraT, "column_T": 219 + extraT,
                     "column_area_increase": extraT / 219, **r}
    return out


def sharing():
    per_bank = 3 + 30 + 8 + 4
    shared = 186
    out = {"per_bank_T": per_bank, "shared_T": shared}
    for a in (2.5, 4.0):
        b2 = 64 * (224 * a + 256 * (CELL["conv21"] + WLT["conv21"] * a / 64))
        for k, n in ((1, 256), (2, 128), (4, 64)):
            rep = k * 64 * (219 * a + n * (CELL["i21fb_rs"] + WLT["i21fb_rs"] * a / 64))
            shr = 64 * (k * per_bank * a + shared * a + k * n * (CELL["i21fb_rs"] + WLT["i21fb_rs"] * a / 64))
            out[f"{k}x{n}_a{a}"] = {"replicated_vs_B2": rep / b2, "shared_vs_B2": shr / b2}
    return out


def capacity_cost():
    """equal capacity with E3 timing and E4 standby. Active energy re-pricing as rootcause22 part4, but the extra
    development ticks come from the E3 MEASURED w_min of the real columns (foundry coupling, guard 149 mV)."""
    e3p = os.path.join(OUT, "e3_rows.json")
    e4p = os.path.join(OUT, "e4_standby.json")
    if not os.path.exists(e4p):
        return {"missing": [e4p]}
    # E3 was stopped before completion (user request): extra development ticks fall back to the stored row-study
    # timing used in rootcause22 (100 ps timing guard): B2 1x256 +6, I+ 1x256 +15, I+ 2x128 +1, I+ 4x64 0
    FALLBACK_TICKS = {"B2_1x256": 6, "I+_1x256": 15, "I+_2x128": 1, "I+_4x64": 0}
    e3 = json.load(open(e3p)) if os.path.exists(e3p) else None
    e4 = json.load(open(e4p))["results"]
    rc = json.load(open(os.path.join(OUT, "rootcause22.json")))["rows"]["cbl"]
    Cbl = lambda n: rc["C_BL_16_fF"] + (n - 16) * rc["c_row_fF"]
    WIN = e3["windows"] if e3 else None
    tabs, full = tables()
    arch_of = {"i21fb_rs": "iplus", "conv21": "b2"}

    def wmin(a, n):
        r = e3["wmin"].get(f"{a}|ss|{n}|foundry|0.7|0.149|quiet,quiet", {}).get("result")
        return r

    def interp_w(a, n):
        ns = sorted(int(k.split("|")[2]) for k in e3["wmin"] if k.startswith(f"{a}|ss|") and "|foundry|0.7|" in k
                    and e3["wmin"][k]["result"] is not None)
        if n in ns:
            return wmin(a, n)
        lo = [x for x in ns if x < n]
        hi = [x for x in ns if x > n]
        if not lo or not hi:
            return None
        lo, hi = max(lo), min(hi)
        a0, a1 = wmin(a, lo), wmin(a, hi)
        return a0 + (a1 - a0) * (n - lo) / (hi - lo) if a0 is not None and a1 is not None else None

    kbl_meas = json.load(open(os.path.join(OUT, "kbl22.json"))) if os.path.exists(os.path.join(OUT, "kbl22.json")) \
        else None

    configs = {"B2_1x256": ("conv21", 1, 256), "I+_1x256": ("i21fb_rs", 1, 256), "I+_2x128": ("i21fb_rs", 2, 128),
               "I+_4x64": ("i21fb_rs", 4, 64)}
    res = {}
    for name, (arch, banks, n) in configs.items():
        a = arch_of[arch]
        if e3:
            w0 = WIN[a]["ss"]
            wm = interp_w(a, n)
            if wm is None:
                res[name] = {"supported": False}
                continue
            ext = max(0, math.ceil(round((wm + 0.1 - w0) / 0.05, 6)))    # 100 ps timing guard
        else:
            wm, ext = None, FALLBACK_TICKS[name]
        # bitline-energy scale of a sense command: swing-aware factors of rootcause22 (C_BL x developed swing at the
        # extended window, 100 ps guard variant), so that a deep bitline that develops a small swing is not charged
        # full-swing energy
        rc_cap = json.load(open(os.path.join(OUT, "rootcause22.json")))["capacity"]["g100"]
        k_bl = rc_cap[name]["k_bitline"]
        k_bl_src = "rootcause22 model (C_BL model x developed swing)"
        if kbl_meas and e3 and f"{a}|{n}|{ext}" in kbl_meas["k_bitline"]:
            # MEASURED: restore energy of the real column (signal runs) scaled by the trajectory swing at the
            # extended window, relative to the 16-row column at its as-built window (run22 / ana22c.kbl)
            k_bl = kbl_meas["k_bitline"][f"{a}|{n}|{ext}"]
            k_bl_src = "measured restore energy x trajectory swing (kbl22.json)"
        k_wr = Cbl(n) / Cbl(16)
        k_dec = math.log2(n) / 4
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
        per = price_all(arch, tab)
        sb = {}
        for corner in ("tt", "ff"):
            r = [x for x in e4 if x["arch"] == a and x["n"] == n and x["corner"] == corner and x["pre_on"]]
            sb[corner] = r[0]["bank_total_uW"] if r else None
        res[name] = {"arch": arch, "banks": banks, "rows": n, "w_min_ns": wm, "extra_ticks_tg100": ext,
                     "k_bitline": k_bl, "k_bitline_source": k_bl_src,
                     "per": per, "bank_standby_uW": sb}
    # energy per workload execution vs duty cycle d (fraction of time the macro executes commands):
    # E = E_active + standby of the (banks - 1) idle banks during the active time + all banks during idle time
    # (the active bank's own leakage during a command is inside the measured command energy)
    duty = [1.0, 0.5, 0.1, 0.01, 0.001]
    curves = {}
    for corner in ("tt", "ff"):
        for d in duty:
            row = {}
            for name, r in res.items():
                if not r.get("per"):
                    continue
                P = r["bank_standby_uW"][corner]
                es = []
                for wn, (e, t) in r["per"].items():
                    t_idle = t * (1 - d) / d
                    es.append((wn, e + (r["banks"] - 1) * P * t + r["banks"] * P * t_idle))   # uW*ns = fJ
                row[name] = dict(es)
            for name in row:
                if name != "B2_1x256" and "B2_1x256" in row:
                    common = [k for k in row[name] if k in row["B2_1x256"]]
                    curves.setdefault(f"{corner}|{d}", {})[name] = st.geometric_mean(
                        [row[name][k] / row["B2_1x256"][k] for k in common])
    # break-even duty cycle (energy geomean = 1) per configuration and corner
    be = {}
    for corner in ("tt", "ff"):
        for name in ("I+_1x256", "I+_2x128", "I+_4x64"):
            if name not in res or not res[name].get("per"):
                continue
            def g(d):
                ri, rb = res[name], res["B2_1x256"]
                Pi, Pb = ri["bank_standby_uW"][corner], rb["bank_standby_uW"][corner]
                common = [k for k in ri["per"] if k in rb["per"]]
                v = []
                for k in common:
                    ei, ti = ri["per"][k]
                    eb, tb = rb["per"][k]
                    v.append((ei + (ri["banks"] - 1) * Pi * ti + ri["banks"] * Pi * ti * (1 - d) / d) /
                             (eb + Pb * tb * (1 - d) / d))
                return st.geometric_mean(v)
            if g(1e-6) < 1:
                be[f"{corner}|{name}"] = {"breakeven_duty": None, "note": "I+ lower energy at every duty cycle"}
                continue
            if g(1.0) >= 1:
                be[f"{corner}|{name}"] = {"breakeven_duty": None, "note": "B2 lower energy at every duty cycle"}
                continue
            lo, hi = 1e-6, 1.0
            for _ in range(60):
                mid = math.sqrt(lo * hi)
                lo, hi = (mid, hi) if g(mid) >= 1 else (lo, mid)
            be[f"{corner}|{name}"] = {"breakeven_duty": hi, "energy_ratio_at_full_duty": g(1.0)}
    summary = {}
    for name, r in res.items():
        if name == "B2_1x256" or not r.get("per"):
            continue
        summary[name] = ratios(r["per"], res["B2_1x256"]["per"])
        summary[name].update({"extra_ticks": r["extra_ticks_tg100"], "w_min_ns": r["w_min_ns"],
                              "k_bitline": r["k_bitline"], "k_bitline_source": r["k_bitline_source"],
                              "bank_standby_uW": r["bank_standby_uW"]})
    summary["B2_1x256"] = {"extra_ticks": res["B2_1x256"].get("extra_ticks_tg100"),
                           "k_bitline": res["B2_1x256"].get("k_bitline"),
                           "w_min_ns": res["B2_1x256"].get("w_min_ns"),
                           "bank_standby_uW": res["B2_1x256"].get("bank_standby_uW")}
    return {"configs": summary, "duty_energy_ratio": curves, "breakeven": be}


def standby_model():
    """per-bank standby P(N) = P_fix + N p_row, fitted to the E4 measured banks (64 / 128 / 256 rows, precharge on);
    every E4 component is either N-independent or exactly proportional to N, so the 16-row bank of the matched
    16 x 64 comparison is the same line evaluated at N = 16 [A from M]."""
    e4 = json.load(open(os.path.join(OUT, "e4_standby.json")))["results"]
    out = {}
    for a in ("iplus", "b2"):
        for c in ("tt", "ff"):
            pts = sorted((x["n"], x["bank_total_uW"]) for x in e4 if x["arch"] == a and x["corner"] == c and x["pre_on"])
            (n0, p0), (n1, p1) = pts[0], pts[-1]
            pr = (p1 - p0) / (n1 - n0)
            fix = p0 - n0 * pr
            resid = max(abs(fix + n * pr - p) for n, p in pts)
            out[f"{a}|{c}"] = {"P_fix_uW": fix, "p_row_uW": pr, "max_fit_residual_uW": resid,
                               "P16_uW": fix + 16 * pr, "P64_uW": fix + 64 * pr}
    return out


def matched64():
    """matched 16 x 64 (one bank each, 64 lanes, measured per-command costs at SS): energy per workload INCLUDING the
    measured standby of the bank during idle time, vs duty cycle d (E = E_active + P_bank t (1 - d) / d; at d = 1 the
    bank's own leakage during a command is inside the measured command energy), and the break-even duty."""
    sm = standby_model()
    tabs, full = tables()
    pi, pb = price_all("i21fb_rs", tabs["i21fb_rs"]), price_all("conv21", tabs["conv21"])
    common = [k for k in pi if k in pb]
    out = {"standby_model": sm, "per_workload_ss_active": {k: {"iplus_fJ": pi[k][0], "iplus_ns": pi[k][1],
                                                              "b2_fJ": pb[k][0], "b2_ns": pb[k][1]} for k in common}}
    curves, be = {}, {}
    for c in ("tt", "ff"):
        Pi, Pb = sm[f"iplus|{c}"]["P16_uW"], sm[f"b2|{c}"]["P16_uW"]

        def g(d):
            return st.geometric_mean([(pi[k][0] + Pi * pi[k][1] * (1 - d) / d) /
                                      (pb[k][0] + Pb * pb[k][1] * (1 - d) / d) for k in common])
        curves[c] = {str(d): g(d) for d in (1.0, 0.5, 0.1, 0.01, 0.001, 1e-4)}
        lim = (Pi * st.geometric_mean([pi[k][1] for k in common])) / (Pb * st.geometric_mean([pb[k][1] for k in common]))
        be[c] = {"P16_iplus_uW": Pi, "P16_b2_uW": Pb, "ratio_at_d_to_0": g(1e-9),
                 "breakeven_duty": None if (g(1.0) < 1) == (g(1e-9) < 1) else "exists",
                 "note": "I+ lower at every duty cycle" if g(1.0) < 1 and g(1e-9) < 1 else
                 ("B2 lower at every duty cycle" if g(1.0) >= 1 and g(1e-9) >= 1 else "crossing")}
        # energy per operation for headline workloads at a few duty cycles (fJ per workload execution, 64 lanes)
        for wn in ("add8", "mul8", "chain_long", "parity16", "gf2_dot8"):
            if wn in common:
                for d in (1.0, 0.1, 0.01):
                    out.setdefault("per_op", {})[f"{c}|{wn}|{d}"] = {
                        "iplus_fJ": pi[wn][0] + Pi * pi[wn][1] * (1 - d) / d,
                        "b2_fJ": pb[wn][0] + Pb * pb[wn][1] * (1 - d) / d}
    out["duty_energy_ratio_geomean"] = curves
    out["breakeven"] = be
    return out


def main():
    out = {"doc": __doc__, "dual_mode": dual_mode(), "sharing": sharing(), "capacity": capacity_cost(),
           "matched64": matched64()}
    json.dump(out, open(os.path.join(OUT, "ana22.json"), "w"), indent=1, default=float)
    print(json.dumps({k: v for k, v in out.items() if k != "doc"}, indent=1, default=lambda x: round(x, 4))[:6000])


if __name__ == "__main__":
    main()
