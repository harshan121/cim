"""Candidate D: asymmetric differential sense amplifier - deterministic characterization.

For each skew (input-pair width ratio), input common mode and PVT point the differential
input D = V(inp) - V(inn) is swept (+/-0.6 V, 10 mV steps) around a fixed common mode;
every test decision is preceded by a conditioning decision of fixed polarity, and the sweep
is run for both conditioning polarities (same method as sa_study.py). The effective
threshold T is where the decision flips (positive T = outp needs D > T). Nominal devices
only; mismatch / Monte Carlo is not run (pre-MC study).

  python3 sa_skew.py   -> results/v2/premc/sa_skew.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, RESULTS, run_eval            # noqa: E402

OUT = os.path.join(RESULTS, "premc")
LIBS = ["compute/boolean_logic.spice", "periphery/sense_amp.spice", "periphery/sense_amp_skew.spice"]
PERIOD, TEVAL = 1.0e-9, 0.5e-9
STEPS = np.round(np.arange(-0.6, 0.6 + 1e-9, 0.01), 4)
COND = 0.8
CFG = {f"N {a}/{b}": ("sense_amp_skew_n", a, b) for a, b in ((1, 1), (1, 1.5), (1, 2), (1, 3), (1, 4))}
CFG.update({f"P {a}/{b}": ("sense_amp_skew_p", a, b) for a, b in ((2, 2), (3, 2), (4, 2), (6, 2), (8, 2))})
CMS = (0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.05)
PVT = (("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125))


def job(cfg, cm, corner, vdd, temp):
    sub, a, b = CFG[cfg]
    seq = []
    for pol in (-1, 1):
        for d in STEPS:
            seq += [pol * COND, d]
    pp, pn = [(0.0, cm + seq[0] / 2)], [(0.0, cm - seq[0] / 2)]
    for k, d in enumerate(seq):
        tk = PERIOD * (k + 0.1)
        pp += [(tk, pp[-1][1]), (tk + 20e-12, min(max(cm + d / 2, -0.1), vdd + 0.1))]
        pn += [(tk, pn[-1][1]), (tk + 20e-12, min(max(cm - d / 2, -0.1), vdd + 0.1))]
    clk = f"PULSE(0 {vdd} {PERIOD / 2} 30p 30p {TEVAL} {PERIOD})"
    body = "\n".join([f"Vdds vdds 0 {vdd}", f"Vclk clk 0 {clk}", f"Vinp inp 0 {S.pwl(pp)}",
                      f"Vinn inn 0 {S.pwl(pn)}",
                      f"XSA inp inn clk outp outn vdds 0 {sub} winp={a}u winn={b}u",
                      "Clp outp 0 3f", "Cln outn 0 3f"])
    return dict(body=body, analysis=f"tran 5p {len(seq) * PERIOD + PERIOD / 2}", vectors=["v(outp)", "v(outn)", "i(Vdds)"],
                tag="skew", corner=corner, temp=temp, libs=LIBS), (cfg, cm, corner, vdd, temp)


def analyse(w, vdd):
    t = w["time"]
    n = len(STEPS)
    res = {}
    for ip, name in enumerate(("cond_neg", "cond_pos")):
        dec, unres = [], 0
        for j in range(n):
            k = ip * 2 * n + 2 * j + 1
            ts = PERIOD * k + PERIOD / 2 + TEVAL - 50e-12
            vp, vn = S.at(t, w["v(outp)"], ts), S.at(t, w["v(outn)"], ts)
            ok = (vp > 0.9 * vdd and vn < 0.1 * vdd) or (vn > 0.9 * vdd and vp < 0.1 * vdd)
            unres += not ok
            dec.append(int(vp > vn))
        zeros = dec.count(0)
        mono = all(not (x == 1 and y == 0) for x, y in zip(dec, dec[1:]))
        thr = float(STEPS[0] - 0.005 + 0.01 * zeros) if 0 < zeros < n else None
        res[name] = {"threshold_mV": None if thr is None else thr * 1e3, "monotonic": mono, "unresolved": unres}
    # resolution delay at threshold +/- 100 mV (from the cond_pos pass)
    thr = res["cond_pos"]["threshold_mV"]
    delays = {}
    if thr is not None:
        for off in (-100, 100):
            j = int(np.argmin(abs(STEPS * 1e3 - (thr + off))))
            k = 2 * n + 2 * j + 1
            tck = PERIOD * k + PERIOD / 2
            node = "v(outp)" if off > 0 else "v(outn)"
            tc = S.cross(t, w[node], vdd / 2, True, after=tck)
            delays[f"{off:+d}mV"] = None if tc is None or tc > tck + TEVAL else (tc - tck) * 1e12
    e = S.energy(t, w["i(Vdds)"], vdd, 0, t[-1]) * 1e15 / (4 * n)
    a, b = res["cond_neg"]["threshold_mV"], res["cond_pos"]["threshold_mV"]
    return {"threshold_mV": None if a is None or b is None else (a + b) / 2,
            "hysteresis_mV": None if a is None or b is None else b - a, "passes": res,
            "delay_ps": delays, "energy_per_decision_fJ": e}


def main():
    jobs = [job(c, cm, k, v, t) for c in CFG for cm in CMS for k, v, t in PVT]
    os.makedirs(OUT, exist_ok=True)
    res = run_eval([j for j, _ in jobs], lambda i, w: analyse(w, jobs[i][1][3]), chunk=32,
                   partial=os.path.join(OUT, "partial_sa_skew.json"))
    out = []
    for (_, (cfg, cm, corner, vdd, temp)), r in zip(jobs, res):
        out.append({"cfg": cfg, "cm_V": cm, "corner": corner, "vdd": vdd, "temp": temp, **r})
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "sa_skew.json"), "w") as f:
        json.dump(out, f, indent=1)
    for cfg in CFG:
        print(cfg)
        for corner, vdd, temp in PVT:
            row = [x for x in out if x["cfg"] == cfg and x["corner"] == corner]
            print("  ", corner, [(x["cm_V"], None if x["threshold_mV"] is None else round(x["threshold_mV"]))
                                  for x in row])


if __name__ == "__main__":
    main()
