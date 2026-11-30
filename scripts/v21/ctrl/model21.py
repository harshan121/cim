"""Phase E: analytical control-distribution / completion model, calibrated on transistor-level data.

  python3 scripts/v21/ctrl/model21.py   -> results/v2.1/ctrl/model21.json (+ printed tables)

Inputs (all measured, no free physical constants):
  char21_<pvt>.json : inverter FO-f delay table (sizes 1/2/4/8 x, fanout 1..16), pin capacitances, dff clock pin,
                      RES net load, register clk->valid at the actual RES load
  scal21_existing_g16_<pvt>.json : reduced-circuit tree delays for N = 16..256 (calibration set)
Model: per-stage delay d = tp_k(h) (linear interpolation of the measured FO-h table of the driving inverter size k)
       + Elmore (0.69 * sum R * C_downstream) of the trunk and local wire segments. One multiplicative calibration
       factor per corner is fitted on the existing-tree data. The fit error is reported for every point, and the
       variants not used in the fit (G8, G32, LE, hier3) are predicted and later compared with simulation.
Completion / dependency (local transfer RES <- CAR; current schedule: launch 2 ticks before the window end):
  L(N)            = tree(N) + clk->valid(RES load, worst edge)
  completion slack vs the harness check (window end + 10 ticks) = (12 ticks - edge/2) - L(N)
  dependency slack to the earliest RES consumer (writeback data at the write drivers; measured on the 16x64 SS
  array: first bitline drive 1.25 ns after the previous window end) = (1.25 ns + 2 ticks) - L(N) - t_wdata
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import macro21 as M          # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
R = os.path.join(REPO, "results", "v2.1", "ctrl")
PVT = {"ss": "ss_1.08_-40", "tt": "tt_1.2_27"}
NS = (4, 8, 16, 32, 64, 128, 256, 512, 1024)
TICK = 50e-12


def load(pvt):
    ch = json.load(open(os.path.join(R, f"char21_{pvt}.json")))
    grid = ch["inverter_grid"]
    pins = ch["pin_caps"]
    cin = {k: (pins[f"inv_{k}x.a"]["C_rise_fF"] + pins[f"inv_{k}x.a"]["C_fall_fF"]) / 2 * 1e-15 for k in (1, 2, 4, 8)}
    cck = np.mean([pins[p][e] for p in ("dff.ck(d=0)", "dff.ck(d=1)") for e in ("C_rise_fF", "C_fall_fF")]) * 1e-15
    reg = ch["register_clk_q"]["actual RES load"]
    reg_valid = max(reg["0->1"]["clk_to_valid_ps"], reg["1->0"]["clk_to_valid_ps"]) * 1e-12
    tp = {}
    for k in (1, 2, 4, 8):
        fs = [1, 2, 4, 8, 16]
        tp[k] = (fs, [grid[f"k{k}f{f}"]["tp_avg_ps"] * 1e-12 for f in fs])
    return {"cin": cin, "cck": cck, "tp": tp, "reg_valid": reg_valid}


def d_stage(P, k, c_load):
    """delay of inverter size k (1x = 0.3/0.6 um; any real k by nearest table) driving c_load."""
    kk = min((1, 2, 4, 8), key=lambda x: abs(math.log(max(k, 0.5) / x)))
    h = c_load / (P["cin"][1] * k)
    fs, d = P["tp"][kk]
    if h <= fs[-1]:
        return float(np.interp(h, fs, d))
    slope = (d[-1] - d[-2]) / (fs[-1] - fs[-2])
    return d[-1] + slope * (h - fs[-1])


def tree_delay(P, N, G, glob=(4, 8), loc=(4, 8), wr=1.0, wc=1.0, hier=False):
    """existing topology: global chain -> trunk taps (every G cols) -> local chain -> G clock pins.
    glob / loc: inverter sizes in units of 1x (cbuf 2.4 = (4, 8))."""
    ng = math.ceil(N / G)
    seg = G * M.COL_PITCH_UM
    Rs, Cs = M.WIRE_R_PER_UM * seg * wr, M.WIRE_C_PER_UM * seg * wc * 1.0
    cin_loc = P["cin"][1] * loc[0]
    c_group = min(G, N) * P["cck"] + Cs
    d = 0.0
    # global chain
    for a, b in zip(glob[:-1], glob[1:]):
        d += d_stage(P, a, P["cin"][1] * b)
    if hier and ng > 4:
        nb = math.ceil(ng / 4)
        c_trunk = nb * P["cin"][1] * 4 + (nb - 1) * 4 * Cs
        d += d_stage(P, glob[-1], c_trunk)
        d += 0.69 * sum(4 * Rs * (nb - j) * (4 * Cs + P["cin"][1] * 4) for j in range(1, nb))
        d += d_stage(P, 4, P["cin"][1] * 8)                      # branch cbuf
        c_sub = 4 * cin_loc + 3 * Cs
        d += d_stage(P, 8, c_sub)
        d += 0.69 * sum(Rs * (4 - j) * (Cs + cin_loc) for j in range(1, 4))
    else:
        c_trunk = ng * cin_loc + (ng - 1) * Cs
        d += d_stage(P, glob[-1], c_trunk)
        d += 0.69 * sum(Rs * (ng - j) * (Cs + cin_loc) for j in range(1, ng))
    for a, b in zip(loc[:-1], loc[1:]):
        d += d_stage(P, a, P["cin"][1] * b)
    d += d_stage(P, loc[-1], c_group)
    d += 0.69 * (Rs / 2) * c_group
    return d


def le_global(P, N, G, wr=1.0, wc=1.0, f_target=4.0):
    """global chain sized by logical effort for the trunk load (root input fixed = 4x, i.e. cbuf 2.4 input);
    even stage count (non-inverting), local chain unchanged."""
    ng = math.ceil(N / G)
    seg = G * M.COL_PITCH_UM
    c_trunk = ng * P["cin"][1] * 4 + (ng - 1) * M.WIRE_C_PER_UM * seg * wc
    F = c_trunk / (P["cin"][1] * 4)
    n = max(2, 2 * round(math.log(max(F, 1.0)) / math.log(f_target) / 2))
    f = F ** (1.0 / n)
    sizes = tuple(4 * f ** k for k in range(n))
    return sizes


def main():
    out = {"calibration": {}, "predictions": {}, "completion": {}}
    for corner, pvt in PVT.items():
        P = load(pvt)
        meas = json.load(open(os.path.join(R, f"scal21_existing_g16_{pvt}.json")))["N"]
        raw = {int(n): tree_delay(P, int(n), 16) for n in meas}
        ms = {int(n): meas[n]["delay_max_ps"] * 1e-12 for n in meas}
        kappa = float(np.mean([ms[n] / raw[n] for n in ms]))          # one factor per corner
        cal = {n: {"measured_ps": ms[n] * 1e12, "raw_model_ps": raw[n] * 1e12, "calibrated_ps": kappa * raw[n] * 1e12,
                   "error_pct": 100 * (kappa * raw[n] - ms[n]) / ms[n]} for n in sorted(ms)}
        out["calibration"][corner] = {"kappa": kappa, "points": cal, "reg_valid_ps": P["reg_valid"] * 1e12,
                                      "cin_1x_fF": P["cin"][1] * 1e15, "c_ck_fF": P["cck"] * 1e15}
        pred = {}
        for name, kw in (("existing_g8", dict(G=8)), ("existing_g16", dict(G=16)), ("existing_g32", dict(G=32)),
                         ("existing_g64", dict(G=64)), ("hier3_g16", dict(G=16, hier=True)),
                         ("existing_g16_wire3x1.5", dict(G=16, wr=3, wc=1.5)),
                         ("existing_g16_wire10x2.5", dict(G=16, wr=10, wc=2.5))):
            pred[name] = {N: kappa * tree_delay(P, N, **kw) * 1e12 for N in NS}
        pred["le_global_g16"] = {N: kappa * tree_delay(P, N, 16, glob=le_global(P, N, 16)) * 1e12 for N in NS}
        pred["le_global_g16_stages"] = {N: len(le_global(P, N, 16)) for N in NS}
        pred["le_global_g16_final_wn_um"] = {N: round(0.3 * le_global(P, N, 16)[-1], 2) for N in NS}
        out["predictions"][corner] = pred
        comp = {}
        allow = 12 * TICK - 10e-12
        for N in NS:
            L_le = kappa * tree_delay(P, N, 16, glob=le_global(P, N, 16)) + P["reg_valid"]
            comp.setdefault("le_global", {})[N] = {"launch_to_valid_ps": L_le * 1e12,
                                                  "dependency_slack_to_writeback_ps": (1.25e-9 + 2 * TICK - L_le - 100e-12) * 1e12}
        for N in NS:
            L = kappa * tree_delay(P, N, 16) + P["reg_valid"]
            comp[N] = {"tree_ps": kappa * tree_delay(P, N, 16) * 1e12, "launch_to_valid_ps": L * 1e12,
                       "completion_slack_vs_harness_ps": (allow - L) * 1e12,
                       "dependency_slack_to_writeback_ps": (1.25e-9 + 2 * TICK - L - 100e-12) * 1e12}
        out["completion"][corner] = comp
        print(f"== {corner}: kappa {kappa:.3f}; C_in(1x) {P['cin'][1] * 1e15:.2f} fF, C_ck {P['cck'] * 1e15:.2f} fF,"
              f" reg clk->valid {P['reg_valid'] * 1e12:.0f} ps")
        for n, c in cal.items():
            print(f"   N={n:3d} measured {c['measured_ps']:5.0f}  raw {c['raw_model_ps']:5.0f}  calibrated {c['calibrated_ps']:5.0f}"
                  f"  err {c['error_pct']:+5.1f} %")
        for name, p in pred.items():
            print(f"   {name:26s} " + " ".join(f"{N}:{v:.0f}" for N, v in p.items()))
        for N, c in comp.items():
            if N == "le_global":
                print("   le_global: " + " ".join(f"{n}:L{v['launch_to_valid_ps']:.0f}/dep{v['dependency_slack_to_writeback_ps']:+.0f}" for n, v in c.items()))
                continue
            print(f"   N={N:3d} L {c['launch_to_valid_ps']:5.0f}  completion slack {c['completion_slack_vs_harness_ps']:+5.0f}"
                  f"  dependency slack (WB) {c['dependency_slack_to_writeback_ps']:+5.0f} ps")
    json.dump(out, open(os.path.join(R, "model21.json"), "w"), indent=1, default=float)


if __name__ == "__main__":
    main()
