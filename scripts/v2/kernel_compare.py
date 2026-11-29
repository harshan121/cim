"""Kernel-level comparison of the physical candidates on the unchanged V2 ISA (deterministic,
no Monte Carlo). Every kernel is run on the Python reference model (cim.v2.Machine); the
executed instruction stream is identical for every candidate (same ISA semantics), and each
instruction is then costed per candidate:

  A      measured: per-command latency / energy of the 16 x 4 macro at TT 1.2 V 27 C
         (validate_prim9_B, architecture A policy)
  I      measured: the same from validate_prim9_I3 (split-WL, column unit r, t_sa 28)
  F      ESTIMATE: two-row commands = two conventional full-VDD single-row reads (the measured
         single-row READ of I, which is exactly that access) + local ALU; other commands as I
  E      ESTIMATE: two-row commands = A + a second sensing phase (0.6-1.3 ns, stage-1 analysis;
         the midpoint 0.95 ns is used, energy of one extra SA phase not characterized -> A's)
B/C, G, H, J, K, L are not costed here (rejected or not taken beyond stage 1/2; see
docs/v2_design_decisions.md).

Reported per kernel and width: instructions, memory accesses (row activations), sensing
phases, writebacks, scratch rows, useful lanes, latency, energy of the measured 4-lane macro,
and arithmetic throughput per 64-lane subarray.

  python3 kernel_compare.py -> characterization/v2_kernel_comparison.csv
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")
sys.path.insert(0, REPO)
from cim.v2 import isa as I                        # noqa: E402
from cim.v2 import kernels as K                    # noqa: E402
from cim.v2.machine import Machine                 # noqa: E402

PRE = os.path.join(REPO, "results", "v2", "premc")
SRC = {"A": os.path.expanduser("~/cim-v0/results/v2/premc/validate_prim9_B.json"),
       "I": os.path.join(PRE, "validate_prim9_I3.json")}
E_EXTRA_NS = 0.95
LANES = 64


def per_op(path):
    R = json.load(open(path))["results"]
    r = [x for x in R if x["corner"] == "tt" and abs(x["vdd"] - 1.2) < 1e-6 and x["temp"] == 27]
    po = {}
    for x in r:                                    # merge the TT programs (primitives, kernels)
        for k, v in x["per_op"].items():
            po.setdefault(k, v)
    return po


def key(ins):
    two = ins.op == "ADD_BIT" or (ins.op == "LOGIC" and ins.fn in I.TWO_INPUT_FNS) or \
        (ins.op == "TAG_SET" and ins.src == "LOGIC" and ins.fn in I.TWO_INPUT_FNS)
    k = {"LOGIC": "LOGIC", "ADD_BIT": "ADD_BIT", "TAG_SET": "TAG_SET"}.get(ins.op, ins.op)
    return k + ("_2row" if two else ""), two


def lookup(po, k):
    for c in (k, k.replace("ADD_BIT_2row", "LOGIC_2row"), k.replace("TAG_SET_2row", "LOGIC_2row"),
              k.replace("_2row", ""), "READ"):
        if c in po:
            return po[c]["time_ns"], po[c]["energy_fJ"]
    raise KeyError(k)


def cost(prog, po_a, po_i):
    out = {a: {"ns": 0.0, "fJ": 0.0, "accesses": 0, "sense_phases": 0} for a in ("A", "I", "F", "E")}
    for ins in prog:
        k, two = key(ins)
        cyc = I.cycles(ins)
        sens = sum(c in ("compute2", "compute1", "sense0") for c in cyc)
        acc = sum({"compute2": 2, "compute1": 1, "write": 1}.get(c, 0) for c in cyc)
        ta, ea = lookup(po_a, k)
        ti, ei = lookup(po_i, k)
        tr, er = lookup(po_i, "READ")
        out["A"]["ns"] += ta; out["A"]["fJ"] += ea
        out["I"]["ns"] += ti; out["I"]["fJ"] += ei
        out["F"]["ns"] += 2 * tr if two else ti; out["F"]["fJ"] += 2 * er if two else ei
        out["E"]["ns"] += ta + (E_EXTRA_NS if two else 0); out["E"]["fJ"] += ea
        for a in out:
            out[a]["accesses"] += acc                     # row activations (A, I, E: 2 rows at once)
            out[a]["sense_phases"] += sens + (sens and two and a in ("F", "E"))
    return out


def kernels(w):
    def run(fn):
        m = Machine(rows=256, cols=LANES, trace=False)
        L = K.Layout(256)
        L.init(m, 0)
        n0 = len(m.program)
        fn(m, L)
        prog = [ins for _, ins in m.program[n0:]] if m.program and isinstance(m.program[0], tuple) \
            else m.program[n0:]
        return prog, L.used() - 3
    ks = {}
    ks["add"] = lambda m, L: K.add(m, L, L.alloc("a", w), L.alloc("b", w), L.alloc("d", w), 0)
    ks["sub"] = lambda m, L: K.sub(m, L, L.alloc("a", w), L.alloc("b", w), L.alloc("d", w), L.row("t"), 0)
    ks["compare_ge"] = lambda m, L: K.compare_ge(m, L, L.alloc("a", w), L.alloc("b", w), L.row("t"), bank=0)
    ks["xor"] = lambda m, L: K.logic(m, "XOR", L.alloc("a", w), L.alloc("b", w), L.alloc("d", w), 0)
    if w <= 16:
        ks["multiply"] = lambda m, L: K.multiply(m, L, L.alloc("a", w), L.alloc("b", w), L.alloc("p", 2 * w),
                                                 bank=0)
    return {k: run(f) for k, f in ks.items()}


def main():
    po_a, po_i = per_op(SRC["A"]), per_op(SRC["I"])
    rows = []
    for w in (1, 4, 8, 16, 32):
        for kname, (prog, scratch) in kernels(w).items():
            c = cost(prog, po_a, po_i)
            wb = sum(i.op in ("WRITEBACK", "MOVE") for i in prog)
            for a, v in c.items():
                rows.append({"kernel": kname, "bits": w, "arch": a,
                             "evidence": "measured (TT, 16x4 macro)" if a in ("A", "I") else "estimate",
                             "instructions": len(prog),
                             "two_row_commands": sum(key(i)[1] for i in prog),
                             "row_activations": v["accesses"],
                             "sequential_accesses_per_two_row_cmd": 2 if a == "F" else 1,
                             "sensing_phases": v["sense_phases"], "writebacks": wb,
                             "rows_used_incl_operands": scratch, "useful_lanes": LANES,
                             "latency_ns": round(v["ns"], 2), "energy_fJ_4lane_macro": round(v["fJ"]),
                             "lane_ops_per_ns_64lanes": round(LANES / v["ns"], 3)})
    path = os.path.join(REPO, "characterization", "v2_kernel_comparison.csv")
    with open(path, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    for r in rows:
        if r["bits"] in (8,) or r["kernel"] == "add":
            print(r["kernel"], r["bits"], r["arch"], r["instructions"], r["latency_ns"], r["energy_fJ_4lane_macro"])


if __name__ == "__main__":
    main()
