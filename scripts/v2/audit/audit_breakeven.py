"""Break-even conditions of architecture I against the conventional baselines (TT 1.2 V 27 C).
Builds on audit_compare.py; every row states the evidence of both sides.

Studies (one row per parameter value):
  utilization     fraction u of the C columns holding useful lanes (I: every column senses and
                  computes on every command; conventional: only useful words are accessed)
  precision       W = 1 ... 32, add and xor
  bus_width       B = 32 ... 512 (foundry banked B2, dual-port B3) vs I latency / throughput / mm2
  reuse           accumulate: K repeated uses of the same operand (B5 / B6 keep it in a register)
  depth           Boolean expression of d two-input stages (I writes every intermediate back)
  distance        bus length L (foundry B1)
  layout          bit-plane conversion: data arriving word-wise must be transposed into W row writes
                  (and read out with W READs) before / after I can compute
  normalization   equal storage capacity, equal area, equal throughput
B6-lean (ANALYTICAL from measured): the ALU at the sense amplifiers without operand / result
registers: the measured dedicated datapath (conv_add / conv_xor) minus its flip-flop clock and
data energy (idle energy per flip-flop x 1.5).

  python3 audit_breakeven.py -> characterization/audit_break_even.csv
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit_compare as AC                        # noqa: E402

FF_IDLE = None


def lean_alu(en, op, W):
    """Combinational energy (fJ) of a W-bit add / xor at the sense amplifiers (no registers)."""
    ff_e = en[("conv_alu", 8, "idle")] / 35.0            # measured idle energy per flip-flop per cycle
    tab = {("ADD", 4): ("conv_add", 4, 12), ("ADD", 8): ("conv_add", 8, 24), ("ADD", 16): ("conv_add", 16, 48),
           ("ADD", 32): ("conv_add", 32, 96), ("XOR", 8): ("conv_xor", 8, 24), ("XOR", 32): ("conv_xor", 32, 96)}
    key = (op, W) if (op, W) in tab else (op, 8 if W <= 8 else 32)
    mod, w, nff = tab[key]
    e = en[(mod, w, op)] - nff * ff_e * 1.5
    return max(e, 0.0) * W / w


def main():
    P = AC.load_cim()
    wl = AC.wl_curve()
    ctl = AC.ctl_slope()
    S, syn, en = AC.load_conv()
    same = AC.same_methodology(P)
    rows = []

    def cim(kname, W, C=64, arch="I"):
        E, T = AC.CIM(arch, P, wl, ctl, C).run(AC.cim_program(kname, W))
        return E, T

    def b6lean(kname, W, N):
        rd, wr, nalu, op = AC.conv_counts(kname, W, "reg")
        e = N * W * (rd * same["read_fJ_per_bit"] + wr * same["write_fJ_per_bit"]) + N * nalu * lean_alu(en, op, W)
        t = (N * W / 64) * (rd + wr) * same["cycle_ns"]
        return e, t

    def add(study, param, metric, i, base, bval, ev):
        rows.append({"study": study, "parameter": param, "metric": metric, "I": round(i, 2), "baseline": base,
                     "baseline_value": round(bval, 2), "ratio_baseline_over_I": round(bval / i, 3) if i else None,
                     "I_better": bool(bval > i) if metric.startswith(("energy", "latency", "EDP", "subarrays")) else bool(bval < i),
                     "evidence": ev})

    C = 64
    EV = "I: measured per command + extrapolation; baseline: "
    # ---- utilization (useful lanes u * C)
    for kname, W in (("add", 8), ("xor", 8), ("add", 32)):
        Ei, Ti = cim(kname, W)
        for u in (1.0, 0.75, 0.5, 0.25, 0.125, 1 / 64):
            n = max(1, round(u * C))
            for base in ("B6", "B6-lean"):
                if base == "B6":
                    r = AC.conv_kernel("B6", kname, W, n, C, S, syn, en, same)
                    eb = r["energy_fJ"] / n
                else:
                    eb = b6lean(kname, W, n)[0] / n
                add("utilization", f"{kname}{W} u={u:.3f}", "energy_fJ_per_useful_element", Ei / n, base, eb,
                    EV + ("same-methodology estimate" if base == "B6" else "analytical lean ALU"))
            r = AC.conv_kernel("B2", kname, W, n, 512, S, syn, en, same)
            add("utilization", f"{kname}{W} u={u:.3f}", "energy_fJ_per_useful_element", Ei / n, "B2(512b)",
                r["energy_fJ"] / n, EV + "foundry Liberty")
    # ---- precision
    for kname in ("add", "xor"):
        for W in (1, 4, 8, 16, 32):
            Ei, Ti = cim(kname, W)
            for base in ("B6", "B6-lean", "B1"):
                if base == "B6-lean":
                    eb, tb = b6lean(kname, W, C)
                else:
                    r = AC.conv_kernel(base, kname, W, C, 64 if base == "B1" else C, S, syn, en, same)
                    eb, tb = r["energy_fJ"], r["latency_ns"]
                add("precision", f"{kname} W={W}", "energy_fJ_per_element", Ei / C, base, eb / C, EV + base)
                add("precision", f"{kname} W={W}", "latency_ns", Ti, base, tb, EV + base)
    # ---- bus width (foundry banked / dual-port): latency and throughput per mm2
    aI = AC.cim_area("I", 128, C)
    Ei, Ti = cim("add", 8)
    for B in (32, 64, 128, 256, 512, 1024):
        for base in ("B1", "B2", "B3"):
            r = AC.conv_kernel(base, "add", 8, C, B, S, syn, en, same)
            add("bus_width", f"add8 B={B}", "latency_ns", Ti, base, r["latency_ns"], EV + "foundry Liberty")
            add("bus_width", f"add8 B={B}", "throughput_per_mm2", C / Ti / (aI * 1e-6), base,
                C / r["latency_ns"] / (r["area_um2"] * 1e-6), EV + "foundry Liberty + synthesis area")
    # ---- operand reuse (accumulate K times)
    for K in (1, 2, 4, 8, 16, 32):
        prog = []
        m = AC.Machine(rows=256, cols=4)
        L = AC.K.Layout(256)
        L.init(m, 0)
        n0 = len(m.program)
        a, d = L.alloc("a", 8), L.alloc("d", 8)
        for _ in range(K):
            AC.K.add(m, L, d, a, d, 0)
        prog = [x for _, x in m.program[n0:]]
        Ei, Ti = AC.CIM("I", P, wl, ctl, C).run(prog)
        for base, mode in (("B5", "reuse"), ("B6-lean", "reuse")):
            rd, wr, nalu, op = AC.conv_counts("accumulate", 8, mode, K=K)
            if base == "B6-lean":
                eb = C * 8 * (rd * same["read_fJ_per_bit"] + wr * same["write_fJ_per_bit"]) + C * nalu * lean_alu(en, "ADD", 8)
            else:
                mac = S["RM_IHPSG13_1P_256x64_c2_bm_bist"]
                eb = (C * 8 / 64) * (rd * mac["read_pJ_per_access"] + wr * mac["write_pJ_per_access"]) * 1e3 + \
                    C * nalu * AC.alu_energy(en, "ADD", 8)
            add("operand_reuse", f"accumulate K={K}", "energy_fJ_per_element", Ei / C, base, eb / C,
                EV + ("analytical lean ALU" if base == "B6-lean" else "foundry Liberty"))
    # ---- intermediate-result depth: chain of d two-input ops on 1-bit lanes
    for depth in (1, 2, 3, 4, 8):
        prog = []
        for k in range(depth):
            prog += [AC.I.LOGIC("AND" if k % 2 else "XOR", 0 if k == 0 else 10, 1 + k)]
            prog += [AC.I.WRITEBACK(10 if k < depth - 1 else 11)]
        Ei, Ti = AC.CIM("I", P, wl, ctl, C).run(prog)
        eb = C * ((depth + 1) * same["read_fJ_per_bit"] + 1 * same["write_fJ_per_bit"]) + C * depth * lean_alu(en, "XOR", 8) / 8
        add("intermediate_reuse", f"depth={depth}", "energy_fJ_per_element", Ei / C, "B6-lean", eb / C,
            EV + "analytical lean ALU (intermediates in registers)")
        tb = (depth + 2) * same["cycle_ns"]
        add("intermediate_reuse", f"depth={depth}", "latency_ns", Ti, "B6-lean", tb, EV + "analytical")
    # ---- data-movement distance (foundry B1, 64-bit bus)
    Ei, Ti = cim("add", 8)
    for L_um in (0, 100, 200, 500, 1000, 2000, 5000):
        r = AC.conv_kernel("B1", "add", 8, C, 64, S, syn, en, same, L_um=L_um)
        add("distance", f"add8 L={L_um}um", "energy_fJ_per_element", Ei / C, "B1", r["energy_fJ"] / C,
            EV + "foundry Liberty + analytical wire")
    # ---- bit-plane layout conversion for I (word-wise data in, results out)
    for W in (8, 32):
        Ei, Ti = cim("add", W)
        wr_e, wr_t = AC.CIM("I", P, wl, ctl, C).cmd(AC.I.WRITE(0, [0] * 4))
        rd_e, rd_t = AC.CIM("I", P, wl, ctl, C).cmd(AC.I.READ(0))
        conv_e = 2 * W * wr_e + W * rd_e
        conv_t = 2 * W * wr_t + W * rd_t
        eb, tb = b6lean("add", W, C)
        add("layout_conversion", f"add{W} with transpose in/out", "energy_fJ_per_element", (Ei + conv_e) / C,
            "B6-lean", eb / C, EV + "I incl. 2W row writes + W row reads; transpose buffer not counted")
        add("layout_conversion", f"add{W} with transpose in/out", "latency_ns", Ti + conv_t, "B6-lean", tb, EV + "analytical")
    # ---- normalization at 8-bit add
    Ei, Ti = cim("add", 8)
    aI = AC.cim_area("I", 128, C)
    # equal storage (8 kb): foundry 1P 256x32 x1 (8 kb) + 32-bit-wide SIMD ALU (4 x 8-bit lanes)
    m8 = S["RM_IHPSG13_1P_256x32_c2_bm_bist"]
    r = AC.conv_kernel("B1", "add", 8, C, 32, S, syn, en, same)
    add("normalization", "equal storage 8 kb (foundry 256x32, 32-bit SIMD)", "throughput_per_mm2", C / Ti / (aI * 1e-6),
        "B1", C / r["latency_ns"] / ((m8["area_um2"] + 4 * AC.alu_area(syn, 8) * 1.2) * 1e-6), EV + "foundry Liberty + synthesis")
    # equal area: the column-logic area of I (213 T / column) spent on 8-bit SIMD adders at the sense
    # amplifiers of a same-methodology array; throughput is the lower of the ALU rate and the memory
    # rate (2 reads + 1 write of 8 bits per element on one 64-bit row port, or three banks)
    col_logic = 64 * 213 * 2.87 * 1.2
    lanes_eq = col_logic / (AC.alu_area(syn, 8) * 1.2)
    alu_rate = lanes_eq / same["cycle_ns"]
    mem1 = (64 / 8) / (3 * same["cycle_ns"])
    mem3 = (64 / 8) / same["cycle_ns"]
    i_rate = C / Ti
    add("normalization", f"equal area: {lanes_eq:.0f} 8-bit adders, one 64-bit row port", "adds_per_ns", i_rate, "B6",
        min(alu_rate, mem1), "analytical (synthesis area, same-methodology SRAM cycle)")
    add("normalization", f"equal area: {lanes_eq:.0f} 8-bit adders, three banks", "adds_per_ns", i_rate, "B6x3",
        min(alu_rate, mem3), "analytical (three subarrays: memory area not equalized)")
    # equal throughput: I subarrays needed to match B2 at 512 bits
    r = AC.conv_kernel("B2", "add", 8, C, 512, S, syn, en, same)
    add("normalization", "equal throughput vs B2 512-bit (I: 64-column subarrays needed)", "subarrays_needed",
        (C / r["latency_ns"]) / (C / Ti), "B2", 1.0, EV + "foundry Liberty")
    with open(os.path.join(AC.CHAR, "audit_break_even.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(f"{r['study']:18s} {r['parameter']:42s} {r['metric']:30s} I {r['I']:10.1f} {r['baseline']:9s} "
              f"{r['baseline_value']:10.1f} x{r['ratio_baseline_over_I']}  I_better={r['I_better']}")


if __name__ == "__main__":
    main()
