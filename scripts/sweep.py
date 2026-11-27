"""make spice-sweep: two-row computation operating region of the SG13G2 6T column.

Each point simulates 4 columns (A,B) = 00, 01, 10, 11 on rows 0/1:
    LOGIC AND 0,1 ; LOGIC AND 0,1 ; READ 0 ; READ 1
Metrics are taken on the second evaluation (it follows a discharge + precharge).
Cells start from .ic states (equivalent to a completed write; writes themselves
are verified in make spice-cell / spice-cim). Bitline-level sweeps use the
'lite' column (precharge + sense amps + disabled write driver).

Pass criteria per point:
  functional  sense-amp AND/NOR outputs correct for all four combinations in
              both evaluations, both READs correct, all source cells retained
  robust      functional, and both bitline levels are at least G away from
              Vref on both lines (G = 3 sigma SA offset from make spice-sense)

Stages: A  VWL x t_wl map (tt, 27C)  ->  B  PVT check of candidates and
operating-point selection  ->  C  one-at-a-time sweeps  ->  D  2-D maps  ->
E  Monte Carlo (mismatch) at the operating point.
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

import column_tb as T             # noqa: E402
import simlib as S                # noqa: E402
from cim.isa import LOGIC, READ   # noqa: E402

COMBOS = [(0, 0), (0, 1), (1, 0), (1, 1)]
A = [c[0] for c in COMBOS]
B = [c[1] for c in COMBOS]
IC = {**{(0, c): a for c, a in enumerate(A)}, **{(1, c): b for c, b in enumerate(B)}}
PROG = [LOGIC("AND", 0, 1), LOGIC("AND", 0, 1), READ(0), READ(1)]
PLOTS = os.path.join(S.RESULTS, "plots")
N_MC = int(os.environ.get("CIM_MC", 100))
ns, fF = 1e-9, 1e-15


def guard_band():
    path = os.path.join(S.RESULTS, "sense_amp.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)["guard_band_3sigma_mV"] * 1e-3
    return 0.09


G = guard_band()


def point(p):
    try:
        w, sch = T.simulate(PROG, 2, 4, p=p, ic_mem=IC, tag="sw", lite=True)
    except RuntimeError as e:
        return {"error": str(e), "functional": False, "robust": False}
    st = T.decode(w, sch, 2, 4)
    m = T.compute_metrics(w, sch, sch.cycles[1], COMBOS, 4)
    exp_and = [a & b for a, b in COMBOS]
    exp_nor = [int(not (a | b)) for a, b in COMBOS]
    first_ok = st[0]["sa_and"] == exp_and and st[0]["sa_nor"] == exp_nor
    reads_ok = st[2]["sa_and"] == A and st[3]["sa_and"] == B
    retained = st[-1]["mem"] == [A, B]
    functional = bool(m["sense_correct"] and first_ok and reads_ok and retained)
    guard = min(m["guard_and"], m["guard_nor"])
    margin = min(m["margin_and"], m["margin_nor"])
    return {
        "vdd": p.vdd, "vwl": p.vwl, "vref": p.vref, "c_bl_fF": p.c_bl / fF,
        "t_wl_ns": p.t_wl / ns, "t_sense_ns": p.t_sense / ns, "t_pre_ns": p.t_pre / ns,
        "t_skew_ps": p.t_skew * 1e12, "wpd_um": p.wpd * 1e6, "wax_um": p.wax * 1e6,
        "wpu_um": p.wpu * 1e6, "corner": p.corner, "temp": p.temp, "seed": p.seed,
        "functional": functional, "retained": retained,
        "robust": bool(functional and guard >= G),
        "margin_V": margin, "guard_V": guard,
        "v_hi_V": min(m["v_bl"][3], m["v_blb"][0]),
        "v_lo_V": max(max(m["v_bl"][:3]), max(m["v_blb"][1:])),
        "disturb_V": m["disturb_max"],
        "latency_ps": None if m["latency"] is None else m["latency"] * 1e12,
        "sa_delay_ps": None if m["sa_delay"] is None else m["sa_delay"] * 1e12,
        "energy_fJ_per_col": {k: v / fF for k, v in m["energy"].items()},
        "peak_mA": {k: v * 1e3 for k, v in m["peak_current"].items()},
    }


def evaluate(params):
    with ThreadPoolExecutor(os.cpu_count() or 4) as ex:
        return list(ex.map(point, params))


def pvt_set(p):
    out = [replace(p, corner=c, temp=t) for c in S.CORNERS for t in (-40, 125)]
    out += [replace(p, vdd=v, vref=v - (p.vdd - p.vref)) for v in (1.08, 1.32)]
    return out


def select_operating_point(base, amap):
    cands = [r for r in amap if r["functional"] and r["margin_V"] >= 0.3 and r["disturb_V"] <= 0.15]
    cands.sort(key=lambda r: (-r["guard_V"], r["t_wl_ns"]))
    cands = cands[:6]
    scored = []
    for r in cands:
        p = replace(base, vwl=r["vwl"], t_wl=r["t_wl_ns"] * ns, t_sense=r["t_wl_ns"] * ns)
        pv = evaluate(pvt_set(p))
        worst_guard = min(x["guard_V"] for x in pv) if all(x["functional"] for x in pv) else -1
        scored.append({"vwl": r["vwl"], "t_wl_ns": r["t_wl_ns"], "tt": r, "pvt": pv,
                       "all_functional": all(x["functional"] for x in pv),
                       "all_robust": all(x["robust"] for x in pv),
                       "worst_guard_V": worst_guard,
                       "worst_disturb_V": max(x["disturb_V"] for x in pv)})
    scored.sort(key=lambda s: (-s["all_robust"], -s["worst_guard_V"], s["t_wl_ns"]))
    best = scored[0]
    p = replace(base, vwl=best["vwl"], t_wl=best["t_wl_ns"] * ns, t_sense=best["t_wl_ns"] * ns)
    return p, scored


def one_at_a_time(p):
    sw = {
        "vwl": [replace(p, vwl=round(v, 3)) for v in np.arange(0.5, 1.201, 0.05)],
        "t_wl": [replace(p, t_wl=v * ns, t_sense=v * ns) for v in (0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5)],
        "t_sense": [replace(p, t_sense=v * ns) for v in (0.15, 0.25, 0.35, 0.45, 0.6, 0.8, 1.0)
                    if v * ns <= p.t_wl + 0.4 * ns],
        "c_bl": [replace(p, c_bl=v * fF) for v in (5, 10, 20, 40, 80, 160)],
        "vdd": [replace(p, vdd=v, vwl=round(p.vwl * v / p.vdd, 3), vref=v - (p.vdd - p.vref))
                for v in (1.08, 1.14, 1.2, 1.26, 1.32)],
        "vref": [replace(p, vref=round(p.vdd - d, 3)) for d in (0.03, 0.06, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4)],
        "wpd": [replace(p, wpd=v * 1e-6) for v in (0.2, 0.3, 0.45, 0.6)],
        "wax": [replace(p, wax=v * 1e-6) for v in (0.15, 0.2, 0.3)],
        "wpu": [replace(p, wpu=v * 1e-6) for v in (0.15, 0.3)],
        "t_pre": [replace(p, t_pre=v * ns) for v in (0.1, 0.15, 0.2, 0.3, 0.45, 0.6)],
        "temp": [replace(p, temp=t) for t in (-40, 0, 27, 85, 125)],
        "corner": [replace(p, corner=c) for c in S.CORNERS],
        "skew": [replace(p, t_skew=v * 1e-12) for v in (0, 50, 100, 200, 300, 400)],
    }
    flat = [(k, q) for k, lst in sw.items() for q in lst]
    res = evaluate([q for _, q in flat])
    out = {k: [] for k in sw}
    for (k, _), r in zip(flat, res):
        out[k].append(r)
    return out


def maps(p):
    vwls = [round(v, 2) for v in np.arange(0.5, 1.201, 0.1)]
    cbls = [5, 10, 20, 40, 80, 160]
    temps = [-40, 0, 27, 85, 125]
    jobs = [replace(p, vwl=v, c_bl=c * fF) for v in vwls for c in cbls]
    jobs += [replace(p, corner=c, temp=t) for c in S.CORNERS for t in temps]
    res = evaluate(jobs)
    n1 = len(vwls) * len(cbls)
    return {"vwl_x_cbl": {"vwl": vwls, "c_bl_fF": cbls, "points": res[:n1]},
            "corner_x_temp": {"corner": list(S.CORNERS), "temp": temps, "points": res[n1:]}}


def monte_carlo(p, n, label):
    res = evaluate([replace(p, mismatch=True, seed=s) for s in range(1, n + 1)])
    ok = [r for r in res if "error" not in r]
    return {"label": label, "corner": p.corner, "temp": p.temp, "vdd": p.vdd, "samples": n,
            "sim_errors": n - len(ok),
            "functional_failures": sum(not r["functional"] for r in ok),
            "retention_failures": sum(not r["retained"] for r in ok),
            "robust_failures": sum(not r["robust"] for r in ok),
            "margin_V": stats([r["margin_V"] for r in ok]),
            "guard_V": stats([r["guard_V"] for r in ok]),
            "disturb_V": stats([r["disturb_V"] for r in ok]),
            "points": ok}


def stats(x):
    x = np.array(x, dtype=float)
    return {"mean": float(x.mean()), "std": float(x.std()), "min": float(x.min()), "max": float(x.max())}


# ---- plots ----------------------------------------------------------------------------
def status(r):
    return 2 if r["robust"] else (1 if r["functional"] else 0)


def plot_map(ax, grid, xs, ys, xl, yl, title):
    from matplotlib.colors import ListedColormap
    cm = ListedColormap(["#d9534f", "#f0ad4e", "#5cb85c"])
    ax.imshow(grid, origin="lower", cmap=cm, vmin=0, vmax=2, aspect="auto")
    ax.set_xticks(range(len(xs)), [str(x) for x in xs]); ax.set_yticks(range(len(ys)), [str(y) for y in ys])
    ax.set_xlabel(xl); ax.set_ylabel(yl); ax.set_title(title, fontsize=9)


def plots(amap, a_axes, oat, mp, mcs, op):
    os.makedirs(PLOTS, exist_ok=True)
    vw, tw = a_axes
    # pass/fail maps
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.3))
    g = np.array([[status(next(r for r in amap if r["vwl"] == v and r["t_wl_ns"] == t)) for t in tw] for v in vw])
    plot_map(ax[0], g, tw, vw, "WL pulse width (ns)", "VWL (V)", "VWL x pulse (tt 27C, 20 fF)")
    m = mp["vwl_x_cbl"]
    g = np.array([[status(m["points"][i * len(m["c_bl_fF"]) + j]) for j in range(len(m["c_bl_fF"]))]
                  for i in range(len(m["vwl"]))])
    plot_map(ax[1], g, m["c_bl_fF"], m["vwl"], "C_BL (fF)", "VWL (V)", f"VWL x C_BL (t_wl={op.t_wl/ns:.2f} ns)")
    m = mp["corner_x_temp"]
    g = np.array([[status(m["points"][i * len(m["temp"]) + j]) for j in range(len(m["temp"]))]
                  for i in range(len(m["corner"]))])
    plot_map(ax[2], g, m["temp"], m["corner"], "temperature (C)", "corner", "corner x temperature (op)")
    fig.suptitle("Two-row 6T operating region: green = robust, orange = functional only, red = fail")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "region_maps.png"), dpi=120)

    def line(ax, key, xkey, scale=1, xl=None):
        rs = oat[key]
        x = [r[xkey] * scale for r in rs]
        ax.plot(x, [r["margin_V"] for r in rs], "o-", label="BL margin (hi-lo)")
        ax.plot(x, [r["guard_V"] for r in rs], "s-", label="guard to Vref")
        ax.plot(x, [r["disturb_V"] for r in rs], "^-", label="max storage-node disturbance")
        ax.axhline(G, color="k", ls=":", lw=.8, label=f"required guard {G*1e3:.0f} mV")
        for xi, r in zip(x, rs):
            if not r["functional"]:
                ax.axvline(xi, color="r", alpha=.15, lw=6)
        ax.set_xlabel(xl or xkey); ax.set_ylabel("V"); ax.grid(alpha=.3)

    fig, ax = plt.subplots(2, 3, figsize=(15, 8))
    line(ax[0, 0], "vwl", "vwl", xl="VWL (V)"); ax[0, 0].legend(fontsize=7)
    line(ax[0, 1], "c_bl", "c_bl_fF", xl="C_BL (fF)"); ax[0, 1].set_xscale("log")
    line(ax[0, 2], "skew", "t_skew_ps", xl="WL1 skew (ps)")
    rs = oat["t_wl"]
    ax[1, 0].plot([r["t_wl_ns"] for r in rs], [r["latency_ps"] for r in rs], "o-")
    ax[1, 0].set_xlabel("WL pulse width = sense time (ns)"); ax[1, 0].set_ylabel("WL rise -> SA output (ps)")
    ax[1, 0].grid(alpha=.3); ax[1, 0].set_title("compute latency vs pulse width")
    for key, lab in (("vwl", "VWL (V)"), ("c_bl", "C_BL (fF)")):
        rs = oat[key]
        a = ax[1, 1] if key == "vwl" else ax[1, 2]
        x = [r["vwl"] if key == "vwl" else r["c_bl_fF"] for r in rs]
        for rail in ("Vdd", "Vwl", "Vdds", "total"):
            a.plot(x, [r["energy_fJ_per_col"][rail] for r in rs], "o-", label=rail)
        a.set_xlabel(lab); a.set_ylabel("energy per column per 2-row op (fJ)"); a.grid(alpha=.3); a.legend(fontsize=7)
    ax[1, 2].set_xscale("log")
    fig.suptitle(f"One-at-a-time sweeps around the operating point (VWL={op.vwl} V, t_wl={op.t_wl/ns:.2f} ns, "
                 f"C_BL={op.c_bl/fF:.0f} fF, Vref=VDD-{op.vdd-op.vref:.2f} V)")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "sweeps.png"), dpi=120)

    fig, ax = plt.subplots(1, 3, figsize=(15, 4))
    line(ax[0], "temp", "temp", xl="temperature (C)")
    rs = oat["corner"]
    xs = np.arange(len(rs))
    ax[1].bar(xs - .2, [r["margin_V"] for r in rs], .2, label="margin")
    ax[1].bar(xs, [r["guard_V"] for r in rs], .2, label="guard")
    ax[1].bar(xs + .2, [r["disturb_V"] for r in rs], .2, label="disturb")
    ax[1].set_xticks(xs, [r["corner"] for r in rs]); ax[1].legend(fontsize=7); ax[1].set_title("process corners (27C)")
    line(ax[2], "vdd", "vdd", xl="VDD (V), VWL scaled")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "pvt_sensitivity.png"), dpi=120)

    fig, ax = plt.subplots(1, 3, figsize=(15, 4))
    for mc in mcs:
        pts = mc["points"]
        for a, k in zip(ax, ("margin_V", "guard_V", "disturb_V")):
            a.hist([r[k] * 1e3 for r in pts], bins=20, alpha=.6, label=f"{mc['label']} (n={mc['samples']})")
            a.set_xlabel(k.replace("_V", " (mV)"))
    ax[1].axvline(G * 1e3, color="k", ls=":"); ax[0].legend(fontsize=7)
    fig.suptitle("Monte Carlo (SG13G2 mismatch models) at the operating point")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "monte_carlo.png"), dpi=120)


def main():
    base = T.Params()
    vw = [round(v, 2) for v in np.arange(0.5, 1.201, 0.1)]
    tw = [0.3, 0.45, 0.6, 0.8, 1.0]
    amap = evaluate([replace(base, vwl=v, t_wl=t * ns, t_sense=t * ns) for v in vw for t in tw])
    op, scored = select_operating_point(base, amap)
    S.save_json("operating_point.json", {
        "params": {k: v for k, v in vars(op).items()},
        "rule": "among tt/27C points with functional pass, BL margin >= 0.3 V and disturbance <= 0.15 V, "
                "the 6 with largest guard are checked at 5 corners x {-40,125} C and VDD {1.08,1.32} V; "
                "chosen: all PVT points robust, then largest worst-case guard, then shortest pulse",
        "guard_band_V": G, "candidates": [{k: v for k, v in s.items() if k not in ("pvt", "tt")} for s in scored]})
    print("operating point:", op)
    oat = one_at_a_time(op)
    mp = maps(op)
    worst = min(scored[0]["pvt"], key=lambda r: r["guard_V"])
    mcs = [monte_carlo(op, N_MC, "tt 27C"),
           monte_carlo(replace(op, corner=worst["corner"], temp=worst["temp"], vdd=worst["vdd"],
                               vref=worst["vref"]), max(N_MC // 2, 10),
                       f"worst-guard PVT {worst['corner']} {worst['temp']}C {worst['vdd']}V")]
    wd = max(scored[0]["pvt"], key=lambda r: r["disturb_V"])     # retention-critical condition
    mcs.append(monte_carlo(replace(op, corner=wd["corner"], temp=wd["temp"], vdd=wd["vdd"], vref=wd["vref"]),
                           max(N_MC // 2, 10), f"worst-disturb PVT {wd['corner']} {wd['temp']}C {wd['vdd']}V"))
    S.save_json("sweep.json", {"guard_band_V": G, "map_vwl_x_twl": {"vwl": vw, "t_wl_ns": tw, "points": amap},
                               "operating_point_candidates": scored, "one_at_a_time": oat, "maps": mp})
    S.save_json("monte_carlo.json", mcs)
    plots(amap, (vw, tw), oat, mp, mcs, op)
    for mc in mcs:
        print({k: v for k, v in mc.items() if k != "points"})
    region_ok = scored[0]["all_robust"] and all(m["functional_failures"] == 0 for m in mcs)
    print("valid operating region found (robust at all PVT points, no MC failures):", region_ok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
