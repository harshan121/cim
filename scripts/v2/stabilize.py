"""V2 stage 1: reproduce and audit the V1 operating point (V1 netlists, unchanged).

1. Two-row AND/NOR after real writes at the V1 operating point (VDD 1.2, VWL 1.1,
   t_wl = t_sense = 0.45 ns, Vref = VDD - 0.15, C_BL 20 fF, 3 ns cycle).
2. Bitline-level audit of the "185 mV clearance": the high bitline is traced from the
   end of precharge through precharge release, wordline rise, the SAE instant and
   the sense-amplifier kickback; Vref is an ideal source, so kickback lands on the
   bitline side of the comparator only.
3. Decision window: Vref swept in 10 mV steps; at each value the transistor-level
   sense amplifiers decide all four operand cases. The window edges are the real
   reference margins (they include coupling, kickback and SA regeneration).
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, run_many, save, plots, LEVEL   # noqa: E402
import column_tb as T                                  # noqa: E402
from cim.isa import LOGIC, WRITE, READ                 # noqa: E402

COMBOS = [(0, 0), (0, 1), (1, 0), (1, 1)]


def v1_op(**kw):
    p = dict(vdd=1.2, vwl=1.1, c_bl=20e-15, t_pre=0.6e-9, t_wl=0.45e-9, t_sense=0.45e-9)
    p.update(kw)
    return T.Params(**p)


def audit(p):
    a, b = [x for x, _ in COMBOS], [y for _, y in COMBOS]
    prog = [WRITE(0, a), WRITE(1, b), LOGIC("AND", 0, 1), READ(0), READ(1)]
    ic = {}
    for c, (x, y) in enumerate(COMBOS):
        ic[(0, c)], ic[(1, c)] = 1 - x, 1 - y
    w, sch = T.simulate(prog, 2, 4, p=p, ic_mem=ic, tag="v2audit", tstep=2e-12)
    st = T.decode(w, sch, 2, 4)
    mism = T.compare_v0(st, prog, 2, 4, ic)
    cy = [c for c in sch.cycles if c.op == "LOGIC.AND"][0]
    m = T.compute_metrics(w, sch, cy, COMBOS, 4)
    t = w["time"]
    t_pre_end = cy.t0 + p.t_pre                     # pchb starts to rise
    t_wl = cy.t_eval0
    t_sae = cy.t_sae
    tr = {}
    for c, line in ((3, "bl"), (0, "blb"), (1, "bl"), (2, "blb")):
        v = w[f"v({line}{c})"]
        k = f"{line}{c}_{''.join(map(str, COMBOS[c]))}"
        seg = S.window(t, v, t_sae, t_sae + 0.35e-9)
        tr[k] = {"during_precharge": S.at(t, v, t_pre_end - 20e-12),
                 "after_precharge_release": S.at(t, v, t_wl - 5e-12),
                 "at_sae": S.at(t, v, t_sae),
                 "min_during_sa_eval": float(seg.min()),
                 "at_sae_plus_100ps": S.at(t, v, t_sae + 0.1e-9)}
    hi = tr["bl3_11"]
    return w, sch, cy, {
        "params": {k: v for k, v in vars(p).items()},
        "v0_mismatches": mism, "sources_retained": st[-1]["mem"] == [a, b],
        "metrics": {k: m[k] for k in ("v_bl", "v_blb", "margin_and", "margin_nor", "guard_and",
                                      "guard_nor", "disturb_max", "sense_correct", "latency")},
        "trace": tr,
        "reconciliation": {
            "vref": p.vref,
            "bl_high_at_sae": hi["at_sae"],
            "clearance_at_sae_mV": (hi["at_sae"] - p.vref) * 1e3,
            "precharge_release_coupling_mV": (hi["after_precharge_release"] - hi["during_precharge"]) * 1e3,
            "wordline_coupling_mV": (hi["at_sae"] - hi["after_precharge_release"]) * 1e3,
            "kickback_dip_mV": (hi["at_sae"] - hi["min_during_sa_eval"]) * 1e3,
            "clearance_at_kickback_min_mV": (hi["min_during_sa_eval"] - p.vref) * 1e3,
            "precharge_level_minus_vdd_mV": (hi["during_precharge"] - p.vdd) * 1e3,
        }}


def window_job(p, vref, rows=2, tag="win"):
    q = T.Params(**{**vars(p), "vref": vref, "t_cycle": 3e-9})
    ic = {}
    for c, (x, y) in enumerate(COMBOS):
        ic[(0, c)], ic[(1, c)] = x, y
    body, sch = T.build([LOGIC("AND", 0, 1)], rows, 4, q, ic, None, lite=True)
    vec = [f"v(s_and{c})" for c in range(4)] + [f"v(s_nor{c})" for c in range(4)] + ["v(sae)"]
    vec += [f"v(na{c})" for c in range(4)] + [f"v(nb{c})" for c in range(4)]
    return dict(body=body, analysis=f"tran 5p {sch.t + 0.2e-9}", vectors=vec, tag=tag,
                corner=q.corner, temp=q.temp), sch, q


def decision_window(p, vrefs):
    jobs = [window_job(p, v) for v in vrefs]
    res = run_many([j for j, _, _ in jobs])
    ok = []
    for (j, sch, q), w in zip(jobs, res):
        cy = sch.cycles[0]
        ts = cy.t_sae + q.t_sa - 0.05e-9
        sa = [int(S.at(w["time"], w[f"v(s_and{c})"], ts) > q.vdd / 2) for c in range(4)]
        sn = [int(S.at(w["time"], w[f"v(s_nor{c})"], ts) > q.vdd / 2) for c in range(4)]
        # complementary SA outputs must be resolved (outp != outn): an unresolved SA
        # leaves both outputs low, which would read as a (possibly "correct") 0
        na = [int(S.at(w["time"], w[f"v(na{c})"], ts) > q.vdd / 2) for c in range(4)]
        nb = [int(S.at(w["time"], w[f"v(nb{c})"], ts) > q.vdd / 2) for c in range(4)]
        resolved = all(x != y for x, y in zip(sa, na)) and all(x != y for x, y in zip(sn, nb))
        ok.append(resolved and sa == [int(x and y) for x, y in COMBOS]
                  and sn == [int(not (x or y)) for x, y in COMBOS])
    good = [v for v, k in zip(vrefs, ok) if k]
    return {"vref_V": list(map(float, vrefs)), "correct": ok,
            "window_lo_V": min(good) if good else None, "window_hi_V": max(good) if good else None,
            "contiguous": bool(good) and all(ok[vrefs.index(v)] for v in vrefs if min(good) <= v <= max(good))}


def plot(w, sch, cy, rep, win, p):
    t = w["time"] * 1e9
    t0 = (cy.t0 + p.t_pre - 0.15e-9) * 1e9
    t1 = (cy.t_sae + 0.6e-9) * 1e9
    m = (t >= t0) & (t <= t1)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
    ax[0].plot(t[m], w["v(bl3)"][m], label="BL, A=B=1 (undischarged)")
    ax[0].plot(t[m], w["v(blb0)"][m], label="BLB, A=B=0 (undischarged)")
    ax[0].plot(t[m], w["v(bl1)"][m], label="BL, A,B=0,1 (contention)")
    ax[0].plot(t[m], w["v(wl0)"][m] * 0.2 + 0.0, ":", label="WL0 (x0.2)")
    ax[0].plot(t[m], w["v(sae)"][m] * 0.2 + 0.2, ":", label="SAE (x0.2, +0.2)")
    ax[0].plot(t[m], w["v(pchb)"][m] * 0.2 + 0.4, ":", label="PCHB (x0.2, +0.4)")
    ax[0].axhline(p.vref, color="k", lw=.8, ls="--", label=f"Vref {p.vref:.2f} V")
    ax[0].axhline(p.vdd, color="gray", lw=.6)
    ax[0].set_ylim(0, 1.3)
    ax[0].set_xlabel("time (ns)"); ax[0].set_ylabel("V"); ax[0].legend(fontsize=7, loc="lower left")
    r = rep["reconciliation"]
    ax[0].set_title(f"V1 op point: BL high {r['bl_high_at_sae']:.3f} V at SAE "
                    f"(+{r['clearance_at_sae_mV']:.0f} mV vs Vref), kickback -{r['kickback_dip_mV']:.0f} mV",
                    fontsize=9)
    v = np.array(win["vref_V"])
    ax[1].step(v, np.array(win["correct"], int), where="mid")
    ax[1].axvline(p.vref, color="k", ls="--", lw=.8)
    ax[1].set_xlabel("Vref (V)"); ax[1].set_ylabel("all 4 cases decided correctly")
    ax[1].set_title(f"decision window {win['window_lo_V']:.2f}-{win['window_hi_V']:.2f} V "
                    f"(nominal, transistor-level SAs)", fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(plots(), "v1_reconciliation.png"), dpi=120)


def main():
    p = v1_op()
    w, sch, cy, rep = audit(p)
    rep["note_window"] = ("decision correct = both SAs resolved (outp != outn) and equal to the "
                          "expected AND / NOR for all four operand pairs")
    print(rep["reconciliation"], rep["metrics"]["guard_and"], rep["metrics"]["guard_nor"])
    step = 0.01 if LEVEL != "quick" else 0.05
    vrefs = [round(x, 3) for x in np.arange(0.30, 1.30 + 1e-9, step)]
    win = decision_window(p, vrefs)
    rep["decision_window"] = win
    rep["decision_window"]["margin_below_nominal_vref_mV"] = (p.vref - win["window_lo_V"]) * 1e3
    rep["decision_window"]["margin_above_nominal_vref_mV"] = (win["window_hi_V"] - p.vref) * 1e3
    plot(w, sch, cy, rep, win, p)
    print({k: v for k, v in win.items() if k not in ("vref_V", "correct")})
    print(save("v1_reconciliation.json", rep))


if __name__ == "__main__":
    main()
