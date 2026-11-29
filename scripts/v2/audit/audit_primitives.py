"""Primitive operation audit: structural counts of every operation of the existing ISA (from the
controller micro-cycles, rtl/cim_ctrl.sv, and the column circuit) with the measured energy and
latency (audit_primitive_energy_tt.csv, TT 1.2 V 27 C, 16 x 4 macro with a 64-column wordline)
and the per-command energy extrapolated to C = 64 / 128 columns (audit_compare.CIM: measured
column-dependent part x C, measured split-WL curve, control-line slope).

  python3 audit_primitives.py -> characterization/audit_primitive_costs.csv
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit_compare as AC                        # noqa: E402
from cim.v2 import isa as I                        # noqa: E402

# kind -> (instruction example, micro-cycle, WLs active in I, WLs in A, rows read, precharges,
#          sense phases, latches updated, writebacks / writes, native?)
OPS = [
    ("READ", I.READ(0), "sense (compute1)", 2, 1, 1, 1, 1, "RES", 0, "native"),
    ("LOGIC_COPY_1row", I.LOGIC("COPY", 0), "sense (compute1)", 2, 1, 1, 1, 1, "RES", 0, "native"),
    ("LOGIC_NOT_1row", I.LOGIC("NOT", 0), "sense (compute1)", 2, 1, 1, 1, 1, "RES", 0, "native"),
    ("LOGIC_AND_2row", I.LOGIC("AND", 0, 1), "sense (compute2)", 2, 2, 2, 1, 1, "RES", 0, "native"),
    ("LOGIC_OR_2row", I.LOGIC("OR", 0, 1), "sense (compute2)", 2, 2, 2, 1, 1, "RES", 0, "native"),
    ("LOGIC_NOR_2row", I.LOGIC("NOR", 0, 1), "sense (compute2)", 2, 2, 2, 1, 1, "RES", 0, "native"),
    ("LOGIC_NAND_2row", I.LOGIC("NAND", 0, 1), "sense (compute2)", 2, 2, 2, 1, 1, "RES", 0, "native"),
    ("LOGIC_XOR_2row", I.LOGIC("XOR", 0, 1), "sense (compute2)", 2, 2, 2, 1, 1, "RES", 0, "native"),
    ("LOGIC_XNOR_2row", I.LOGIC("XNOR", 0, 1), "sense (compute2)", 2, 2, 2, 1, 1, "RES", 0, "native"),
    ("ADD_BIT_2row", I.ADD_BIT(0, 1), "sense (compute2)", 2, 2, 2, 1, 1, "RES, CAR", 0, "native"),
    ("CARRY_SET_0", I.CARRY_SET(0), "latch", 0, 0, 0, 0, 0, "CAR", 0, "native"),
    ("CARRY_SET_1", I.CARRY_SET(1), "sense0 (no WL)", 0, 0, 0, 1, 1, "CAR", 0, "native"),
    ("CARRY_GET", I.CARRY_GET(), "sense0 (no WL)", 0, 0, 0, 1, 1, "RES", 0, "native"),
    ("TAG_SET_ZERO", I.TAG_SET("ZERO"), "latch", 0, 0, 0, 0, 0, "TAG", 0, "native"),
    ("TAG_SET_ONE", I.TAG_SET("ONE"), "latch", 0, 0, 0, 0, 0, "TAG", 0, "native"),
    ("TAG_SET_CARRY", I.TAG_SET("CARRY"), "sense0 (no WL)", 0, 0, 0, 1, 1, "TAG", 0, "native"),
    ("TAG_SET_LOGIC", I.TAG_SET("COPY", 0), "sense (compute1)", 2, 1, 1, 1, 1, "TAG", 0, "native"),
    ("TAG_SET_LOGIC_2row", I.TAG_SET("XOR", 0, 1), "sense (compute2)", 2, 2, 2, 1, 1, "TAG", 0, "native"),
    ("WRITE", I.WRITE(0, [0, 1, 0, 1]), "write", 2, 1, 0, 1, 0, "-", 1, "native"),
    ("WRITE_masked", I.WRITE(0, [0, 1, 0, 1], (1, 0, 1, 0)), "write", 2, 1, 0, 1, 0, "-", 1, "native"),
    ("WRITEBACK", I.WRITEBACK(0), "write", 2, 1, 0, 1, 0, "-", 1, "native"),
    ("WRITEBACK_masked", I.WRITEBACK(0, "TAG"), "write", 2, 1, 0, 1, 0, "-", 1, "native"),
    ("BROADCAST", I.BROADCAST(0, 1), "write", 2, 1, 0, 1, 0, "-", 1, "derived (= WRITE)"),
    ("BROADCAST_masked", I.BROADCAST(0, 1, "TAG"), "write", 2, 1, 0, 1, 0, "-", 1, "derived (= WRITE)"),
    ("MOVE", I.MOVE(0, 1), "sense + write", 4, 2, 1, 2, 1, "RES", 1, "derived (COPY + WRITEBACK)"),
    ("MOVE_masked", I.MOVE(0, 1, "TAG"), "sense + write", 4, 2, 1, 2, 1, "RES", 1, "derived (COPY + WRITEBACK)"),
    ("RESET", I.RESET(), "latch", 0, 0, 0, 0, 0, "RES, CAR, TAG", 0, "native"),
]
# composite sequences built from primitives (per bit-plane of a vertical W-bit lane)
SEQ = [("add_bit_with_writeback", [I.ADD_BIT(0, 1), I.WRITEBACK(2)]),
       ("sub_bit (NOT, WB tmp, ADD, WB)", [I.LOGIC("NOT", 1), I.WRITEBACK(3), I.ADD_BIT(0, 3), I.WRITEBACK(2)]),
       ("xor_bit_with_writeback", [I.LOGIC("XOR", 0, 1), I.WRITEBACK(2)]),
       ("masked_add_bit (TAG mask)", [I.ADD_BIT(0, 1), I.WRITEBACK(2, "TAG")]),
       ("3-input AND (a&b&c)", [I.LOGIC("AND", 0, 1), I.WRITEBACK(3), I.LOGIC("AND", 3, 2)]),
       ("RES reuse: res -> next op", [I.WRITEBACK(3), I.LOGIC("AND", 3, 2)])]


def main():
    P = AC.load_cim()
    wl = AC.wl_curve()
    ctl = AC.ctl_slope()
    cims = {(a, C): AC.CIM(a, P, wl, ctl, C) for a in ("I", "A") for C in (64, 128)}
    rows = []
    for k, ins, mc, wlI, wlA, rd, pre, sense, lat, wb, nat in OPS:
        for arch in ("I", "A"):
            p = P.get((arch, k))
            if p is None:
                continue
            r = {"arch": arch, "operation": k, "class": nat, "micro_cycle": mc, "commands": 2 if k.startswith("MOVE") else 1,
                 "active_wordlines": wlI if arch == "I" else wlA, "row_accesses": rd, "precharge_phases": pre,
                 "sensing_phases": sense, "latch_updates": lat, "memory_writes": wb,
                 "active_columns": "all (masks gate writes only)", "temp_rows": 0,
                 "latency_ns": p["time_ns"], "energy_fJ_16x4_macro": p["total_fJ_4col_macro"],
                 "column_dependent_fJ_per_col": p["column_dependent_fJ_per_col"],
                 "wordline_fJ_64col": p["wordline_fJ_64col_row"], "shared_fJ": p["shared_fJ"],
                 "energy_fJ_64col_extrap": round(cims[(arch, 64)].cmd(ins)[0], 1),
                 "energy_fJ_per_col_64col_extrap": round(cims[(arch, 64)].cmd(ins)[0] / 64, 1),
                 "energy_fJ_128col_extrap": round(cims[(arch, 128)].cmd(ins)[0], 1),
                 "evidence": "measured (16x4) / extrapolated (64, 128 columns)"}
            rows.append(r)
    for name, seq in SEQ:
        for arch in ("I", "A"):
            E4 = sum(P[(arch, AC.kind(x))]["total_fJ_4col_macro"] if (arch, AC.kind(x)) in P else 0 for x in seq)
            T = sum(P[(arch, AC.kind(x))]["time_ns"] if (arch, AC.kind(x)) in P else 0 for x in seq)
            E64 = sum(cims[(arch, 64)].cmd(x)[0] for x in seq)
            rows.append({"arch": arch, "operation": name, "class": "sequence of primitives", "micro_cycle": "+".join(x.op for x in seq),
                         "commands": len(seq), "memory_writes": sum(x.op == "WRITEBACK" for x in seq),
                         "temp_rows": sum(1 for x in seq if x.op == "WRITEBACK" and x.d == 3),
                         "latency_ns": round(T, 2), "energy_fJ_16x4_macro": round(E4, 1),
                         "energy_fJ_64col_extrap": round(E64, 1), "energy_fJ_per_col_64col_extrap": round(E64 / 64, 1),
                         "evidence": "sum of measured primitives"})
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(AC.CHAR, "audit_primitive_costs.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        if r["arch"] == "I":
            print(f"{r['operation']:34s} {r.get('latency_ns')} ns  16x4 {r.get('energy_fJ_16x4_macro')} fJ  "
                  f"64col {r.get('energy_fJ_64col_extrap')} fJ ({r.get('energy_fJ_per_col_64col_extrap')} /col)")


if __name__ == "__main__":
    main()
