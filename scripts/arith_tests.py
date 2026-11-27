"""make spice-arith: 4-bit bit-serial addition on a 12-row transistor-level column array.

Rows 0-3 = A (LSB first), 4-7 = B, 8-11 = S. One column per test case.
Representative run: operands are loaded with WRITE instructions (cells power up
at the complement), then the V0 kernel sequence runs:
    CLEAR_CARRY ; ADD_BIT A_k, B_k ; WRITE_RESULT S_k   (k = 0..3)
The sum rows start at the complement of the expected result.
Every instruction is compared with V0; final sums are decoded and compared with
cim.kernels.add_unsigned on the V0 model.

--exhaustive: all 256 operand pairs (32 simulations x 8 columns, operands
preloaded as initial state, writes already verified by the representative run).
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402

import column_tb as T             # noqa: E402
import simlib as S                # noqa: E402
from cim import CIMBank, kernels  # noqa: E402
from cim.encoding import decode_unsigned, encode_unsigned   # noqa: E402
from cim.isa import ADD_BIT, CLEAR_CARRY, WRITE, WRITE_RESULT   # noqa: E402
from cim_tests import operating_point   # noqa: E402

W = 4
CASES = [(0, 0), (3, 4), (7, 9), (15, 1), (15, 15), (5, 10), (8, 8), (1, 15)]
PLOTS = os.path.join(S.RESULTS, "plots")


def kernel():
    prog = [CLEAR_CARRY()]
    for k in range(W):
        prog += [ADD_BIT(k, W + k), WRITE_RESULT(2 * W + k)]
    return prog


def v0_sums(cases):
    bank = CIMBank(rows=3 * W, cols=len(cases))
    bank.load_planes(0, encode_unsigned([a for a, _ in cases], W))
    bank.load_planes(W, encode_unsigned([b for _, b in cases], W))
    kernels.add_unsigned(bank, 0, W, 2 * W, W)
    return decode_unsigned(bank.mem.extract_planes(2 * W, W)), list(bank.units.carry)


def setup(cases, load_with_writes):
    n = len(cases)
    a_pl = encode_unsigned([a for a, _ in cases], W)
    b_pl = encode_unsigned([b for _, b in cases], W)
    s_pl = encode_unsigned([(a + b) % 16 for a, b in cases], W)
    ic = {}
    for k in range(W):
        for c in range(n):
            if load_with_writes:
                ic[(k, c)], ic[(W + k, c)] = 1 - a_pl[k][c], 1 - b_pl[k][c]
            else:
                ic[(k, c)], ic[(W + k, c)] = a_pl[k][c], b_pl[k][c]
            ic[(2 * W + k, c)] = 1 - s_pl[k][c]
    prog = []
    if load_with_writes:
        prog += [WRITE(k, a_pl[k]) for k in range(W)] + [WRITE(W + k, b_pl[k]) for k in range(W)]
    return prog + kernel(), ic


def run(cases, p, load_with_writes, tag):
    prog, ic = setup(cases, load_with_writes)
    n = len(cases)
    w, sch = T.simulate(prog, 3 * W, n, p=p, ic_mem=ic, ic_latch={"res": 0, "car": 1, "tag": 0}, tag=tag)
    st = T.decode(w, sch, 3 * W, n)
    raw = T.compare_v0(st, prog, 3 * W, n, ic)
    # The carry latch deliberately powers up at 1 (V0 resets to 0) so that CLEAR_CARRY
    # has to act. Before CLEAR_CARRY the carry state is undefined, so it is not compared.
    k_clr = next(i for i, ins in enumerate(prog) if ins.op == "CLEAR_CARRY")
    expected = [m for m in raw if m["field"] == "car" and m["i"] < k_clr]
    mism = [m for m in raw if m not in expected]
    mem = st[-1]["mem"]
    sums = decode_unsigned(mem[2 * W:3 * W])
    gold, gold_c = v0_sums(cases)
    return w, sch, prog, st, {"cases": cases, "spice_sum": sums, "v0_sum": gold,
                              "spice_carry_out": st[-1]["car"], "v0_carry_out": gold_c,
                              "operands_preserved": decode_unsigned(mem[0:W]) == [a for a, _ in cases]
                              and decode_unsigned(mem[W:2 * W]) == [b for _, b in cases],
                              "v0_mismatches": mism,
                              "excluded_powerup_carry_differences": len(expected)}


def kernel_cost(w, sch, n):
    cyc = [c for c in sch.cycles if c.op in ("CLEAR_CARRY", "ADD_BIT", "WRITE_RESULT")]
    tot = {}
    for cy in cyc:
        e, _ = T.cycle_energy(w, sch, cy, n)
        for k, v in e.items():
            tot[k] = tot.get(k, 0.0) + v * 1e15
    return {"cycles": len(cyc), "time_ns": len(cyc) * sch.p.t_cycle * 1e9, "energy_fJ_per_col": tot}


def plot(w, sch, st, cases):
    t = w["time"] * 1e9
    k0 = next(i for i, c in enumerate(sch.cycles) if c.op == "CLEAR_CARRY")
    t0 = sch.cycles[k0].t0 * 1e9
    m = t >= t0 - 0.5
    cols = [3, 4]                       # 15+1, 15+15
    fig, ax = plt.subplots(5, 1, figsize=(12, 10), sharex=True)
    for r in range(W):
        ax[0].plot(t[m], w[f"v(wl{r})"][m] + 0 * r, label=f"WL A{r}")
        ax[0].plot(t[m], w[f"v(wl{2*W+r})"][m], "--", label=f"WL S{r}")
    for c in cols:
        a, b = cases[c]
        ax[1].plot(t[m], w[f"v(bl{c})"][m], label=f"BL col{c} ({a}+{b})")
        ax[2].plot(t[m], w[f"v(car{c})"][m], label=f"CAR col{c}")
        ax[2].plot(t[m], w[f"v(res{c})"][m], "--", label=f"RES col{c}")
        for r in range(W):
            ax[3 + (c == cols[1])].plot(t[m], w[f"v(q{2*W+r}_{c})"][m] + 1.4 * r, label=f"S{r}")
        ax[3 + (c == cols[1])].set_ylabel(f"S rows col{c}\n({a}+{b}), offset")
    for cy in sch.cycles[k0:]:
        ax[0].text(cy.t0 * 1e9 + 0.1, 1.25, cy.op.replace("WRITE_RESULT", "WR").replace("ADD_BIT", "ADD"), fontsize=7)
    for a_ in ax:
        a_.grid(alpha=.3); a_.legend(fontsize=6, loc="right", ncol=2)
    ax[-1].set_xlabel("time (ns)")
    fig.suptitle("Bit-serial 4-bit addition on the SG13G2 6T column (V0 instruction sequence)")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "arith_waveforms.png"), dpi=110)


def main():
    os.makedirs(PLOTS, exist_ok=True)
    p = operating_point()
    w, sch, prog, st, rep = run(CASES, p, True, "arith")
    plot(w, sch, st, CASES)
    rep["kernel_cost"] = kernel_cost(w, sch, len(CASES))
    rep["program"] = T.program_text(prog)
    rep["trace"] = [{"instr": txt, "res": s["res"], "car": s["car"]}
                    for txt, s in zip(rep["program"], st)][-(2 * W + 1):]
    ok = (rep["spice_sum"] == rep["v0_sum"] and rep["spice_carry_out"] == rep["v0_carry_out"]
          and not rep["v0_mismatches"] and rep["operands_preserved"])
    out = {"params": vars(p), "representative": rep, "pass": bool(ok)}
    if "--exhaustive" in sys.argv:
        pairs = [(a, b) for a in range(16) for b in range(16)]
        groups = [pairs[i:i + 8] for i in range(0, 256, 8)]
        from concurrent.futures import ThreadPoolExecutor
        # each 12x8 simulation needs several hundred MB; 20 at once exhausted 14 GB RAM
        with ThreadPoolExecutor(int(os.environ.get("CIM_WORKERS", 8))) as ex:
            rs = list(ex.map(lambda g: run(g, p, False, "arithx")[4], groups))
        bad = [(c, s, g) for r in rs for c, s, g in zip(r["cases"], r["spice_sum"], r["v0_sum"]) if s != g]
        bad_c = sum(r["spice_carry_out"] != r["v0_carry_out"] for r in rs)
        out["exhaustive"] = {"pairs": 256, "simulations": len(groups), "sum_mismatches": bad,
                             "carry_mismatch_groups": bad_c,
                             "v0_state_mismatches": sum(len(r["v0_mismatches"]) for r in rs)}
        out["pass"] = bool(out["pass"] and not bad and bad_c == 0)
    print(S.save_json("arith.json" if "--exhaustive" not in sys.argv else "arith_exhaustive.json", out))
    print("cases     ", rep["cases"])
    print("SPICE sum ", rep["spice_sum"], " carry", rep["spice_carry_out"])
    print("V0 sum    ", rep["v0_sum"], " carry", rep["v0_carry_out"])
    print("V0 state mismatches:", len(rep["v0_mismatches"]), " operands preserved:", rep["operands_preserved"])
    print("kernel cost:", rep["kernel_cost"])
    if "exhaustive" in out:
        print("exhaustive:", out["exhaustive"])
    print("PASS" if out["pass"] else "FAIL")
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
