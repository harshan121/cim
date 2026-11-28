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
Final Monte Carlo (CIM_LEVEL: quick 50, standard 300, extended 1000 samples per condition) of
the selected sizing at three input common-mode levels, and of V1 (same seeds) at 1.05 V.
Guard band used by the robust criterion: |mean| + 4 sigma at the worst common mode.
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

CMS = (0.85, 0.95, 1.05)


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
    n = {"quick": 50, "standard": 300, "extended": 1000}[LEVEL]
    final = {}
    for name in ("V1", sel) if sel != "V1" else ("V1",):
        final[name] = {}
        for cm in (CMS if name == sel else (1.05,)):     # V1 only at its own reference level
            rs = A.offset_mc(var[name]["params_um"], cm, n, seed0=1001)
            final[name][str(cm)] = {"summary": A.summarize(rs),
                                    "offsets_mV": [None if r["offset_V"] is None else r["offset_V"] * 1e3 for r in rs]}
            print(name, cm, final[name][str(cm)]["summary"])
    fs = final[sel]
    worst = max(CMS, key=lambda cm: abs(fs[str(cm)]["summary"]["mean_mV"]) + 4 * fs[str(cm)]["summary"]["sigma_mV"])
    sw = fs[str(worst)]["summary"]
    guard = abs(sw["mean_mV"]) + 4 * sw["sigma_mV"]
    out = {"level": LEVEL, "variants": table, "selected": sel, "selected_params": {
        "sawin": var[sel]["params_um"]["win"], "salin": var[sel]["params_um"]["lin"],
        "sawl": var[sel]["params_um"]["wl"], "sallat": var[sel]["params_um"]["llat"],
        "sawr": var[sel]["params_um"]["wr"]},
        "final_mc": {k: {cm: v["summary"] for cm, v in d.items()} for k, d in final.items()},
        "final_offsets_mV": {k: {cm: v["offsets_mV"] for cm, v in d.items()} for k, d in final.items()},
        "worst_cm_V": worst, "guard_band_mV": guard,
        "guard_rule": "|mean| + 4 sigma of the input-referred offset at the worst common mode",
        "statistics_note": f"{n} samples per condition: a failure rate below ~{300 / n:.1f} % (95 % confidence) "
                           "is all that zero failures can show; this is not a yield figure",
        "dvref_screen": 0.30}
    print("selected", sel, "guard", guard)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for k in final:
        cmk = str(worst) if str(worst) in final[k] else "1.05"
        o = [x for x in final[k][cmk]["offsets_mV"] if x is not None]
        ax[0].hist(o, bins=30, alpha=.6, label=f"{k} @ {cmk} V: sigma {np.std(o, ddof=1):.1f} mV (n={len(o)})")
    ax[0].set_xlabel("input-referred offset (mV)"); ax[0].legend(fontsize=8)
    ks = list(table)
    ax[1].bar(ks, [table[k]["sigma_mV"] for k in ks], color=["tab:green" if k == sel else "tab:gray" for k in ks])
    ax[1].set_ylabel("offset sigma (mV), study MC"); ax[1].set_title("sizing variants (green = selected)")
    fig.tight_layout(); fig.savefig(os.path.join(plots(), "sa_offset_v2.png"), dpi=120)
    save("sa_selection.json", out)
    return out


if __name__ == "__main__":
    main()
