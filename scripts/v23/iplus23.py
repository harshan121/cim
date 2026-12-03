"""V2.3 §9A: optimized I+ sensing window from the V2.2 measured bitline trajectories (no new simulation).

Source: results/v2.2/cache22.jsonl "traj" entries (reduced real I+ column, foundry coupling, quiet aggressors, WL held
on, worst data background, pattern (a, b) = (0, 0): BL discharges (SA1 falling input), BLB is the high input of SA2).
For a guard G and reference ratio k (Vref = k * VDD) the earliest window is the first w at which
    falling BL <= Vref - G   and   high BLB >= Vref + G   (both SAs decide with an adverse offset G).
G is derived from the V2.3 Phase E Monte Carlo of the as-built StrongARM (S0, 100 samples, mismatch models):
    G = |mu| + n_sigma * sigma (+ an optional Vref-error allowance, an assumption, not measured).
Caveat [A from M]: trajectories exclude SA kickback (V2.2: +90 ps at 256 rows SS) and the enable-path delay of the
full array (fixture window starts at the WL-driver input); the window is the fixture's window definition (V2.2 w_min).
  python3 scripts/v23/iplus23.py -> results/v2.3/iplus23.json
"""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
VDD = {"ss": 1.08, "tt": 1.2, "ff": 1.32}


def mc_s0():
    m = json.load(open(os.path.join(REPO, "results", "v2.3", "sa23_mc.json")))
    out = {}
    for k, v in m.items():
        if k.startswith("S0"):
            c = k.split("|")[1]
            out[c] = (abs(v["mean_T_mV"]), v["sigma_mV"])
    return out


def trajs():
    T = {}
    for line in open(os.path.join(REPO, "results", "v2.2", "cache22.jsonl")):
        e = json.loads(line)
        k = json.loads(e["key"])
        if k[0] == "iplus" and k[-1] == "traj" and k[6] == "foundry" and k[7] == "quiet" and k[9] == 0.7 \
                and k[4] == 0 and k[5] == 0:
            T[(k[1], k[2])] = e["res"]
    return T


def earliest(r, vref, g):
    w = np.array(r["w_ns"])
    lo = np.array(r["bl"])
    hi = np.array(r["blb"])
    ok = (lo <= vref - g) & (hi >= vref + g)
    if not ok.any():
        return None
    i = int(np.argmax(ok))
    return float(w[i])


def main():
    mc = mc_s0()
    T = trajs()
    res = {"doc": __doc__, "mc_S0": mc, "rows": []}
    for (n, c), r in sorted(T.items()):
        mu, sg = mc.get(c, (None, None))
        for ns in (3.0, 4.0):
            for allow in (0.0, 0.020):
                g = (mu + ns * sg) / 1e3 + allow
                for k in (0.70, 0.75, 0.80, 0.83, 0.86):
                    vref = k * VDD[c]
                    res["rows"].append({"n": n, "corner": c, "n_sigma": ns, "vref_allow_mV": allow * 1e3,
                                        "G_mV": round(g * 1e3, 1), "vref_ratio": k,
                                        "w_ns": earliest(r, vref, g),
                                        "high_end_mV": round((r["blb"][-1] - vref) * 1e3, 1)})
        # reference: 149 mV guard at 0.70 (V2.2 w149 definition, for continuity)
        res["rows"].append({"n": n, "corner": c, "n_sigma": None, "vref_allow_mV": None, "G_mV": 149.0,
                            "vref_ratio": 0.70, "w_ns": earliest(r, 0.70 * VDD[c], 0.149)})
    json.dump(res, open(os.path.join(REPO, "results", "v2.3", "iplus23.json"), "w"), indent=1)
    print("MC S0 (|mu|, sigma) mV:", mc)
    for r in res["rows"]:
        if r["n_sigma"] in (3.0, None) and r["vref_allow_mV"] in (20.0, None):
            print(r)


if __name__ == "__main__":
    main()
