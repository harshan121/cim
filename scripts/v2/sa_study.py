"""V2 sense-amplifier investigation (make spice-characterize, stage "sa").

1. Mismatch check: the PDK mismatch models are active, independent seeds give
   different devices, the same seed reproduces, and sigma(Vt) matches the PDK
   Pelgrom coefficient.
2. Offset measurement with history control. Every test decision is preceded by a
   large-signal conditioning decision of fixed polarity, and the input sweep is run
   twice (conditioning negative, then positive). This separates static offset from
   hysteresis (memory of the previous decision), which the V1 staircase could not.
   All decisions are kept: a decision is "unresolved" when neither output has
   reached 90 % / 10 % of VDD at the sampling instant; a sweep is "non-monotonic"
   when a 1 is followed by a 0 at a larger input.
3. Bounded sizing comparison (offset, hysteresis, delay, energy, kickback).
4. Final Monte Carlo for the selected sizing at the reference levels used.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, LEVEL, run_many, save, plots   # noqa: E402

VDD = 1.2
PERIOD, TEVAL = 1.0e-9, 0.5e-9
STEP = 2.5e-3
SPAN = 0.150
COND = 0.30

# name -> sense_amp parameters (V1 = original sizing)
VARIANTS = {
    "V1":      dict(win=1.0, lin=0.13, wl=0.5, llat=0.13, wr=0.3),
    "L2":      dict(win=2.0, lin=0.26, wl=0.5, llat=0.13, wr=0.3),
    "L2R":     dict(win=2.0, lin=0.26, wl=0.5, llat=0.13, wr=0.6),
    "L2LR":    dict(win=2.0, lin=0.26, wl=1.0, llat=0.26, wr=0.6),
    "W4L2LR":  dict(win=4.0, lin=0.26, wl=1.0, llat=0.26, wr=1.0),
}


def sa_inst(p, inp="inp", inn="inn", clk="clk", outp="outp", outn="outn", vdd="vdds"):
    pr = " ".join(f"{k}={v}u" for k, v in p.items())
    return f"XSA {inp} {inn} {clk} {outp} {outn} {vdd} 0 sense_amp {pr}"


def clock(n, vdd=VDD):
    return f"PULSE(0 {vdd} {PERIOD/2} 30p 30p {TEVAL} {PERIOD})", n * PERIOD + PERIOD / 2


# ---- 1. mismatch check ----------------------------------------------------------
def mismatch_check(n_dev=20, seeds=(1, 2, 3, 4, 5, 6, 7, 8, 9, 10)):
    """Diode-connected devices at 10 uA: sigma(Vgs) ~ sigma(Vt)."""
    lines = ["Vdd vdd 0 1.2"]
    vec = []
    for k in range(n_dev):
        lines += [f"In{k} vdd dn{k} 10u", f"XN{k} dn{k} dn{k} 0 0 sg13_lv_nmos w=1u l=0.13u mm_ok={{mmg}}",
                  f"Ip{k} dp{k} 0 10u", f"XP{k} dp{k} dp{k} vdd vdd sg13_lv_pmos w=1u l=0.13u mm_ok={{mmg}}"]
        vec += [f"v(dn{k})", f"v(dp{k})"]
    body = "\n".join(lines)
    jobs = [dict(body=body, analysis="dc Vdd 1.2 1.2 0.1", vectors=vec, tag="mmchk",
                 mismatch=True, seed=s) for s in list(seeds) + [seeds[0]]]
    jobs.append(dict(body=body, analysis="dc Vdd 1.2 1.2 0.1", vectors=vec, tag="mmchk"))
    res = run_many(jobs)
    vn = np.array([[r[f"v(dn{k})"][0] for k in range(n_dev)] for r in res[:-2]])
    vp = np.array([[1.2 - r[f"v(dp{k})"][0] for k in range(n_dev)] for r in res[:-2]])
    rep_n = np.array([res[-2][f"v(dn{k})"][0] for k in range(n_dev)])
    nom = res[-1]
    nom_n = float(nom["v(dn0)"][0])
    a_vt_n, a_vt_p = 3.9e-3, 2.2e-3         # PDK delvto_mm (V*um)
    return {
        "devices_per_seed": n_dev, "seeds": list(seeds),
        "nmos_vgs_nominal_V": nom_n,
        "nmos_sigma_vgs_mV": float(vn.std() * 1e3), "pmos_sigma_vsg_mV": float(vp.std() * 1e3),
        "nmos_pelgrom_sigma_vt_mV": a_vt_n / np.sqrt(0.13) * 1e3,
        "pmos_pelgrom_sigma_vt_mV": a_vt_p / np.sqrt(0.13) * 1e3,
        "nominal_devices_identical": bool(np.ptp([nom[f"v(dn{k})"][0] for k in range(n_dev)]) < 1e-9),
        "instances_differ_within_seed": bool(np.min(np.ptp(vn, axis=1)) > 1e-4),
        "seeds_differ": bool(np.min(np.abs(vn[0] - vn[1])) > 0 and np.max(np.abs(vn[0] - vn[1])) > 1e-4),
        "same_seed_reproduces": bool(np.max(np.abs(rep_n - vn[0])) < 1e-9),
        "note": "sigma(Vgs) of diode-connected W/L=1/0.13 um devices at 10 uA; includes the "
                "dl/dw and mobility mismatch terms, so it can exceed the delvto-only Pelgrom value",
    }


# ---- 2. offset with history control -------------------------------------------
STEPS = np.round(np.arange(-SPAN, SPAN + 1e-9, STEP), 6)


def offset_job(p, vref, seed, tag="sa_off", vdd=VDD, corner="tt", temp=27):
    seq = []
    for pol in (-1, +1):
        for dv in STEPS:
            seq += [pol * COND, dv]
    c, tstop = clock(len(seq), vdd)
    pts = [(0.0, vref + seq[0])]
    for k, dv in enumerate(seq):
        tk = PERIOD * (k + 0.1)
        pts += [(tk, pts[-1][1]), (tk + 20e-12, vref + dv)]
    body = "\n".join([f"Vdds vdds 0 {vdd}", f"Vclk clk 0 {c}", f"Vinp inp 0 {S.pwl(pts)}",
                      f"Vinn inn 0 {vref}", sa_inst(p), "Clp outp 0 3f", "Cln outn 0 3f"])
    return dict(body=body, analysis=f"tran 5p {tstop}", vectors=["v(outp)", "v(outn)"], tag=tag,
                mismatch=seed is not None, seed=seed, corner=corner, temp=temp)


def analyse_offset(w, vdd=VDD):
    t = w["time"]
    n = len(STEPS)
    out = {"passes": {}}
    for ip, name in enumerate(("cond_neg", "cond_pos")):
        dec, unres, bad = [], 0, []
        for j in range(n):
            k = ip * 2 * n + 2 * j + 1                     # test decision index
            ts = PERIOD * k + PERIOD / 2 + TEVAL - 50e-12
            vp, vn = S.at(t, w["v(outp)"], ts), S.at(t, w["v(outn)"], ts)
            ok = (vp > 0.9 * vdd and vn < 0.1 * vdd) or (vn > 0.9 * vdd and vp < 0.1 * vdd)
            unres += not ok
            if not ok:
                bad.append(j)
            dec.append(int(vp > vn))
        nonmono = sum(1 for a, b in zip(dec, dec[1:]) if a == 1 and b == 0)
        zeros = dec.count(0)
        in_range = 0 < zeros < n
        off = float(STEPS[0] - STEP / 2 + STEP * zeros) if in_range else None
        # unresolved decisions more than 2 steps (5 mV) from this sample's trip point: a
        # slow resolution right at the trip point is expected (metastability); far from it
        # it is a defect
        far = sum(1 for j in bad if off is None or abs(STEPS[j] - off) > 2 * STEP + 1e-9)
        out["passes"][name] = {"offset_V": off, "nonmonotonic": nonmono, "unresolved": unres,
                               "unresolved_far": far, "in_range": in_range}
    a, b = out["passes"]["cond_neg"], out["passes"]["cond_pos"]
    out["offset_V"] = None if a["offset_V"] is None or b["offset_V"] is None else \
        (a["offset_V"] + b["offset_V"]) / 2
    out["hysteresis_V"] = None if out["offset_V"] is None else b["offset_V"] - a["offset_V"]
    out["nonmonotonic"] = a["nonmonotonic"] + b["nonmonotonic"]
    out["unresolved"] = a["unresolved"] + b["unresolved"]
    out["unresolved_far"] = a["unresolved_far"] + b["unresolved_far"]
    return out


def offset_mc(p, vref, n, seed0=1, vdd=VDD, corner="tt", temp=27):
    res = run_many([offset_job(p, vref, s, vdd=vdd, corner=corner, temp=temp) for s in range(seed0, seed0 + n)])
    return [analyse_offset(w, vdd) for w in res]


def summarize(rs):
    offs = [r["offset_V"] for r in rs if r["offset_V"] is not None]
    hyst = [r["hysteresis_V"] for r in rs if r["hysteresis_V"] is not None]
    o = np.array(offs)
    return {"samples": len(rs), "in_range": len(offs), "out_of_range": len(rs) - len(offs),
            "mean_mV": float(o.mean() * 1e3) if len(o) else None,
            "sigma_mV": float(o.std(ddof=1) * 1e3) if len(o) > 1 else None,
            "max_abs_mV": float(np.abs(o).max() * 1e3) if len(o) else None,
            "p_le_mV": {str(k): float(np.mean(np.abs(o) <= k * 1e-3)) for k in (30, 50, 75, 100)},
            "hysteresis_max_abs_mV": float(np.abs(hyst).max() * 1e3) if hyst else None,
            "samples_with_nonmonotonic": sum(r["nonmonotonic"] > 0 for r in rs),
            "unresolved_decisions": sum(r["unresolved"] for r in rs),
            "unresolved_far_from_trip": sum(r["unresolved_far"] for r in rs),
            "decisions": len(rs) * 2 * len(STEPS),
            "range_mV": SPAN * 1e3, "step_mV": STEP * 1e3}


# ---- 3. delay / energy / kickback ----------------------------------------------
def dynamics(p, vref, vdd=VDD, corner="tt", temp=27, dvs=(-0.1, -0.02, -0.005, 0.005, 0.02, 0.1)):
    jobs = []
    for dv in dvs:
        c, tstop = clock(2, vdd)
        body = "\n".join([f"Vdds vdds 0 {vdd}", f"Vclk clk 0 {c}", f"Vinp inp 0 {vref + dv}",
                          f"Vinn inn 0 {vref}", sa_inst(p), "Clp outp 0 3f", "Cln outn 0 3f"])
        jobs.append(dict(body=body, analysis=f"tran 2p {tstop}",
                         vectors=["v(clk)", "v(outp)", "v(outn)", "i(Vdds)"], tag="sa_dyn", corner=corner, temp=temp))
    c, tstop = clock(2, vdd)
    kb = "\n".join([f"Vdds vdds 0 {vdd}", f"Vclk clk 0 {c}", f"Vinn inn 0 {vref}",
                    f"Vpre pre 0 PWL(0 0 {PERIOD*1.2} 0 {PERIOD*1.2+30e-12} {vdd})",
                    "XPS bl pre vdds vdds sg13_lv_pmos w=0.6u l=0.13u mm_ok=0", "Cbl bl 0 20f",
                    sa_inst(p, inp="bl"), "Clp outp 0 3f", "Cln outn 0 3f"])
    jobs.append(dict(body=kb, analysis=f"tran 2p {tstop}", vectors=["v(bl)", "v(clk)"], tag="sa_kb", corner=corner, temp=temp))
    res = run_many(jobs)
    out = {"delay_ps": {}, "energy_fJ": {}}
    for dv, w in zip(dvs, res[:-1]):
        t = w["time"]
        t_ck = S.cross(t, w["v(clk)"], vdd / 2, True, after=PERIOD)
        node = "v(outp)" if dv > 0 else "v(outn)"
        t_o = S.cross(t, w[node], vdd / 2, True, after=t_ck)
        out["delay_ps"][f"{dv*1e3:+g}mV"] = None if t_o is None else (t_o - t_ck) * 1e12
        out["energy_fJ"][f"{dv*1e3:+g}mV"] = S.energy(t, w["i(Vdds)"], vdd, PERIOD, 2 * PERIOD) * 1e15
    w = res[-1]
    t = w["time"]
    t_ck = S.cross(t, w["v(clk)"], vdd / 2, True, after=1.3 * PERIOD)
    before = S.at(t, w["v(bl)"], t_ck - 20e-12)
    seg = S.window(t, w["v(bl)"], t_ck, t_ck + TEVAL)
    out["kickback_20fF_mV"] = float(np.max(np.abs(seg - before)) * 1e3)
    out["bl_shift_after_eval_mV"] = (S.at(t, w["v(bl)"], t_ck + TEVAL - 20e-12) - before) * 1e3
    return out


def gate_area(p):
    """Total drawn gate area (um^2) of the SA core, a proxy for its layout cost."""
    return (2 * p["win"] * p["lin"] + 2 * p["win"] * 0.13 + 4 * p["wl"] * p["llat"]
            + 4 * p["wr"] * 0.13)


def main():
    plots()
    n_var = {"quick": 30, "standard": 100, "extended": 200}[LEVEL]
    n_fin = {"quick": 50, "standard": 500, "extended": 1000}[LEVEL]
    out = {"level": LEVEL, "mismatch_check": mismatch_check()}
    print("mismatch check:", out["mismatch_check"])
    vref_study = 1.05
    out["variants"] = {}
    for name, p in VARIANTS.items():
        rs = offset_mc(p, vref_study, n_var)
        out["variants"][name] = {"params_um": p, "vref": vref_study, "offset": summarize(rs),
                                 "dynamics": dynamics(p, vref_study), "gate_area_um2": gate_area(p),
                                 "offsets_mV": [None if r["offset_V"] is None else r["offset_V"] * 1e3
                                                for r in rs]}
        print(name, out["variants"][name]["offset"], out["variants"][name]["dynamics"])
    save("sa_study.json", out)
    return out


if __name__ == "__main__":
    main()
