"""make spice-cim: two-row activation on one shared BL/BLB pair, all four operand pairs.

Four columns run in parallel (one per (A, B) combination), sharing WL0/WL1.
Sequence: write A row and B row through the write drivers (cells start with the
complement), two-row AND/NOR evaluation, then single-row reads of both source
rows to prove retention. Run at nominal and at the selected operating point.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402

import column_tb as T             # noqa: E402
import simlib as S                # noqa: E402
from cim.isa import LOGIC, READ, WRITE   # noqa: E402

COMBOS = [(0, 0), (0, 1), (1, 0), (1, 1)]
PLOTS = os.path.join(S.RESULTS, "plots")


def operating_point():
    """Selected operating point (results/operating_point.json from make spice-sweep), else default."""
    path = os.path.join(S.RESULTS, "operating_point.json")
    if os.path.exists(path):
        import json
        with open(path) as f:
            return T.Params(**json.load(f)["params"])
    return T.Params()


def run(p, label):
    a = [c[0] for c in COMBOS]
    b = [c[1] for c in COMBOS]
    prog = [WRITE(0, a), WRITE(1, b), LOGIC("AND", 0, 1), LOGIC("NOR", 0, 1), READ(0), READ(1)]
    ic = {}
    for c, (x, y) in enumerate(COMBOS):
        ic[(0, c)], ic[(1, c)] = 1 - x, 1 - y
    w, sch = T.simulate(prog, 2, 4, p=p, ic_mem=ic, tag="cim2_" + label)
    st = T.decode(w, sch, 2, 4)
    mism = T.compare_v0(st, prog, 2, 4, ic)
    cy = [c for c in sch.cycles if c.op == "LOGIC.AND"][0]
    m = T.compute_metrics(w, sch, cy, COMBOS, 4)
    retained = st[-1]["mem"] == [a, b]
    reads_ok = st[-2]["res"] == a and st[-1]["res"] == b
    # plot
    t = w["time"]
    t0, t1 = cy.t0 - 0.2e-9, cy.t1 + 0.6e-9
    msk = (t >= t0) & (t <= t1)
    ns = t[msk] * 1e9
    fig, ax = plt.subplots(3, 4, figsize=(14, 7.5), sharex=True)
    for c, (x, y) in enumerate(COMBOS):
        ax[0, c].plot(ns, w["v(wl0)"][msk], label="WL0"); ax[0, c].plot(ns, w["v(wl1)"][msk], "--", label="WL1")
        ax[0, c].plot(ns, w["v(sae)"][msk], ":", label="SAE")
        ax[1, c].plot(ns, w[f"v(bl{c})"][msk], label="BL"); ax[1, c].plot(ns, w[f"v(blb{c})"][msk], label="BLB")
        ax[1, c].axhline(p.vref, color="k", lw=.6, ls=":", label="Vref")
        for r in (0, 1):
            ax[2, c].plot(ns, w[f"v(q{r}_{c})"][msk], label=f"Q{r}")
            ax[2, c].plot(ns, w[f"v(qb{r}_{c})"][msk], ls="--", label=f"QB{r}")
        ax[0, c].set_title(f"A={x} B={y}: AND={m['sa_and'][c]} NOR={m['sa_nor'][c]}")
        for a_ in ax[:, c]:
            a_.grid(alpha=.3); a_.legend(fontsize=6, loc="lower left")
        ax[2, c].set_xlabel("ns")
    ax[0, 0].set_ylabel("WL / SAE (V)"); ax[1, 0].set_ylabel("bitlines (V)"); ax[2, 0].set_ylabel("storage nodes (V)")
    fig.suptitle(f"Two-row activation ({label}): VWL={p.vwl} V, t_wl={p.t_wl*1e9:.2f} ns, "
                 f"C_BL={p.c_bl*1e15:.0f} fF, Vref={p.vref:.3f} V, {p.corner} {p.temp}C")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, f"cim2_waveforms_{label}.png"), dpi=110)
    ok = (not mism) and m["sense_correct"] and retained and reads_ok
    return {"params": vars(p), "program": T.program_text(prog), "v0_mismatches": mism,
            "metrics": m, "sources_retained": retained, "readback_correct": reads_ok, "pass": bool(ok)}


def main():
    os.makedirs(PLOTS, exist_ok=True)
    out = {"nominal": run(T.Params(), "nominal"), "operating_point": run(operating_point(), "op")}
    print(S.save_json("cim2.json", out))
    for k, r in out.items():
        m = r["metrics"]
        print(f"{k}: pass={r['pass']} AND={m['sa_and']} NOR={m['sa_nor']} "
              f"margin_and={m['margin_and']:.3f} margin_nor={m['margin_nor']:.3f} "
              f"guard={min(m['guard_and'], m['guard_nor']):.3f} disturb={m['disturb_max']:.3f} "
              f"retained={r['sources_retained']} E/col={m['energy']['total']*1e15:.1f} fJ "
              f"lat={m['latency']*1e12:.0f} ps")
    return 0 if all(r["pass"] for r in out.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
