"""make spice-cell: conventional 6T SRAM behaviour on SG13G2.

A. Static metrics (DC): hold SNM, read SNM (butterfly, Seevinck method), write
   trip point (BL ramp with WL on).
B. Transient through real periphery (precharge, WL driver, write driver, sense
   amps): write 1 / write 0, hold, read 1 / read 0 on two rows of one column,
   checked against V0. Cells power up holding the complement of the data first
   written, so every write must flip the cell.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

import column_tb as T             # noqa: E402
import simlib as S                # noqa: E402
from cim.isa import CLEAR_TAG, READ, WRITE   # noqa: E402

PLOTS = os.path.join(S.RESULTS, "plots")


def butterfly(p, wl_on, corner="tt", temp=27):
    cell = f"wpd={p.wpd} wpu={p.wpu} wax={p.wax} l={p.l}"
    body = f"""
Vdd vdd 0 {p.vdd}
Vwl wl 0 {p.vdd if wl_on else 0}
Vbl bl 0 {p.vdd}
Vin in 0 0
XH in out bl wl vdd 0 sram6t_half {cell}
"""
    r = S.run(body, f"dc Vin 0 {p.vdd} 0.002", ["v(out)"], tag="bfly", corner=corner, temp=temp)
    return r["v-sweep"], r["v(out)"]


def snm(x, y):
    """Seevinck SNM for a symmetric cell: VTC y=f(x) and its mirror x=f(y)."""
    s2 = np.sqrt(2)
    # rotate by 45 degrees so both curves are single-valued in u (VTC is monotonic)
    ua, va = (x - y) / s2, (x + y) / s2          # curve A: points (x, f(x))
    ub, vb = (y - x) / s2, (x + y) / s2          # mirrored curve B: points (f(x), x)
    oa, ob = np.argsort(ua), np.argsort(ub)
    u = np.linspace(max(ua.min(), ub.min()), min(ua.max(), ub.max()), 2000)
    d = np.interp(u, ua[oa], va[oa]) - np.interp(u, ub[ob], vb[ob])
    return float(min(d.max(), (-d).max()) / s2)


def write_trip(p, corner="tt", temp=27):
    """Cell holds Q=1; WL=VDD, BLB=VDD; BL ramps VDD->0. Trip = BL voltage when Q crosses QB."""
    cell = f"wpd={p.wpd} wpu={p.wpu} wax={p.wax} l={p.l}"
    body = f"""
Vdd vdd 0 {p.vdd}
Vwl wl 0 {p.vdd}
Vblb blb 0 {p.vdd}
Vbl bl 0 PWL(0 {p.vdd} 1n {p.vdd} 21n 0)
XC bl blb wl q qb vdd 0 sram6t {cell}
.ic v(q)={p.vdd} v(qb)=0
"""
    r = S.run(body, "tran 10p 22n", ["v(q)", "v(qb)", "v(bl)"], tag="wtrip", corner=corner, temp=temp)
    tc = S.cross(r["time"], r["v(q)"] - r["v(qb)"], 0.0, rising=False)
    return None if tc is None else S.at(r["time"], r["v(bl)"], tc)


def static_metrics(p):
    out = {}
    for corner in S.CORNERS:
        x, y = butterfly(p, False, corner)
        xr, yr = butterfly(p, True, corner)
        out[corner] = {"hold_snm_V": snm(x, y), "read_snm_V": snm(xr, yr),
                       "write_trip_V": write_trip(p, corner)}
        if corner == "tt":
            curves = (x, y, xr, yr)
    return out, curves


def transient(p):
    prog = [WRITE(0, [1]), WRITE(1, [0]), CLEAR_TAG(), CLEAR_TAG(),     # 2 hold cycles
            READ(0), READ(1),
            WRITE(0, [0]), WRITE(1, [1]), CLEAR_TAG(),
            READ(0), READ(1)]
    ic = {(0, 0): 0, (1, 0): 1}       # complement of first written data
    w, sch = T.simulate(prog, 2, 1, p=p, ic_mem=ic, tag="cell_tr")
    st = T.decode(w, sch, 2, 1)
    mism = T.compare_v0(st, prog, 2, 1, ic)
    t = w["time"]
    writes, reads = [], []
    for cy in sch.cycles:
        r = cy.rows[0] if cy.rows else None
        if cy.kind == "write":
            q, qb = w[f"v(q{r}_0)"], w[f"v(qb{r}_0)"]
            target = prog[cy.instr_index].data[0]
            d = (q - qb) if target else (qb - q)
            tc = S.cross(t, d, 0.0, True, after=cy.t_eval0)
            t_wl50 = S.cross(t, w[f"v(wl{r})"], p.vwl / 2, True, after=cy.t0)
            e, pk = T.cycle_energy(w, sch, cy, 1)
            writes.append({"row": r, "data": target,
                           "flip_time_ps": None if tc is None or tc > cy.t1 else (tc - t_wl50) * 1e12,
                           "energy_fJ": e["total"] * 1e15})
        elif cy.kind == "compute":
            stored = st[cy.instr_index]["mem"][r][0]
            m = T.compute_metrics(w, sch, cy, [(stored,)], 1)
            reads.append({"row": r, "stored": stored,
                          "bl_diff_at_sense_V": abs(m["v_bl"][0] - m["v_blb"][0]),
                          "sa_and": m["sa_and"][0], "sa_nor": m["sa_nor"][0],
                          "read_disturb_V": m["disturb_max"], "sa_delay_ps": m["sa_delay"] * 1e12,
                          "energy_fJ": m["energy"]["total"] * 1e15})
    fig, ax = plt.subplots(4, 1, figsize=(10, 8), sharex=True)
    ns = t * 1e9
    ax[0].plot(ns, w["v(wl0)"], label="WL0"); ax[0].plot(ns, w["v(wl1)"], label="WL1")
    ax[0].plot(ns, w["v(pchb)"], ":", label="PCHB")
    ax[1].plot(ns, w["v(bl0)"], label="BL"); ax[1].plot(ns, w["v(blb0)"], label="BLB")
    ax[2].plot(ns, w["v(q0_0)"], label="Q row0"); ax[2].plot(ns, w["v(q1_0)"], label="Q row1")
    ax[3].plot(ns, w["v(s_and0)"], label="SA(BL)"); ax[3].plot(ns, w["v(s_nor0)"], label="SA(BLB)")
    ax[3].plot(ns, w["v(res0)"], "--", label="RES")
    for cy in sch.cycles:
        ax[0].text((cy.t0 + 0.2e-9) * 1e9, 1.3, cy.op.replace("CLEAR_TAG", "hold"), fontsize=7)
    for a in ax:
        a.legend(loc="right", fontsize=7); a.set_ylabel("V"); a.grid(alpha=.3)
    ax[-1].set_xlabel("time (ns)")
    fig.suptitle("6T SRAM write / hold / read, SG13G2 tt 27C, VDD=1.2V")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "cell_rw_waveforms.png"), dpi=120)
    return {"program": T.program_text(prog), "v0_mismatches": mism, "writes": writes, "reads": reads}


def main():
    os.makedirs(PLOTS, exist_ok=True)
    p = T.Params()
    stat, (x, y, xr, yr) = static_metrics(p)
    fig, ax = plt.subplots(1, 2, figsize=(9, 4.3))
    for a, (u, v), title in ((ax[0], (x, y), "hold"), (ax[1], (xr, yr), "read")):
        a.plot(u, v, label="VTC"); a.plot(v, u, label="mirror")
        a.set_title(f"{title} butterfly, SNM={snm(u, v) * 1e3:.0f} mV"); a.set_xlabel("Q (V)")
        a.set_ylabel("QB (V)"); a.grid(alpha=.3); a.set_aspect("equal")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "cell_butterfly.png"), dpi=120)
    tr = transient(p)
    ok = (not tr["v0_mismatches"] and all(w["flip_time_ps"] for w in tr["writes"])
          and all(r["sa_and"] == r["stored"] and r["sa_nor"] != r["stored"] for r in tr["reads"])
          and all(v["hold_snm_V"] > 0 and v["read_snm_V"] > 0 for v in stat.values()))
    res = {"params": vars(p), "static": stat, "transient": tr, "pass": bool(ok)}
    print(S.save_json("cell.json", res))
    print("static:", {k: {kk: round(vv, 3) for kk, vv in v.items()} for k, v in stat.items()})
    for wr in tr["writes"]:
        print("write", wr)
    for rd in tr["reads"]:
        print("read ", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in rd.items()})
    print("V0 mismatches:", tr["v0_mismatches"], " PASS" if ok else " FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
