"""Energy audit tables from the component-split runs (results/v2/audit/energy_split.json).

Component mapping of the split rails (transistor-level measured, TT 1.2 V 27 C unless noted):
  sram_array        Vdd     bitcells (storage-node currents only)
  bl_precharge      Vpre    bitline precharge / equalize; this is where the bitline swing of
                            development (and of writes) is paid back, in the NEXT precharge
  wordline          Vwl + Vddwl   drivers + 64-column wordline (4 explicit + 60 virtual columns)
  row_decode        Vdec + Vrow   predecoders + row gates
  sense_amps        Vdds
  reference         Vref    pin + distribution decaps (the reference generator itself is an
                            ideal external source: not included)
  operand_conv      Vconv   (I only)
  full_adder        Vfa     x = A xor B, sum, cout  (x is also the XOR / XNOR function)
  function_select   Vfs     select-line inverters, inverters for OR / NAND / XNOR, 7:1 TG mux, buffer
  latches           Vlat    RES / CAR / TAG flip-flops + carry-clear gate
  writeback         Vwc + Vddw   data / enable mux and the bitline write drivers
  control           Vcbuf   control-line buffers (shared lines of 4 columns)
Not included (ideal sources in the testbench): controller logic, timing generator, Vref / VWL
generation, I/O. Leakage is included inside each command window; the standby power is
reported separately from the idle tail.

Per-column normalization for an array of C columns (EXTRAPOLATION from the 4-column macro):
  column-dependent  = Vdd + Vpre + Vdds + Vconv + Vfa + Vfs + Vlat + Vwc + Vddw   (x C / 4)
  wordline          = (Vwl + Vddwl), measured for a 64-column row (x C / 64; driver
                      pre-stage overhead neglected - splitwl_scale gives the measured curve)
  shared            = Vdec + Vrow + Vcbuf + Vref  (per command, independent of C for the
                      decoder; the control-buffer load grows with C: see width_macro)

  python3 audit_energy.py -> characterization/audit_energy_breakdown.csv,
                             characterization/audit_primitive_costs.csv
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
from cim.v2 import isa as I                          # noqa: E402

RES = os.path.join(REPO, "results", "v2", "audit")
CHAR = os.path.join(REPO, "characterization")
COMP = {"sram_array": ["Vdd"], "bl_precharge": ["Vpre"], "wordline": ["Vwl", "Vddwl"],
        "row_decode": ["Vdec", "Vrow"], "sense_amps": ["Vdds"], "reference": ["Vref"],
        "operand_conv": ["Vconv"], "full_adder": ["Vfa"], "function_select": ["Vfs"], "latches": ["Vlat"],
        "writeback": ["Vwc", "Vddw"], "control_buffers": ["Vcbuf"], "residual_old_rails": ["Vddp", "Vddc"]}
COLUMN = ["Vdd", "Vpre", "Vdds", "Vconv", "Vfa", "Vfs", "Vlat", "Vwc", "Vddw"]
WL = ["Vwl", "Vddwl"]
SHARED = ["Vdec", "Vrow", "Vcbuf", "Vref", "Vddp", "Vddc"]
COLS = 4


def kind(c):
    op, rows = c["op"], c["rows"]
    if op == "LOGIC":
        fn = c["instr"].split("fn=")[1].split()[0]
        return f"LOGIC_{fn}" + ("_2row" if len(rows) == 2 else "_1row")
    if op == "TAG_SET":
        src = c["instr"].split("src=")[1].split()[0]
        return "TAG_SET_" + src + ("_2row" if len(rows) == 2 else "")
    if op == "WRITEBACK" or op == "MOVE" or op == "BROADCAST" or op == "WRITE":
        return op + ("_masked" if "mask=" in c["instr"] else "")
    if op == "CARRY_SET":
        return "CARRY_SET_" + c["instr"].split("imm=")[1].split()[0]
    return op + ("_2row" if len(rows) == 2 else "")


def main():
    R = json.load(open(os.path.join(RES, "energy_split.json")))
    rows, prim = [], {}
    for r in R:
        for c in r["commands"]:
            k = kind(c)
            e = c["energy_fJ"]
            row = {"arch": r["arch"], "program": r["program"], "corner": r["corner"], "vdd": r["vdd"], "temp": r["temp"],
                   "i": c["i"], "instr": c["instr"], "kind": k, "time_ns": round(c["time_ns"], 3),
                   "total_fJ": round(e["total"], 1)}
            for comp, rl in COMP.items():
                row[comp + "_fJ"] = round(sum(e.get(x, 0.0) for x in rl), 1)
            row["column_dependent_fJ_per_col"] = round(sum(e[x] for x in COLUMN) / COLS, 1)
            row["wordline_fJ_64col"] = round(sum(e[x] for x in WL), 1)
            row["shared_fJ"] = round(sum(e[x] for x in SHARED), 1)
            rows.append(row)
            if r["corner"] == "tt":
                prim.setdefault((r["arch"], k), []).append(row)
    keys = list(rows[0])
    with open(os.path.join(CHAR, "audit_energy_breakdown.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    # primitive table: mean over every occurrence at TT (all programs)
    P = []
    for (arch, k), xs in sorted(prim.items()):
        n = len(xs)
        m = lambda key: round(sum(x[key] for x in xs) / n, 1)
        P.append({"arch": arch, "kind": k, "occurrences": n, "time_ns": m("time_ns"), "total_fJ_4col_macro": m("total_fJ"),
                  "column_dependent_fJ_per_col": m("column_dependent_fJ_per_col"),
                  "wordline_fJ_64col_row": m("wordline_fJ_64col"), "shared_fJ": m("shared_fJ"),
                  **{c + "_fJ": m(c + "_fJ") for c in COMP if c != "residual_old_rails"},
                  "evidence": "transistor-level measured (16x4 macro, 64-column wordline, TT 1.2 V 27 C)"})
    with open(os.path.join(CHAR, "audit_primitive_energy_tt.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(P[0]))
        w.writeheader()
        w.writerows(P)
    for p in P:
        print(f"{p['arch']} {p['kind']:24s} n={p['occurrences']:2d} {p['time_ns']:5.2f} ns {p['total_fJ_4col_macro']:7.1f} fJ  "
              f"col {p['column_dependent_fJ_per_col']:6.1f}/col  wl {p['wordline_fJ_64col_row']:6.1f}  sh {p['shared_fJ']:6.1f}")
    # idle / standby
    for r in R:
        tot = sum(v for k, v in r["idle_power_uW"].items())
        print("idle", r["arch"], r["program"], r["corner"], round(tot, 3), "uW",
              {k: round(v, 3) for k, v in r["idle_power_uW"].items() if abs(v) > 0.01})


if __name__ == "__main__":
    main()
