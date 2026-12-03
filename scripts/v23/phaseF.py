"""V2.3 Phase F (screening): replica-column wordline termination, evaluated on the measured V2.2 trajectories.

Replica column: m replica cells (storing 0, accessed by every command) on a replica bitline identical to a data
bitline (same N rows, same C). Because the cell current depends on the line voltage only, m cells in parallel
discharge the identical line m times faster:  V_rep(t) = V_1(m t)  (V_1 = the measured single-cell trajectory).
A detector (inverter, switching threshold V_det = f_det VDD) trips at t_det = t_1(V_det) / m, and the WL is
switched off (and SAE fired) after the detector + WL-driver turn-off latency t_off(corner). The data lines then
hold the swing reached at w_eff = t_det + t_off.

Feasible m: earliest(G) <= w_eff <= latest(VCM floor) at EVERY corner (SS / TT / FF), from phaseA.json.
Replica mismatch: the m cells average; the per-cell current spread sigma_I (assumed 5 % here, not measured) shifts
w_eff by sigma_I / sqrt(m) relative.  Idealized: the replica line, detector and the feedback wiring are not simulated.

  python3 scripts/v23/phaseF.py  -> results/v2.3/phaseF.json
"""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(REPO, "results", "v2.3")
# detector + WL turn-off latency (s): WL-driver input -> output 50 % (V2.2 measured, I+ 216 / 141 / 110 ps)
# plus one detector inverter and one gate of the WL enable (estimated 2 x 25 / 18 / 14 ps)
T_OFF = {"ss": 216e-12 + 50e-12, "tt": 141e-12 + 36e-12, "ff": 110e-12 + 28e-12}
F_DET = 0.5
SIGMA_I = 0.05


def main():
    A = json.load(open(os.path.join(OUT, "phaseA.json")))["traj"]
    res = {}
    for n in (16, 32, 64, 128, 192, 256):
        rows = {}
        for corner in ("ss", "tt", "ff"):
            r = A.get(f"iplus|{n}|{corner}|0.7")
            if not r:
                continue
            ws = np.array(r["w_ns"]) * 1e-9
            low = np.array(r["low"])
            vdd = r["vdd"]
            v0 = low[0]
            # time of the single-cell line to fall to V_det (interpolated); None if not reached in the record
            k = np.nonzero(low <= F_DET * vdd)[0]
            t1 = float(np.interp(F_DET * vdd, low[::-1], ws[::-1])) if len(k) else None
            rows[corner] = {"t1_det_ns": None if t1 is None else t1 * 1e9, "earliest": r["earliest_diff_ns"],
                            "latest": r["latest_cm_ns"], "vdd": vdd}
        out = {}
        for m in (2, 3, 4, 6, 8, 12, 16):
            weff, ok = {}, {}
            for corner, x in rows.items():
                if x["t1_det_ns"] is None:
                    weff[corner] = None
                    continue
                w = x["t1_det_ns"] / m + T_OFF[corner] * 1e9
                weff[corner] = round(w, 3)
            for g in ("75", "100", "149"):
                for fl in ("0.45", "0.55", "0.65"):
                    good = True
                    for corner, x in rows.items():
                        e, l_ = x["earliest"][g], x["latest"][fl]
                        if weff[corner] is None or e is None or l_ is None or not (e <= weff[corner] <= l_):
                            good = False
                    ok[f"G{g}|floor{fl}"] = good
            out[m] = {"w_eff_ns": weff, "feasible": ok}
        res[n] = {"corners": rows, "replica": out}
        best = {}
        for g in ("75", "100", "149"):
            for fl in ("0.45", "0.55", "0.65"):
                ms = [m for m in out if out[m]["feasible"][f"G{g}|floor{fl}"]]
                best[f"G{g}|floor{fl}"] = ms
        res[n]["feasible_m"] = best
        print(n, {k: v for k, v in best.items() if v}, {m: out[m]["w_eff_ns"] for m in (4, 8)})
    json.dump({"doc": __doc__, "t_off_s": T_OFF, "f_det": F_DET, "sigma_i_assumed": SIGMA_I, "rows": res},
              open(os.path.join(OUT, "phaseF.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
