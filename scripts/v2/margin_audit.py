"""Audit of the high-side sensing guard (deterministic, no Monte Carlo).

guard_high (macro_tb) = V(expected-high bitline) - V(local reference node vref<c>) at the 50 %
crossing of SAE. In most A runs it exceeds the nominal VDD - Vref. This decomposes it from the
waveforms of the characterization program:

  guard_high = (V_line - VDD)              bitline above the precharge level
             + (Vref_nom - V_vref_local)   local reference below its nominal value
             + (VDD - Vref_nom)            nominal difference
each evaluated at t_SAE, and 100 ps before t_SAE (before the SA starts regenerating), so that
precharge coupling / overshoot, reference droop and SA kickback are separated.

  python3 margin_audit.py A|I   -> results/v2/premc/margin_audit_<arch>.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, RESULTS, run_eval           # noqa: E402
import arraygen as G                               # noqa: E402
import macro_tb as M                               # noqa: E402
import char_v2 as C                                # noqa: E402

OUT = os.path.join(RESULTS, "premc")
POINTS = [("sf", 1.32, -40), ("ff", 1.08, 125), ("tt", 1.2, 27)]


def opts(arch, c, v, t):
    if arch == "A":
        return G.Opts(corner=c, vdd=v, temp=t, vwl=round(0.75 * v, 4), vref=round(0.70 * v, 4), t_dev=40,
                      wl_wp=3.0, wl_wn=1.5)
    return G.Opts(corner=c, vdd=v, temp=t, vwl=v, vref=round(0.70 * v, 4), t_dev=26, t_sa=28, wl_wp=3.0,
                  wl_wn=1.5, split_wl=True, col_variant="r")


def reduce(w, info, meta):
    o = info["o"] if "o" in info else meta["o"]
    t = w["time"]
    vdd, vnom = o.vdd, o.vref
    rows = []
    for cw in M.command_windows(info):
        if cw["sae_on"] is None:
            continue
        tsae = S.cross(t, w["v(sae)"], vdd / 2, True, after=cw["sae_on"] * o.tick - 0.1e-9)
        tpre = (cw["pre_on"] or cw["start"]) * o.tick
        for c in range(info["cols"]):
            vr = w[f"v(vref{c})"]
            for line in ("bl", "blb"):
                x = w[f"v({line}{c})"]
                v_s, r_s = S.at(t, x, tsae), S.at(t, vr, tsae)
                if v_s - r_s < 0.15:                      # only expected-high lines
                    continue
                v_e, r_e = S.at(t, x, tsae - 0.1e-9), S.at(t, vr, tsae - 0.1e-9)
                win = S.window(t, x, tpre, tsae)
                rwin = S.window(t, vr, tpre, tsae + 0.3e-9)
                rows.append({"cmd": cw["start"], "col": c, "line": line,
                             "guard_at_sae_mV": round((v_s - r_s) * 1e3, 1),
                             "line_minus_vdd_at_sae_mV": round((v_s - vdd) * 1e3, 1),
                             "vref_droop_at_sae_mV": round((vnom - r_s) * 1e3, 1),
                             "guard_100ps_before_mV": round((v_e - r_e) * 1e3, 1),
                             "line_minus_vdd_100ps_before_mV": round((v_e - vdd) * 1e3, 1),
                             "vref_droop_100ps_before_mV": round((vnom - r_e) * 1e3, 1),
                             "line_max_minus_vdd_mV": round((float(np.max(win)) - vdd) * 1e3, 1),
                             "vref_local_min_mV_below_nom": round((vnom - float(np.min(rwin))) * 1e3, 1)})
    rows.sort(key=lambda r: -r["guard_at_sae_mV"])
    return {"corner": o.corner, "vdd": vdd, "temp": o.temp, "vref_nom": vnom,
            "nominal_vdd_minus_vref_mV": round((vdd - vnom) * 1e3, 1), "n_lines": len(rows),
            "over_nominal": sum(r["guard_at_sae_mV"] > (vdd - vnom) * 1e3 for r in rows),
            "top": rows[:8], "min_guard": rows[-3:]}


def main():
    arch = sys.argv[1]
    jobs, metas = [], []
    for c, v, t in POINTS:
        o = opts(arch, c, v, t)
        j, info = C.point_job(o, pattern="q0", tag="audit")
        jobs.append((j, info))
        metas.append({"o": o})
    res = run_eval([j for j, _ in jobs], lambda i, w: reduce(w, jobs[i][1], metas[i]), chunk=1,
                   partial=os.path.join(OUT, f"partial_margin_audit_{arch}.json"))
    with open(os.path.join(OUT, f"margin_audit_{arch}.json"), "w") as f:
        json.dump(res, f, indent=1)
    for r in res:
        print(r["corner"], r["vdd"], r["temp"], r["nominal_vdd_minus_vref_mV"], r["over_nominal"], "/", r["n_lines"])
        for x in r["top"][:3]:
            print("   ", x)


if __name__ == "__main__":
    main()
