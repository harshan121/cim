"""Analysis of the passive-envelope runs (premc.py) -> CSV tables and plots.

  python3 premc_analyze.py e1        operating windows per PVT / WL ratio / guard
  python3 premc_analyze.py policy    E4: reference and wordline tracking policies
  python3 premc_analyze.py e2        E2: wordline schedules
  python3 premc_analyze.py e5        E5: asymmetric differential thresholds
Definitions (all from passive waveforms; regeneration not included):
  margin at evaluation time tau for reference v: min(H(tau) - v, v - L(tau))
  disturbance: max(low-node rise, high-node droop) of every selected cell up to tau
  a point is 'feasible at G' when margin >= G and disturbance <= 0.30 V
"""
import csv
import json
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import RESULTS, CHAR, plots          # noqa: E402
import envelope as E                             # noqa: E402

PRE = os.path.join(RESULTS, "premc")
GUARDS = [75, 100, 125, 149, 175, 200]
D_LIM = 0.30


def load(stage):
    with open(os.path.join(PRE, stage + ".json")) as f:
        return json.load(f)


def key(r):
    return (r["corner"], r["vdd"], r["temp"])


def arr(r, k):
    return np.array(r[k])


def at(r, k, tau):
    return float(np.interp(tau, r["t_ns"], r[k]))


def floor_until(r, tau):
    """Lowest expected-low bitline reached up to tau (the bitline discharge floor)."""
    t = arr(r, "t_ns")
    m = t <= tau
    bl, blb = np.array(r["BL"]), np.array(r["BLB"])
    return float(min(bl[:, m].min(), blb[:, m].min()))


# ---- E1 -----------------------------------------------------------------------------
def e1(stage="e1"):
    recs = load(stage)
    rows = []
    for r in recs:
        for G in GUARDS:
            w = E.window(r, G)
            te = w["t_earliest_ns"]
            rows.append({
                "corner": r["corner"], "vdd": r["vdd"], "temp": r["temp"], "wl_ratio": r["wl_ratio"], "vwl": r["vwl"],
                "rows": f"{r['ra']},{r['rb']}", "background": r["background"], "guard_mV": G,
                "t_wl_rise_ns": round(r["t_first_wl_ns"], 3),
                "t_earliest_ns": te, "t_latest_safe_ns": w["t_latest_safe_ns"], "feasible": int(w["feasible"]),
                "window_ns": round(w["window_ns"], 3),
                "disturb_at_earliest_V": round(at(r, "disturb", te), 4) if te is not None else None,
                "H_at_earliest_V": round(at(r, "H", te), 4) if te is not None else None,
                "L_at_earliest_V": round(at(r, "L", te), 4) if te is not None else None,
                "vref_lo_at_earliest_V": round(at(r, "L", te) + G / 1e3, 4) if te is not None else None,
                "vref_hi_at_earliest_V": round(at(r, "H", te) - G / 1e3, 4) if te is not None else None,
                "max_half_sep_safe_mV": round(w["best_half_sep_mV"], 1),
                "disturb_final_V": round(r["disturb"][-1], 4), "bl_floor_V": round(floor_until(r, r["t_ns"][-1]), 4),
                "upsets": r["upsets"],
            })
    path = os.path.join(CHAR, "v2_operating_windows.csv" if stage == "e1" else f"v2_operating_windows_{stage}.csv")
    with open(path, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    print(path, len(rows))
    return rows


def plot_envelopes(stage="e1", pick=None):
    recs = load(stage)
    pick = pick or [("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125)]
    fig, ax = plt.subplots(2, len(pick), figsize=(5 * len(pick), 7), sharex=True)
    for j, p in enumerate(pick):
        for r in [x for x in recs if key(x) == p and x["background"] == "worst" and (x["ra"], x["rb"]) == (0, 15)]:
            t = arr(r, "t_ns")
            ln, = ax[0, j].plot(t, arr(r, "H"), lw=1, label=f"WL/VDD {r['wl_ratio']:.2f}")
            ax[0, j].plot(t, arr(r, "L"), lw=1, color=ln.get_color(), ls="--")
            ax[1, j].plot(t, arr(r, "disturb"), lw=1, color=ln.get_color())
        ax[0, j].set_title(f"{p[0]} {p[1]} V {p[2]} C: H (solid), L (dashed)")
        ax[1, j].axhline(D_LIM, color="r", lw=0.8)
        ax[1, j].set_xlabel("time from wordline-enable command (ns)")
        ax[0, j].set_ylabel("bitline (V)")
        ax[1, j].set_ylabel("storage-node disturbance (V)")
        ax[0, j].legend(fontsize=7)
    fig.tight_layout()
    p = os.path.join(plots(), f"premc_{stage}_envelopes.png")
    fig.savefig(p, dpi=110)
    print(p)


# ---- E4 policies ----------------------------------------------------------------------
def by_pvt(recs):
    d = {}
    for r in recs:
        if r["background"] == "worst" and (r["ra"], r["rb"]) == (0, 15) and r["sched"]["kind"] == "SIM":
            d.setdefault(key(r), []).append(r)
    for k in d:
        d[k].sort(key=lambda r: r["wl_ratio"])
    return d


def interp_ratio(rs, ratio, tau, wl_ref=False):
    """H, L, disturbance at evaluation time tau for a WL ratio between simulated ratios.
    wl_ref: tau counted from the first wordline rise (idealized replica timing)."""
    xs = [r["wl_ratio"] for r in rs]
    if ratio < xs[0] - 1e-9 or ratio > xs[-1] + 1e-9:
        return None
    vals = []
    for r in rs:
        tt = tau + (r["t_first_wl_ns"] if wl_ref else 0)
        vals.append((at(r, "H", tt), at(r, "L", tt), at(r, "disturb", tt)))
    vals = np.array(vals)
    return [float(np.interp(ratio, xs, vals[:, i])) for i in range(3)]


def wl_ratio(policy, p, vdd):
    kind, x = policy
    return {"prop": x, "abs": x / vdd, "offset": (vdd - x) / vdd}[kind]


def best_vref(points, kind):
    """points: list of (vdd, H, L, corner). Returns (best min margin V, parameter)."""
    if kind == "replica":
        return min((H - L) / 2 for _, H, L, _ in points), "Vref=(H+L)/2 of a replica (ideal)"
    if kind == "trim":                       # one fixed absolute value per process corner
        worst, par = 9.0, {}
        for c in sorted({p[3] for p in points}):
            sub = [p for p in points if p[3] == c]
            m, v = best_vref(sub, "abs")
            worst = min(worst, m)
            par[c] = v
        return worst, par
    grid = {"abs": np.arange(0.20, 1.35, 0.0025), "prop": np.arange(0.20, 1.10, 0.0025),
            "offset": np.arange(0.0, 1.0, 0.0025)}[kind]
    P = np.array([(vdd, H, L) for vdd, H, L, _ in points])
    g = grid[:, None]
    v = {"abs": g + 0 * P[:, 0], "prop": g * P[:, 0], "offset": P[:, 0] - g}[kind]
    m = np.minimum(P[:, 1] - v, v - P[:, 2]).min(axis=1)
    k = int(np.argmax(m))
    return float(m[k]), round(float(grid[k]), 4)


def policy(stage="e1"):
    recs = load(stage)
    pv = by_pvt(recs)
    taus = np.arange(0.40, 2.01, 0.02)
    wl_pols = [("prop", x) for x in (0.75, 0.80, 0.85, 0.90, 0.95, 1.0)] + \
              [("abs", x) for x in (0.90, 0.95, 1.00, 1.05)] + [("offset", x) for x in (0.15, 0.20, 0.25, 0.30)]
    out = []
    for timing in ("clocked", "wl_referenced"):
        for wp in wl_pols:
            for vk in ("abs", "prop", "offset", "trim", "replica"):
                best = None
                for tau in taus:
                    pts, dmax, ok = [], 0.0, True
                    for p, rs in pv.items():
                        v = interp_ratio(rs, wl_ratio(wp, p, p[1]), tau, timing == "wl_referenced")
                        if v is None:
                            ok = False
                            break
                        pts.append((p[1], v[0], v[1], p[0]))
                        dmax = max(dmax, v[2])
                    if not ok or dmax > D_LIM:
                        continue
                    m, par = best_vref(pts, vk)
                    if best is None or m > best["margin_mV"] / 1e3:
                        best = {"timing": timing, "wl_policy": f"{wp[0]} {wp[1]}", "vref_policy": vk,
                                "tau_ns": round(float(tau), 3), "margin_mV": round(m * 1e3, 1),
                                "disturb_max_V": round(dmax, 4), "vref_param": par, "pvt_points": len(pts)}
                if best:
                    best["passes_149"] = int(best["margin_mV"] >= 149)
                    out.append(best)
    out.sort(key=lambda b: -b["margin_mV"])
    with open(os.path.join(PRE, f"policy_{stage}.json"), "w") as f:
        json.dump(out, f, indent=1)
    for b in out[:25]:
        print(b)
    return out


# ---- E5 -----------------------------------------------------------------------------------
def e5(stage="e1"):
    recs = load(stage)
    rows = []
    for r in recs:
        if r["sched"]["kind"] != "SIM":
            continue
        for G in GUARDS:
            d = E.diff_window(r, G)
            t = arr(r, "t_ns")
            k = int(np.searchsorted(t, d["t_best_ns"]))
            bl, blb = np.array(r["BL"]), np.array(r["BLB"])
            cm_mixed = float(min((bl[1, k] + blb[1, k]) / 2, (bl[2, k] + blb[2, k]) / 2))
            rows.append({"corner": r["corner"], "vdd": r["vdd"], "temp": r["temp"], "wl_ratio": r["wl_ratio"],
                         "guard_mV": G, "feasible": int(d["feasible"]), "t_earliest_ns": d["t_earliest_ns"],
                         "window_ns": round(d["window_ns"], 3), "best_min_gap_mV": round(d["best_min_gap_mV"], 1),
                         "t_best_ns": d["t_best_ns"], "TP_lo_mV": round(d["TP_range_mV"][0], 1),
                         "TP_hi_mV": round(d["TP_range_mV"][1], 1), "mixed_D_mV": d["mixed_D_mV_at_best"],
                         "cm_mixed_V_at_best": round(cm_mixed, 3)})
    with open(os.path.join(PRE, f"e5_{stage}.json"), "w") as f:
        json.dump(rows, f, indent=1)
    print(len(rows), "rows")
    return rows


# ---- E4 margin curves of selected policies ----------------------------------------------
CURVE_POLICIES = [("clocked", ("prop", 0.75), "prop"), ("clocked", ("prop", 0.75), "abs"),
                  ("clocked", ("prop", 0.80), "prop"), ("clocked", ("prop", 0.85), "prop"),
                  ("clocked", ("offset", 0.30), "prop"), ("clocked", ("abs", 0.95), "abs"),
                  ("wl_referenced", ("prop", 0.75), "prop"), ("wl_referenced", ("prop", 0.80), "prop"),
                  ("wl_referenced", ("abs", 0.95), "abs"), ("clocked", ("prop", 0.75), "replica")]


def curves(stage="e1"):
    recs = load(stage)
    pv = by_pvt(recs)
    taus = np.arange(0.30, 3.01, 0.02)
    out = []
    for timing, wp, vk in CURVE_POLICIES:
        cur = []
        for tau in taus:
            pts, dmax = [], 0.0
            for p, rs in pv.items():
                v = interp_ratio(rs, wl_ratio(wp, p, p[1]), tau, timing == "wl_referenced")
                if v is None:
                    pts = None
                    break
                pts.append((p[1], v[0], v[1], p[0]))
                dmax = max(dmax, v[2])
            if pts is None:
                break
            m, par = best_vref(pts, vk)
            cur.append((round(float(tau), 3), round(m * 1e3, 1), round(dmax, 4), par))
        tmin = {}
        for G in GUARDS:
            ok = [c for c in cur if c[1] >= G and c[2] <= D_LIM]
            tmin[G] = ok[0][0] if ok else None
        # latest tau before the disturbance limit is crossed (passive, wordlines still on)
        bad = [c[0] for c in cur if c[2] > D_LIM]
        out.append({"timing": timing, "wl_policy": f"{wp[0]} {wp[1]}", "vref_policy": vk,
                    "t_min_ns_by_guard": tmin, "t_disturb_limit_ns": bad[0] if bad else None,
                    "curve": cur})
        print(timing, wp, vk, "t_min", tmin, "disturb-limit", bad[0] if bad else None,
              "param@149", next((c[3] for c in cur if c[1] >= 149 and c[2] <= D_LIM), None))
    with open(os.path.join(PRE, f"policy_curves_{stage}.json"), "w") as f:
        json.dump(out, f)
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
    for o in out:
        c = np.array([(x[0], x[1], x[2]) for x in o["curve"]])
        lab = f"{o['timing'][:4]} WL {o['wl_policy']} / Vref {o['vref_policy']}"
        ax[0].plot(c[:, 0], c[:, 1], label=lab, lw=1)
        ax[1].plot(c[:, 0], c[:, 2], label=lab, lw=1)
    ax[0].axhline(149, color="k", ls=":", lw=0.8)
    ax[0].set_ylim(-200, 600)
    ax[1].axhline(D_LIM, color="r", lw=0.8)
    ax[0].set_ylabel("worst-case sensing margin over PVT (mV), best policy parameter")
    ax[1].set_ylabel("worst-case disturbance (V)")
    for a in ax:
        a.set_xlabel("evaluation time tau (ns)")
    ax[0].legend(fontsize=6)
    fig.tight_layout()
    p = os.path.join(plots(), f"premc_policy_{stage}.png")
    fig.savefig(p, dpi=110)
    print(p)
    return out


# ---- E2 schedules -------------------------------------------------------------------------
def e2(stage="e2"):
    recs = load(stage)
    rows = []
    for r in recs:
        sc = r["sched"]
        t = arr(r, "t_ns")
        H, L, dist = arr(r, "H"), arr(r, "L"), arr(r, "disturb")
        sep = (H - L) / 2
        w149 = E.window(r, 149)
        # second-accessed cell (SEQ/STAG): the row whose pulse starts later
        second = r["rb"] if sc.get("order", "ab") == "ab" else r["ra"]
        sc_cells = [v for k, v in r["cells"].items() if k.startswith(f"r{second}c")]
        rows.append({
            "corner": r["corner"], "vdd": r["vdd"], "temp": r["temp"], "wl_ratio": r["wl_ratio"],
            "schedule": sc["kind"], "pulse_ticks": sc["w"], "delay_ticks": sc.get("delay", 0),
            "order": sc.get("order", "ab"),
            "last_wl_off_ns": round(r["t_last_wl_off_ns"], 3),
            "half_sep_at_end_mV": round(float(sep[-1]) * 1e3, 1),
            "half_sep_max_mV": round(float(sep.max()) * 1e3, 1),
            "t_feasible_149_ns": w149["t_earliest_ns"],
            "disturb_max_V": round(float(dist.max()), 4), "upsets": r["upsets"],
            "second_cell_droop_max_V": round(max(c["high_droop_max_V"] for c in sc_cells), 4),
            "second_cell_rise_max_V": round(max(c["low_rise_max_V"] for c in sc_cells), 4),
            "H_end_V": round(float(H[-1]), 4), "L_end_V": round(float(L[-1]), 4),
            "D_mixed_end_mV": [round(r["D"]["01"][-1] * 1e3, 1), round(r["D"]["10"][-1] * 1e3, 1)],
            "wordline_energy_fJ": round(r["energy"]["wordline"]["fJ"] if isinstance(r["energy"].get("wordline"), dict)
                                        else r["energy"]["wordline_fJ"], 1),
        })
    path = os.path.join(PRE, f"e2_{stage}.json")
    with open(path, "w") as f:
        json.dump(rows, f, indent=1)
    print(path, len(rows))
    return rows


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "e1"
    stage = sys.argv[2] if len(sys.argv) > 2 else "e1"
    {"e1": lambda: (e1(stage), plot_envelopes(stage)), "policy": lambda: policy(stage), "e5": lambda: e5(stage),
     "curves": lambda: curves(stage), "e2": lambda: e2(stage)}[what]()
