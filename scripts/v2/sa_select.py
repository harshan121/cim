"""Select the V2 sense-amplifier sizing and run its final offset Monte Carlo.

Rule (applied to results/v2/sa_study.json, no manual choice):
  1. discard variants with any hysteresis > one sweep step, non-monotonic sweep,
     out-of-range sample, unresolved decision more than 5 mV from the sample's trip point,
     unresolved decisions near the trip point above 0.1 % of all decisions, or delay at
     +/-20 mV above 250 ps. (The first version rejected any unresolved decision; every
     variant had some, all adjacent to the trip point, so the rule was made to separate
     expected near-trip metastability from defects - recorded in docs/v2_architecture.md.)
  2. among the rest take the lowest offset sigma; if two are within 10 %, take the
     smaller gate area
Final characterization of the selected sizing (CIM_LEVEL quick | standard | extended):
  offset Monte Carlo vs input common mode 0.60 ... 1.05 V (30 | 150 | 500 samples, tt 1.2 V 27 C);
  offset at SS 1.08 V and FF 1.32 V, -40 / 125 C, common mode 0.55 and 0.80 x VDD (20 | 80 | 300);
  resolution time vs input (2 ... 100 mV) and kickback at the same conditions (nominal devices).
Guard band: |mean| + 4 sigma, worst over all of these conditions.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import LEVEL, save, load, plots       # noqa: E402
import sa_study as A                              # noqa: E402

CMS = (0.60, 0.75, 0.90, 1.05)                       # input common mode (V), tt / 1.2 V / 27 C
PVT = (("ss", 1.08, -40), ("ss", 1.08, 125), ("ff", 1.32, -40), ("ff", 1.32, 125))
CM_FRAC = (0.55, 0.80)                                 # common mode / VDD at the PVT extremes
DVS = (-0.1, -0.05, -0.02, -0.01, -0.005, -0.002, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1)


def eligible(v):
    o, d = v["offset"], v["dynamics"]["delay_ps"]
    reasons = []
    if o["out_of_range"]:
        reasons.append(f"{o['out_of_range']} samples outside +/-{o['range_mV']:.0f} mV")
    if o["samples_with_nonmonotonic"]:
        reasons.append(f"{o['samples_with_nonmonotonic']} non-monotonic sweeps")
    if o["unresolved_far_from_trip"]:
        reasons.append(f"{o['unresolved_far_from_trip']} unresolved decisions > 5 mV from the trip point")
    if o["unresolved_decisions"] > 0.001 * o["decisions"]:
        reasons.append(f"{o['unresolved_decisions']} unresolved decisions (> 0.1 % of {o['decisions']}; slow near trip)")
    if (o["hysteresis_max_abs_mV"] or 0) > o["step_mV"] + 1e-9:
        reasons.append(f"hysteresis {o['hysteresis_max_abs_mV']:.1f} mV")
    slow = max(d["+20mV"] or 1e9, d["-20mV"] or 1e9)
    if slow > 250:
        reasons.append(f"delay {slow:.0f} ps at 20 mV")
    return reasons


def main():
    st = load("sa_study.json")
    var = st["variants"]
    table = {}
    for k, v in var.items():
        table[k] = {"sigma_mV": v["offset"]["sigma_mV"], "mean_mV": v["offset"]["mean_mV"],
                    "max_abs_mV": v["offset"]["max_abs_mV"], "out_of_range": v["offset"]["out_of_range"],
                    "hysteresis_max_abs_mV": v["offset"]["hysteresis_max_abs_mV"],
                    "nonmonotonic_samples": v["offset"]["samples_with_nonmonotonic"],
                    "unresolved_decisions": v["offset"]["unresolved_decisions"],
                    "unresolved_far_from_trip": v["offset"]["unresolved_far_from_trip"],
                    "delay_20mV_ps": max(v["dynamics"]["delay_ps"]["+20mV"], v["dynamics"]["delay_ps"]["-20mV"]),
                    "energy_fJ": v["dynamics"]["energy_fJ"]["+20mV"],
                    "kickback_20fF_mV": v["dynamics"]["kickback_20fF_mV"],
                    "gate_area_um2": v["gate_area_um2"], "rejected_because": eligible(v)}
    ok = [k for k in table if not table[k]["rejected_because"]]
    if not ok:
        raise SystemExit("no sense-amplifier variant meets the selection rule")
    best = min(ok, key=lambda k: table[k]["sigma_mV"])
    close = [k for k in ok if table[k]["sigma_mV"] <= 1.1 * table[best]["sigma_mV"]]
    sel = min(close, key=lambda k: table[k]["gate_area_um2"])
    n = {"quick": 30, "standard": 150, "extended": 500}[LEVEL]
    n_pvt = {"quick": 20, "standard": 80, "extended": 300}[LEVEL]
    P = var[sel]["params_um"]
    # 1. offset vs input common mode (tt, 1.2 V, 27 C)
    final = {sel: {}}
    for cm in CMS:
        rs = A.offset_mc(P, cm, n, seed0=1001)
        final[sel][str(cm)] = {"summary": A.summarize(rs),
                               "offsets_mV": [None if r["offset_V"] is None else r["offset_V"] * 1e3 for r in rs]}
        print(sel, cm, final[sel][str(cm)]["summary"], flush=True)
    # 2. offset at PVT extremes, common mode as a fraction of VDD
    pvt = []
    for corner, vdd, temp in PVT:
        for frac in CM_FRAC:
            rs = A.offset_mc(P, round(frac * vdd, 4), n_pvt, seed0=3001, vdd=vdd, corner=corner, temp=temp)
            sm = A.summarize(rs)
            pvt.append({"corner": corner, "vdd": vdd, "temp": temp, "cm_V": round(frac * vdd, 4),
                        "cm_over_vdd": frac, "summary": sm,
                        "guard_mV": abs(sm["mean_mV"]) + 4 * sm["sigma_mV"] if sm["sigma_mV"] else None})
            print(corner, vdd, temp, frac, sm, flush=True)
    # 3. resolution time vs input, kickback (nominal devices)
    dyn = []
    for corner, vdd, temp in (("tt", 1.2, 27),) + PVT:
        for frac in CM_FRAC:
            d = A.dynamics(P, round(frac * vdd, 4), vdd=vdd, corner=corner, temp=temp, dvs=DVS)
            dyn.append({"corner": corner, "vdd": vdd, "temp": temp, "cm_over_vdd": frac, **d})
            print("dyn", corner, vdd, temp, frac, d["delay_ps"], round(d["kickback_20fF_mV"], 1), flush=True)
    fs = final[sel]
    per_cm = {cm: abs(fs[str(cm)]["summary"]["mean_mV"]) + 4 * fs[str(cm)]["summary"]["sigma_mV"] for cm in CMS}
    worst = max(per_cm, key=per_cm.get)
    guard_pvt = max(x["guard_mV"] for x in pvt if x["guard_mV"] is not None)
    guard = max(per_cm[worst], guard_pvt)
    out = {"level": LEVEL, "variants": table, "selected": sel, "selected_params": {
        "sawin": P["win"], "salin": P["lin"], "sawl": P["wl"], "sallat": P["llat"], "sawr": P["wr"]},
        "final_mc": {sel: {cm: v["summary"] for cm, v in fs.items()}},
        "final_offsets_mV": {sel: {cm: v["offsets_mV"] for cm, v in fs.items()}},
        "guard_by_cm_mV": {str(k): v for k, v in per_cm.items()},
        "pvt_offset": pvt, "dynamics": dyn,
        "worst_cm_V": worst, "guard_band_mV": guard,
        "guard_rule": "|mean| + 4 sigma of the input-referred offset, worst over the common-mode sweep "
                      "(tt) and the PVT/common-mode matrix",
        "statistics_note": f"{n} (common-mode sweep) / {n_pvt} (PVT) samples per condition; 4 sigma is "
                           "extrapolated from the sample sigma - not a measured tail, not a yield figure",
        "dvref_screen": 0.30}
    print("selected", sel, "guard", guard)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for cm in CMS:
        o = [x for x in fs[str(cm)]["offsets_mV"] if x is not None]
        ax[0].hist(o, bins=30, alpha=.45, label=f"{sel} @ {cm} V: sigma {np.std(o, ddof=1):.1f} mV (n={len(o)})")
    ax[0].set_xlabel("input-referred offset (mV)"); ax[0].legend(fontsize=8)
    ks = list(table)
    ax[1].bar(ks, [table[k]["sigma_mV"] for k in ks], color=["tab:green" if k == sel else "tab:gray" for k in ks])
    ax[1].set_ylabel("offset sigma (mV), study MC"); ax[1].set_title("sizing variants (green = selected)")
    fig.tight_layout(); fig.savefig(os.path.join(plots(), "sa_offset_v2.png"), dpi=120)
    save("sa_selection.json", out)
    return out


if __name__ == "__main__":
    main()
