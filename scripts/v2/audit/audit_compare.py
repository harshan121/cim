"""Architecture I versus conventional SRAM + ALU baselines (B0-B6) and architecture A on the
existing ISA: microbenchmarks, scaling and break-even (deterministic; TT 1.2 V 27 C).

Evidence used (labels as in docs/v2_audit_summary.md):
  CIM per-command energy  transistor-level measured, component split (audit_primitive_energy_tt.csv):
                          column-dependent part per column, 64-column wordline, shared decode /
                          row gates / control buffers / Vref
  CIM width scaling       wordline: measured split-WL curve (splitwl_scale.json); control-line
                          load per extra column: measured slope of width_macro.json (if present,
                          else the analytical gate-capacitance estimate E_CTL_EST)    -> EXTRAPOLATION
  CIM latency             transistor-level measured per command (4.0 ns sense, 2.1-2.2 ns write)
  CIM area                audit_area_breakdown.csv (analytical estimate from physical library data)
  foundry SRAM            physical library data (sram_macros.json: Liberty read / write energy,
                          area, clock-to-Q)
  same-methodology SRAM   ANALYTICAL ESTIMATE from measured components of architecture I's own
                          single-row READ / WRITE (precharge + one SA + one output flip-flop per
                          bit, wordline, decode, control): a conventional 6T array simulated with
                          exactly the CIM assumptions (schematic, estimated wire load)
  conventional ALU        transistor-level measured synthesized netlists (conv_energy.json) +
                          RTL synthesis area (conv_synth.json)
  bus / wires             ANALYTICAL: 0.15 fF/um (parasitics.json), activity 0.5, length L
Baselines (all allowed operand registers, pipelining, bit-parallel arithmetic; no intermediate
writebacks or extra accesses are imposed):
  B0  single-port SRAM (32-bit) + scalar 32-bit ALU, 1 access / cycle
  B1  single-port SRAM, bus B bits (k = B/64 macros in lockstep) + B-bit SIMD ALU
  B2  banked: A, B, Y in three banks -> 2 reads + 1 write per cycle (pipelined)
  B3  dual-port SRAM (2P macro) + SIMD ALU: 2 accesses / cycle
  B4  single-port SRAM, bit-plane layout + one bit-serial ALU per bit of the bus (= arch. F style)
  B5  B1 + operand / intermediate registers (reuse: intermediates never written back)
  B6  same-methodology SRAM with the ALU at the sense amplifiers (no bus, no I/O drivers),
      bus width = row width, 2 reads + 1 write per row operation
Equal-semantics kernels: N-element vectors of W-bit lanes, results written back to memory.

  python3 audit_compare.py -> characterization/audit_conventional_baselines.csv,
                              audit_kernel_comparison.csv, audit_break_even.csv
"""
import csv
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
from cim.v2 import isa as I                        # noqa: E402
from cim.v2 import kernels as K                    # noqa: E402
from cim.v2.machine import Machine                 # noqa: E402

AUD = os.path.join(REPO, "results", "v2", "audit")
CHAR = os.path.join(REPO, "characterization")
VDD = 1.2
C_WIRE = 0.15e-15           # F / um
ACT = 0.5
E_CTL_EST = 43.0            # fJ per extra column per sense command (gate-cap estimate, width_macro.py loads)


# ---------------------------------------------------------------- CIM per-command cost model
def load_cim():
    P = {}
    for r in csv.DictReader(open(os.path.join(CHAR, "audit_primitive_energy_tt.csv"))):
        P[(r["arch"], r["kind"])] = {k: float(v) for k, v in r.items() if k not in ("arch", "kind", "evidence")}
    return P


def wl_curve():
    """WL energy per line vs columns (TT): I measured split WL, A measured 0.75-VDD WL."""
    I_ = {r["cols"]: r["wl_energy_fJ"] for r in json.load(open(os.path.join(AUD, "splitwl_scale.json")))
          if r["corner"] == "tt"}
    A_ = {r["cols"]: r["energy_fJ"] for r in json.load(open(os.path.expanduser(
        "~/cim-v0/results/v2/premc/scale_wl_r0.75.json"))) if r["corner"] == "tt"}
    return {"I": I_, "A": A_}


def interp(d, x):
    ks = sorted(d)
    if x <= ks[0]:
        return d[ks[0]] * x / ks[0] if x < ks[0] else d[ks[0]]
    for a, b in zip(ks, ks[1:]):
        if a <= x <= b:
            return d[a] + (d[b] - d[a]) * (x - a) / (b - a)
    a, b = ks[-2], ks[-1]
    return d[b] + (d[b] - d[a]) / (b - a) * (x - b)


def ctl_slope():
    p = os.path.join(AUD, "width_macro.json")
    if not os.path.exists(p):
        return None
    R = {(r["config"], r["corner"]): r for r in json.load(open(p))}
    a, b = R.get(("base_wl64_ctl4", "ss")), R.get(("wl64_ctl64", "ss"))
    if not a or not b or not a.get("per_op") or not b.get("per_op"):
        return None
    out = {}
    for k in a["per_op"]:
        if k in b["per_op"]:
            out[k] = (b["per_op"][k]["energy_fJ"] - a["per_op"][k]["energy_fJ"]) / 60.0
    return out


def kind(ins):
    op = ins.op
    two = (op == "ADD_BIT") or (op in ("LOGIC", "TAG_SET") and ins.fn in I.TWO_INPUT_FNS and ins.b is not None)
    if op == "LOGIC":
        return f"LOGIC_{ins.fn}" + ("_2row" if two else "_1row")
    if op == "TAG_SET":
        return "TAG_SET_" + ins.src + ("_2row" if two else "")
    if op in ("WRITEBACK", "MOVE", "BROADCAST", "WRITE"):
        return op + ("_masked" if ins.mask is not None else "")
    if op == "CARRY_SET":
        return f"CARRY_SET_{ins.imm}"
    return op + ("_2row" if two else "")


class CIM:
    def __init__(self, arch, P, wl, ctl, cols):
        self.a, self.P, self.wl, self.ctl, self.C = arch, P, wl, ctl, cols

    def cmd(self, ins):
        k = kind(ins)
        p = self.P.get((self.a, k))
        if p is None:                                      # fall back to the closest measured kind
            base = k.replace("_masked", "")
            p = self.P.get((self.a, base)) or self.P.get((self.a, "LOGIC_AND_2row" if "2row" in k else "READ"))
        f = interp(self.wl[self.a], self.C) / self.wl[self.a][64]
        e_ctl = E_CTL_EST
        if self.ctl:
            key = {"ADD_BIT": "ADD_BIT_2row"}.get(ins.op, None)
            e_ctl = max(0.0, self.ctl.get(key or "ADD_BIT_2row", E_CTL_EST))
        sense = ins.op in ("READ", "LOGIC", "ADD_BIT", "CARRY_GET", "TAG_SET", "MOVE") or (ins.op == "CARRY_SET" and ins.imm)
        e = self.C * p["column_dependent_fJ_per_col"] + p["wordline_fJ_64col_row"] * f + p["shared_fJ"] + \
            (self.C - 4) * e_ctl * (1.0 if sense else 0.6)
        return e, p["time_ns"]

    def run(self, prog):
        E = T = 0.0
        for ins in prog:
            e, t = self.cmd(ins)
            E += e
            T += t
        return E, T


# ---------------------------------------------------------------- conventional components
def load_conv():
    S = {r["macro"]: r for r in json.load(open(os.path.join(AUD, "sram_macros.json")))}
    syn = json.load(open(os.path.join(AUD, "conv_synth.json")))["configs"]
    en = {}
    p = os.path.join(AUD, "conv_energy.json")
    if os.path.exists(p):
        for r in json.load(open(p)):
            en[(r["module"], r["W"], r["op"])] = r["energy_fJ_per_cycle_mean"]
    return S, syn, en


C_CLK_PIN, C_D_PIN = 2.77e-15, 1.42e-15     # sg13g2_dfrbpq_1 CLK / D pin capacitance (Liberty)


def alu_energy(en, op, W, syn=None):
    """fJ per W-bit operation of a registered SIMD lane (conv_alu: operand + result registers,
    op mux). TL-measured at W = 8 and 32 (per-bit value of W = 8 below 8 bits, linear between),
    plus an ANALYTICAL correction for what the ideal testbench sources supply: every flip-flop
    clock pin with an equal clock-tree allowance (2 x C_clk V^2 per cycle) and the operand input
    pins (activity 0.5)."""
    m = {"AND": "AND", "OR": "OR", "XOR": "XOR", "ADD": "ADD", "SUB": "SUB", "GE": "GE", "SELECT": "SELECT"}[op]
    e8, e32 = en.get(("conv_alu", 8, m)), en.get(("conv_alu", 32, m))
    if e8 is None or e32 is None:
        return None
    e = e8 * W / 8 if W <= 8 else e8 + (e32 - e8) * (W - 8) / 24.0
    nff = (35 if W <= 8 else 35 + (131 - 35) * (W - 8) / 24) * (W / 8 if W < 8 else 1)
    corr = nff * 2 * C_CLK_PIN * VDD ** 2 * 1e15 + 3 * W * 0.5 * C_D_PIN * VDD ** 2 * 1e15
    return e + corr


def alu_area(syn, W):
    a8, a32 = syn["conv_alu_W8"]["cell_area_um2"], syn["conv_alu_W32"]["cell_area_um2"]
    return a8 + (a32 - a8) * (W - 8) / 24.0


def bus_e(bits, L_um):
    return bits * ACT * C_WIRE * L_um * VDD ** 2 * 1e15


# ---------------------------------------------------------------- workloads (identical semantics)
def cim_program(kname, W, extra=None):
    m = Machine(rows=256, cols=4)
    L = K.Layout(256)
    L.init(m, 0)
    n0 = len(m.program)
    a, b, d = L.alloc("a", W), L.alloc("b", W), L.alloc("d", 2 * W if kname == "multiply" else W)
    if kname == "xor":
        K.logic(m, "XOR", a, b, d, 0)
    elif kname == "add":
        K.add(m, L, a, b, d, 0)
    elif kname == "sub":
        K.sub(m, L, a, b, d, L.row("t"), 0)
    elif kname == "compare_ge":
        K.compare_ge(m, L, a, b, L.row("t"), bank=0)
        m.execute(I.CARRY_GET(), 0)
        m.execute(I.WRITEBACK(d[0]), 0)
    elif kname == "multiply":
        K.multiply(m, L, a, b, d, bank=0)
    elif kname == "masked_add":                     # d <- d + a where m (TAG predication)
        mr = L.row("m")
        m.execute(I.TAG_SET("COPY", mr), 0)
        K.add(m, L, d, a, d, 0, mask="TAG")
    elif kname == "bool3":                          # d <- (a AND b) XOR (c OR e), per bit
        c, e = L.alloc("c", W), L.alloc("e", W)
        t1, t2 = L.row("t1"), L.row("t2")
        for k in range(W):
            m.execute(I.LOGIC("AND", a[k], b[k]), 0); m.execute(I.WRITEBACK(t1), 0)
            m.execute(I.LOGIC("OR", c[k], e[k]), 0); m.execute(I.WRITEBACK(t2), 0)
            m.execute(I.LOGIC("XOR", t1, t2), 0); m.execute(I.WRITEBACK(d[k]), 0)
    elif kname == "accumulate":                     # d <- d + a, repeated R times (operand reuse)
        for _ in range(extra or 8):
            K.add(m, L, d, a, d, 0)
    else:
        raise KeyError(kname)
    return [ins for _, ins in m.program[n0:]]


# conventional per-element operation counts (operand words read, result words written, W-bit ALU ops)
#   reg    intermediates of one kernel stay in registers; inputs are re-read on every use     (B0-B3, B6)
#   reuse  as reg, and operands reused across iterations stay in registers                     (B5)
#   m2m    every primitive result is written to memory (bit-serial unit with only carry state) (B4)
def conv_counts(kname, W, mode="reg", K=8):
    t = {"xor": ((2, 1, 1),) * 3, "add": ((2, 1, 1),) * 3, "sub": ((2, 1, 1),) * 3,
         "compare_ge": ((2, 1 / W, 1),) * 3,
         "multiply": ((2, 2, 2 * W), (2, 2, 2 * W), (1 + 3 * W, 2 * W, 2 * W)),
         "masked_add": ((3 + 1 / W, 1, 2),) * 3,
         "bool3": ((4, 1, 3), (4, 1, 3), (6, 3, 3)),
         "accumulate": ((K + 1, 1, K), (2, 1, K), (2 * K, K, K))}[kname]
    r = t[{"reg": 0, "reuse": 1, "m2m": 2}[mode]]
    op = {"xor": "XOR", "add": "ADD", "sub": "SUB", "compare_ge": "GE", "multiply": "ADD", "masked_add": "ADD",
          "bool3": "XOR", "accumulate": "ADD"}[kname]
    return r[0], r[1], r[2], op


def conv_kernel(base, kname, W, N, B, S, syn, en, same, L_um=200.0):
    """Energy (fJ), latency (ns) and area (um2) of N elements of W bits on baseline `base`."""
    mode = {"B4": "m2m", "B5": "reuse"}.get(base, "reg")
    rd, wr, nalu, op = conv_counts(kname, W, mode)
    lanes = max(1, B // W)
    if base == "B0":                                 # scalar: one element per access, 32-bit ALU
        lanes = 1
    words = N * W / B if base != "B0" else N * max(1, math.ceil(W / 32))   # bus words per operand vector
    if base == "B6":
        e_rd, e_wr, t_cyc = same["read_fJ_per_bit"] * B, same["write_fJ_per_bit"] * B, same["cycle_ns"]
        bus = 0.0
        area_mem = same["area_um2"][N] if isinstance(same.get("area_um2"), dict) and N in same["area_um2"] else \
            same["area_um2_per_bit"] * same["capacity_bits"]
    else:
        mac = S["RM_IHPSG13_2P_256x32_c2_bm_bist"] if base == "B3" else (
            S["RM_IHPSG13_1P_1024x32_c2_bm_bist"] if base == "B0" else S["RM_IHPSG13_1P_256x64_c2_bm_bist"])
        k = max(1, B // mac["bits"])
        e_rd = k * mac["read_pJ_per_access"] * 1e3
        e_wr = k * mac["write_pJ_per_access"] * 1e3
        t_cyc = mac["clk_to_q_ns_wc_bc_tc"][2] + 0.5     # TT clock-to-Q + 0.5 ns setup / margin (estimate)
        bus = bus_e(B, L_um)
        nb = 3 if base == "B2" else 1
        area_mem = k * nb * mac["area_um2"]
    e_alu = alu_energy(en, op, W if base != "B0" else 32) or 0.0
    E = words * (rd * (e_rd + bus) + wr * (e_wr + bus)) + N * nalu * e_alu
    accesses = words * (rd + wr)
    if base in ("B0", "B1", "B4", "B5", "B6"):
        cycles = accesses                            # one access per cycle (single port)
    elif base == "B2":
        cycles = words * max(rd / 2, wr)             # 2 read banks + 1 write bank in parallel
    else:
        cycles = accesses / 2                        # dual port
    alu_cycles = N * nalu / lanes
    T = max(cycles, alu_cycles) * t_cyc
    if base == "B4":                                 # bit-serial: bit-plane rows, B bit-serial ALUs
        e_bs = en.get(("conv_bitserial", None, "bitserial"), 0.0)
        rows_rd, rows_wr = rd * W * N / B, wr * W * N / B          # bit-plane rows (m2m counts)
        e_bs = e_bs + 4 * 2 * C_CLK_PIN * VDD ** 2 * 1e15           # clock-pin correction, 4 flip-flops
        E = rows_rd * (e_rd + bus) + rows_wr * (e_wr + bus) + N * W * nalu * e_bs
        T = (rows_rd + rows_wr) * t_cyc
    area_alu = lanes * alu_area(syn, W) * 1.2 if base != "B4" else B * syn["conv_bitserial"]["cell_area_um2"] * 1.2
    area_bus = 0.0 if base == "B6" else B * 0.4 * L_um     # 0.4 um routing pitch per bit (estimate)
    return {"energy_fJ": E, "latency_ns": T, "area_um2": area_mem + area_alu + area_bus,
            "accesses": accesses, "alu_ops": N * nalu, "ext_transfers_bits": accesses * B}


def same_methodology(P):
    """Conventional 6T read / write per bit, built from architecture I's measured components."""
    r, w = P[("I", "READ")], P[("I", "WRITE")]
    cols = 4
    # per bit: precharge + one of the two SAs + one output flip-flop; wordline per 64-col row and
    # decode / control shared over a 64-bit row
    rd_col = (r["bl_precharge_fJ"] + r["sram_array_fJ"] + r["sense_amps_fJ"] / 2 + r["latches_fJ"] / 3) / cols
    wr_col = (w["bl_precharge_fJ"] + w["sram_array_fJ"] + w["writeback_fJ"]) / cols
    shared_r = (r["wordline_fJ"] / 2 + r["row_decode_fJ"] / 2 + r["control_buffers_fJ"]) / 64   # one WL
    shared_w = (w["wordline_fJ"] / 2 + w["row_decode_fJ"] / 2 + w["control_buffers_fJ"]) / 64
    return {"read_fJ_per_bit": rd_col + shared_r, "write_fJ_per_bit": wr_col + shared_w,
            "cycle_ns": r["time_ns"] * 0.5 + w["time_ns"] * 0.5, "area_um2_per_bit": 3.50 * 1.25,
            "capacity_bits": 128 * 64,
            "note": "precharge + array + 1 SA + 1 FF per bit, + WL / decode / control over a 64-bit row"}


def cim_area(arch, R, C):
    for r in csv.DictReader(open(os.path.join(CHAR, "audit_area_breakdown.csv"))):
        if r["arch"] == arch and int(r["rows"]) == R and int(r["cols"]) == C and r["cell_estimate"] in ("low", "tile"):
            return float(r["total_um2"])
    return None


def main():
    P = load_cim()
    wl = wl_curve()
    ctl = ctl_slope()
    S, syn, en = load_conv()
    same = same_methodology(P)
    # B6 memory area: architecture A's area model (single WL, standard 6T tile) minus the column
    # compute logic (full adder, function select, two of three flip-flops, one of two SAs, write mux)
    sys.path.insert(0, os.path.join(HERE, ".."))
    import count_devices as CD
    strip_T = CD.count("full_adder")[0] + CD.count("funcsel")[0] + 2 * CD.count("dff")[0] + \
        CD.count("sense_amp")[0] + 2 * CD.count("mux2")[0]
    same["area_um2"] = {C: cim_area("A", 128, C) - C * strip_T * 2.87 * 1.2 for C in (64, 128)}
    same["area_note"] = f"A area model minus {strip_T} T / column of compute logic (2.87 um2/T x 1.2)"
    kernels = ["xor", "add", "sub", "compare_ge", "multiply", "masked_add", "bool3", "accumulate"]
    rows = []
    for C in (64, 128):
        R = 128
        aI = cim_area("I", R, C)
        aA = cim_area("A", R, C)
        for kname in kernels:
            for W in (1, 4, 8, 16, 32):
                if kname == "multiply" and W > 16:
                    continue
                prog = cim_program(kname, W)
                for arch, area in (("I", aI), ("A", aA)):
                    cm = CIM(arch, P, wl, ctl, C)
                    E, T = cm.run(prog)
                    N = C
                    rows.append({"kernel": kname, "bits": W, "elements": N, "arch": arch, "cim_cols": C,
                                 "bus_bits": C, "energy_fJ": round(E), "energy_fJ_per_element": round(E / N, 1),
                                 "latency_ns": round(T, 1), "throughput_elem_per_ns": round(N / T, 4),
                                 "area_um2": round(area), "throughput_per_mm2": round(N / T / (area * 1e-6), 1),
                                 "EDP_fJns_per_elem": round(E / N * T, 0), "EDAP": round(E / N * T * area * 1e-6, 2),
                                 "commands": len(prog), "row_activations": sum(2 if kind(i).endswith("2row") else 1
                                                                                for i in prog if i.op != "CARRY_SET"),
                                 "writebacks": sum(i.op in ("WRITEBACK", "MOVE") for i in prog),
                                 "external_transfers_bits": 0, "evidence": "measured per command + extrapolation to C cols"})
                for base in ("B0", "B1", "B2", "B3", "B4", "B5", "B6"):
                    for B in ((32,) if base == "B0" else (64, 128, 256, 512) if base != "B6" else (C,)):
                        if base == "B0" and W > 32:
                            continue
                        Wc = W if base != "B0" else W
                        r = conv_kernel(base, kname, Wc, C, B, S, syn, en, same)
                        a = r["area_um2"]
                        rows.append({"kernel": kname, "bits": W, "elements": C, "arch": base, "cim_cols": C,
                                     "bus_bits": B, "energy_fJ": round(r["energy_fJ"]),
                                     "energy_fJ_per_element": round(r["energy_fJ"] / C, 1),
                                     "latency_ns": round(r["latency_ns"], 1),
                                     "throughput_elem_per_ns": round(C / r["latency_ns"], 4) if r["latency_ns"] else None,
                                     "area_um2": round(a), "throughput_per_mm2": round(C / r["latency_ns"] / (a * 1e-6), 1),
                                     "EDP_fJns_per_elem": round(r["energy_fJ"] / C * r["latency_ns"], 0),
                                     "EDAP": round(r["energy_fJ"] / C * r["latency_ns"] * a * 1e-6, 2),
                                     "commands": None, "row_activations": round(r["accesses"], 1), "writebacks": None,
                                     "external_transfers_bits": round(r["ext_transfers_bits"]),
                                     "evidence": "foundry Liberty SRAM + measured ALU + analytical bus" if base != "B6"
                                     else "same-methodology SRAM estimate + measured ALU"})
    base_rows = []
    defs = {"B0": ("single-port SRAM + scalar 32-bit ALU", "RM_IHPSG13_1P_1024x32_c2_bm_bist", "reg"),
            "B1": ("single-port SRAM, B-bit bus (k x 64-bit macros) + B-bit SIMD ALU", "RM_IHPSG13_1P_256x64_c2_bm_bist", "reg"),
            "B2": ("three banks (A, B, Y), B-bit buses + SIMD ALU", "RM_IHPSG13_1P_256x64_c2_bm_bist", "reg"),
            "B3": ("dual-port SRAM + SIMD ALU", "RM_IHPSG13_2P_256x32_c2_bm_bist", "reg"),
            "B4": ("single-port SRAM, bit-plane layout, B bit-serial ALUs", "RM_IHPSG13_1P_256x64_c2_bm_bist", "m2m"),
            "B5": ("B1 + operand / intermediate register reuse", "RM_IHPSG13_1P_256x64_c2_bm_bist", "reuse"),
            "B6": ("same-methodology 6T array, ALU at the sense amps (no bus / I/O)", None, "reg"),
            "B6-lean": ("B6 without operand / result registers (ALU combinational energy only)", None, "reg")}
    for b_, (desc, mac, mode) in defs.items():
        r = {"baseline": b_, "description": desc, "count_mode": mode}
        if mac:
            m = S[mac]
            r.update({"memory": mac, "macro_bits": m["bits"], "capacity_bits": m["capacity_bits"], "area_um2": m["area_um2"],
                      "read_pJ_per_access": m["read_pJ_per_access"], "write_pJ_per_access": m["write_pJ_per_access"],
                      "read_fJ_per_bit": m["read_fJ_per_bit"], "write_fJ_per_bit": m["write_fJ_per_bit"],
                      "cycle_ns": round(m["clk_to_q_ns_wc_bc_tc"][2] + 0.5, 2),
                      "memory_evidence": "library data (Liberty typ, datasheet); cycle = clk-to-Q + 0.5 ns (analytical)"})
        else:
            r.update({"memory": "same-methodology 128 x C array", "read_fJ_per_bit": round(same["read_fJ_per_bit"], 1),
                      "write_fJ_per_bit": round(same["write_fJ_per_bit"], 1), "cycle_ns": same["cycle_ns"],
                      "area_um2": round(same["area_um2"][64]), "capacity_bits": 128 * 64,
                      "memory_evidence": "analytical from TL-measured components of I's READ / WRITE"})
        r.update({"alu_add8_fJ": round(alu_energy(en, "ADD", 8), 1), "alu_add32_fJ": round(alu_energy(en, "ADD", 32), 1),
                  "alu_xor32_fJ": round(alu_energy(en, "XOR", 32), 1),
                  "alu8_area_um2": syn["conv_alu_W8"]["cell_area_um2"], "alu32_area_um2": syn["conv_alu_W32"]["cell_area_um2"],
                  "bitserial_lane_fJ_per_cycle": round(en.get(("conv_bitserial", None, "bitserial"), 0), 1),
                  "bus_fJ_per_bit_200um": round(bus_e(1, 200), 2),
                  "alu_evidence": "TL-measured synthesized netlists + analytical clock / input pin correction; RTL synthesis area"})
        if b_ == "B6-lean":
            r["alu_add8_fJ"] = "see audit_breakeven.lean_alu"
        base_rows.append(r)
    keys = []
    for r in base_rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(CHAR, "audit_conventional_baselines.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(base_rows)
    with open(os.path.join(CHAR, "audit_kernel_comparison.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    json.dump({"same_methodology_sram": same, "ctl_slope_fJ_per_col": ctl, "E_CTL_EST": E_CTL_EST},
              open(os.path.join(AUD, "compare_params.json"), "w"), indent=1)
    for r in rows:
        if r["cim_cols"] == 64 and r["bits"] == 8 and (r["arch"] in ("I", "A") or r["bus_bits"] in (64, 256)):
            print(f"{r['kernel']:11s} {r['arch']:3s} B={r['bus_bits']:4d} E/elem {r['energy_fJ_per_element']:9.1f} fJ "
                  f"T {r['latency_ns']:8.1f} ns  thr/mm2 {r['throughput_per_mm2']:9.1f}  area {r['area_um2']}")


if __name__ == "__main__":
    main()
