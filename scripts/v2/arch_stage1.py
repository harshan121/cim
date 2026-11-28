"""Architecture exploration, stage 1: analysis of existing passive envelopes (no new simulation).

Inputs: results/v2/premc/e1full.json (45 PVT x WL/VDD 0.70/0.75/0.80, simultaneous two-row
activation, sense amplifiers passive), e1.json (screening ratios), sa_skew.json (measured
thresholds of the skewed comparators), inv_vm.json (inverter switching thresholds).

  bc       Architecture B/C early sensing: with the MEASURED skewed-comparator threshold
           T(CM, PVT), the largest random-offset uncertainty u that still separates
           AND / NOR at some disturbance-safe instant:
             u_AND(t) = min(T(CM_mixed) - max D_nonAND,  D_11 - T(CM_11))
             u_NOR(t) = min(T(CM_mixed) - max(-D_nonNOR), -D_00 - T(CM_00))
  bias     Architecture H, ideal differential discharge bias Delta applied after wordline
           turn-off, symmetric differential sensing: one common Delta and instant tau for
           all PVT; u(tau) = min over PVT of min(D_11 - Delta, Delta - max D_nonAND, ...),
           with the mixed-case common mode required >= CM_MIN for an NMOS-input SA.
  inv      Reference-free inverter readout of the two-row bitlines: margin
           min(H - VM, VM - L) with VM measured per PVT point (no reference voltage).
  replica  Idealized replica-timed sense enable: SAE when a replica single-cell-discharge
           bitline (the slowest expected-low line at the same PVT) reaches Vref - G - 50 mV,
           plus a 100 ps comparator / buffer delay; compared with the fixed 2.0 ns.
Results: results/v2/premc/arch_stage1_<what>.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import RESULTS                          # noqa: E402

PRE = os.path.join(RESULTS, "premc")
D_LIM = 0.30
CM_MIN = 0.45          # assumed lowest usable input common mode of the NMOS-input SA (V); see report


def load(n):
    with open(os.path.join(PRE, n)) as f:
        return json.load(f)


def recs(ratio=None):
    r = [x for x in load("e1full.json") if x["sched"]["kind"] == "SIM"]
    return [x for x in r if ratio is None or abs(x["wl_ratio"] - ratio) < 1e-6]


def arrays(r):
    t = np.array(r["t_ns"])
    BL, BLB = np.array(r["BL"]), np.array(r["BLB"])
    D = {k: np.array(v) for k, v in r["D"].items()}
    CM = {k: (BL[c] + BLB[c]) / 2 for c, k in enumerate(("00", "01", "10", "11"))}
    return t, D, CM, np.array(r["disturb"])


# ---- B/C ------------------------------------------------------------------------------------
def skew_T():
    """cfg -> (corner, vdd, temp) -> (cm array, threshold array) [V]."""
    out = {}
    for x in load("sa_skew.json"):
        if x["threshold_mV"] is None:
            continue
        out.setdefault(x["cfg"], {}).setdefault((x["corner"], x["vdd"], x["temp"]), []).append(
            (x["cm_V"], x["threshold_mV"] / 1e3))
    return {c: {p: (np.array(sorted(v))[:, 0], np.array(sorted(v))[:, 1]) for p, v in d.items()} for c, d in out.items()}


def bc():
    T = skew_T()
    res = []
    for cfg, byp in T.items():
        if cfg.endswith("/1") or cfg.endswith("2/2"):
            continue                      # symmetric references
        for r in recs():
            p = (r["corner"], r["vdd"], r["temp"])
            if p not in byp:
                continue
            cmg, thr = byp[p]
            Tf = lambda cm: np.interp(cm, cmg, thr)       # clamps outside the measured CM range
            t, D, CM, dist = arrays(r)
            mixedD = np.maximum(D["01"], D["10"])
            u_and = np.minimum(Tf(np.minimum(CM["01"], CM["10"])) - np.maximum(mixedD, D["00"]),
                               D["11"] - Tf(CM["11"]))
            u_nor = np.minimum(Tf(np.minimum(CM["01"], CM["10"])) - np.maximum(-np.minimum(D["01"], D["10"]), -D["11"]),
                               -D["00"] - Tf(CM["00"]))
            u = np.where(dist <= D_LIM, np.minimum(u_and, u_nor), -9)
            k = int(np.argmax(u))
            res.append({"cfg": cfg, "corner": p[0], "vdd": p[1], "temp": p[2], "wl_ratio": r["wl_ratio"],
                        "u_max_mV": round(float(u[k]) * 1e3, 1), "t_ns": float(t[k]),
                        "cm_mixed_V": round(float(min(CM["01"][k], CM["10"][k])), 3),
                        "T_at_mixed_mV": round(float(Tf(min(CM["01"][k], CM["10"][k]))) * 1e3, 1),
                        "D11_mV": round(float(D["11"][k]) * 1e3, 1)})
    worst = {}
    for x in res:
        key = (x["cfg"], x["wl_ratio"])
        worst[key] = min(worst.get(key, 9e9), x["u_max_mV"])
    summary = sorted(({"cfg": k[0], "wl_ratio": k[1], "worst_u_max_mV": v} for k, v in worst.items()),
                     key=lambda d: -d["worst_u_max_mV"])
    out = {"note": "u_max = largest tolerable random offset (+ threshold error) at the best instant, "
                   "worst over the PVT points where the comparator threshold was measured (tt 1.2 27, ss 1.08 -40, ff 1.32 125)",
           "summary": summary, "points": res}
    with open(os.path.join(PRE, "arch_stage1_bc.json"), "w") as f:
        json.dump(out, f, indent=1)
    for s in summary[:12]:
        print(s)
    return out


# ---- H --------------------------------------------------------------------------------------
def bias():
    out = []
    for ratio in (0.70, 0.75, 0.80):
        R = recs(ratio)
        if not R:
            continue
        taus = np.arange(0.4, 3.0, 0.02)
        best = None
        for tau in taus:
            rows = []
            ok = True
            for r in R:
                t, D, CM, dist = arrays(r)
                g = lambda a: float(np.interp(tau, t, a))
                if g(dist) > D_LIM:
                    ok = False
                    break
                rows.append({"D11": g(D["11"]), "D00": g(D["00"]), "mixmax": max(g(D["01"]), g(D["10"])),
                             "mixmin": min(g(D["01"]), g(D["10"])),
                             "cm_mixed": min(g(CM["01"]), g(CM["10"])), "vdd": r["vdd"]})
            if not ok:
                continue
            cm_ok = min(x["cm_mixed"] for x in rows) >= CM_MIN
            # one fixed |Delta| for AND (-Delta) and NOR (+Delta): maximize the worst margin
            for kind in ("abs", "prop"):
                grid = np.arange(0.01, 0.80, 0.005)
                best_k = None
                for dlt in grid:
                    m = 9.0
                    for x in rows:
                        d = dlt if kind == "abs" else dlt * x["vdd"]
                        # AND = sign(D - d): D11 - d and d - max(nonAND); NOR = sign(-D - d): -D00 - d and d + min(nonNOR)
                        m = min(m, x["D11"] - d, d - max(x["mixmax"], x["D00"]),
                                -x["D00"] - d, d + min(x["mixmin"], x["D11"]))
                    if best_k is None or m > best_k[0]:
                        best_k = (m, dlt)
                cand = {"wl_ratio": ratio, "tau_ns": round(float(tau), 3), "delta_policy": kind,
                        "delta": round(float(best_k[1]), 4), "u_max_mV": round(best_k[0] * 1e3, 1),
                        "cm_mixed_min_V": round(min(x["cm_mixed"] for x in rows), 3), "cm_ok": cm_ok}
                if cm_ok and (best is None or cand["u_max_mV"] > best["u_max_mV"]):
                    best = cand
        # earliest tau reaching u >= 149 mV with cm_ok (recomputed coarse)
        out.append(best)
        print(best)
    with open(os.path.join(PRE, "arch_stage1_bias.json"), "w") as f:
        json.dump({"cm_min_assumed_V": CM_MIN, "best_by_ratio": out}, f, indent=1)
    return out


# ---- inverter readout ------------------------------------------------------------------------
def inv():
    vm = {}
    for x in load("inv_vm.json"):
        vm.setdefault(x["inverter"], {})[(x["corner"], x["vdd"], x["temp"])] = x["vm_V"]
    out = []
    for name, d in vm.items():
        for ratio in (0.70, 0.75, 0.80):
            R = recs(ratio)
            taus = np.arange(0.4, 3.0, 0.02)
            best = None
            for tau in taus:
                m, dmax = 9.0, 0.0
                for r in R:
                    t = np.array(r["t_ns"])
                    H, L = np.interp(tau, t, r["H"]), np.interp(tau, t, r["L"])
                    v = d[(r["corner"], r["vdd"], r["temp"])]
                    m = min(m, H - v, v - L)
                    dmax = max(dmax, np.interp(tau, t, r["disturb"]))
                if dmax <= D_LIM and (best is None or m > best["margin_mV"] / 1e3):
                    best = {"inverter": name, "wl_ratio": ratio, "tau_ns": round(float(tau), 3),
                            "margin_mV": round(float(m) * 1e3, 1), "disturb_V": round(float(dmax), 4)}
            out.append(best)
            print(best)
    with open(os.path.join(PRE, "arch_stage1_inv.json"), "w") as f:
        json.dump(out, f, indent=1)
    return out


# ---- replica timing ------------------------------------------------------------------------
def replica(G=0.149, vref_ratio=0.70, delay=0.10):
    out = []
    for ratio in (0.70, 0.75, 0.80):
        rows = []
        for r in recs(ratio):
            t = np.array(r["t_ns"])
            L, H, dist = np.array(r["L"]), np.array(r["H"]), np.array(r["disturb"])
            vref = vref_ratio * r["vdd"]
            trip = vref - G - 0.05
            k = np.nonzero(L <= trip)[0]
            if not len(k):
                rows.append({"pvt": f"{r['corner']} {r['vdd']} {r['temp']}", "tau_ns": None})
                continue
            ts = t[k[0]] + delay
            g = lambda a: float(np.interp(ts, t, a))
            rows.append({"pvt": f"{r['corner']} {r['vdd']} {r['temp']}", "tau_ns": round(float(ts), 3),
                         "low_margin_mV": round((vref - g(L)) * 1e3, 1), "high_margin_mV": round((g(H) - vref) * 1e3, 1),
                         "disturb_V": round(g(dist), 4)})
        ok = [x for x in rows if x["tau_ns"] is not None]
        s = {"wl_ratio": ratio, "points": len(rows), "triggered": len(ok),
             "tau_ns_min": min(x["tau_ns"] for x in ok) if ok else None,
             "tau_ns_max": max(x["tau_ns"] for x in ok) if ok else None,
             "tau_ns_mean": round(float(np.mean([x["tau_ns"] for x in ok])), 3) if ok else None,
             "min_margin_mV": min(min(x["low_margin_mV"], x["high_margin_mV"]) for x in ok) if ok else None,
             "disturb_max_V": max(x["disturb_V"] for x in ok) if ok else None,
             "fixed_clock_tau_ns": 2.0, "rows": rows}
        out.append(s)
        print({k: v for k, v in s.items() if k != "rows"})
    with open(os.path.join(PRE, "arch_stage1_replica.json"), "w") as f:
        json.dump(out, f, indent=1)
    return out


if __name__ == "__main__":
    {"bc": bc, "bias": bias, "inv": inv, "replica": replica}[sys.argv[1]]()
