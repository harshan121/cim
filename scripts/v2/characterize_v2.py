"""make characterize: V2 cost tables from the transistor-level 16 x 4 macro.

1. Per hardware cycle class (compute2, compute1, sense0, latch, write, write masked):
   full supply energy of every rail over the command window (acceptance to
   completion), on the 16 x 4 macro at the selected operating point. Rails are
   grouped into per-column (Vdd, Vdds, Vddp, Vddw; divided by the column count),
   wordline (Vwl, Vddwl; one 64-column row = 4 real + 60 virtual columns) and shared
   control (Vddc, Vref). Data: the four operand combinations, one per column.
2. Latency per class: controller schedule (ticks x tick).
3. Standby leakage: DC operating point, all controls idle.
4. Kernel estimates (cim.v2.cost) for functional 256 x 256 banks, and estimated vs
   directly simulated energy of the 16 x 4 kernel program of make spice-array.
Writes characterization/sg13g2_v2.json and results/v2/kernel_costs_v2.json.
"""
import json
import os
import random
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, CHAR, run_many, save, load     # noqa: E402
import arraygen as G                                  # noqa: E402
import macro_tb as M                                  # noqa: E402
import array_tests as AT                              # noqa: E402
from cim.v2 import Machine, isa as I, kernels as K    # noqa: E402
from cim.v2.cost import CostModel                     # noqa: E402

ROWS, COLS = 16, 4
A = [0, 0, 1, 1]
B = [0, 1, 0, 1]


def class_program():
    """Each class several times; returns program and {class: [command indices]}."""
    p, idx = [], {}

    def add(k, ins):
        idx.setdefault(k, []).append(len(p))
        p.append(ins)
    p += [I.WRITE(0, A), I.WRITE(15, B), I.WRITE(7, [1, 0, 1, 0])]
    for _ in range(3):
        add("compute2", I.LOGIC("AND", 0, 15))
        add("compute1", I.READ(0))
        add("sense0", I.CARRY_GET())
        add("latch", I.TAG_SET("ONE"))
        add("write", I.WRITE(5, [1, 0, 0, 1]))
        add("write", I.WRITE(5, [0, 1, 1, 0]))
        p.append(I.TAG_SET("COPY", 7))
        add("write_masked", I.WRITEBACK(6, "TAG"))
    return p, idx


def leakage_job(o):
    stim = {s: "0" for s in ["pre", "aen", "ben"] + G.BUFFERED} | {f"ext{c}": "0" for c in range(COLS)} \
        | {f"xm{c}": "0" for c in range(COLS)} | {f"a{b}": "0" for b in range(4)} | {f"b{b}": "0" for b in range(4)}
    ic = {(r, c): (r + c) % 2 for r in range(ROWS) for c in range(COLS)}
    body = G.build(ROWS, COLS, o, stim, ic, {"res": 0, "car": 0, "tag": 0})
    return dict(body=body, analysis="tran 1n 20n", vectors=[f"i({r})" for r in G.RAILS], tag="leak",
                corner=o.corner, temp=o.temp, libs=G.V2_LIBS)


def main():
    op = AT.selected_opts()
    o = G.Opts(**op)
    prog, idx = class_program()
    j, info = M.job(prog, ROWS, COLS, o, tag="char")
    corners = [("tt", 27), ("ff", 125), ("ss", -40)]
    leak_jobs = [leakage_job(G.Opts(**{**op, "corner": c, "temp": t})) for c, t in corners]
    kp = AT.kernel_program(ROWS, COLS)
    jk, infok = M.job(kp, ROWS, COLS, o, tag="chark")
    res = run_many([j, jk] + leak_jobs)
    ev = M.evaluate(res[0], info)
    if ev["mismatches"]:
        raise SystemExit(f"characterization program failed: {ev['mismatches'][:3]}")
    mt = ev["metrics"]
    cls = {}
    for k, ids in idx.items():
        es = [mt[i]["energy_fJ"] for i in ids]
        per_col = np.mean([sum(e[r] for r in G.PER_COLUMN_RAILS) for e in es]) / COLS
        wl = np.mean([e["Vwl"] + e["Vddwl"] for e in es])
        ctl = np.mean([e["Vddc"] + e["Vref"] for e in es])
        lat = np.mean([mt[i]["time_ns"] for i in ids])
        cls[k] = {"energy_fJ": {"per_column": float(per_col), "wordline_row": float(wl),
                                "shared_control": float(ctl),
                                "per_rail_total": {r: float(np.mean([e[r] for e in es])) for r in G.RAILS}},
                  "latency_ns": float(lat), "samples": len(ids),
                  "source": "measured (transistor-level, 16x4 macro, full supply energy over the command window)"}
    # leakage (average over the last 10 ns of the idle transient)
    leak = {}
    for (c, t), w in zip(corners, res[2:]):
        tt = w["time"]
        m = tt > 10e-9
        p = {r: float(-np.mean(w[f"i({r})"][m]) * {"Vwl": o.vwl, "Vref": o.vref}.get(r, o.vdd)) for r in G.RAILS}
        leak[f"{c}_{t}C"] = {"rail_nW": {r: v * 1e9 for r, v in p.items()},
                             "per_cell_nW": p["Vdd"] * 1e9 / (ROWS * COLS),
                             "per_column_unit_nW": (p["Vdds"] + p["Vddp"] + p["Vddw"]) * 1e9 / COLS,
                             "shared_nW": (p["Vddc"] + p["Vddwl"] + p["Vwl"]) * 1e9}
    table = {
        "metadata": {
            "technology": "IHP SG13G2 LV CMOS (sg13_lv_nmos/pmos, PSP 103.6)", "tools": S.tool_versions(),
            "corner": o.corner, "temperature_C": o.temp, "vdd_V": o.vdd, "vwl_V": o.vwl, "vref_V": o.vref,
            "array_rows": ROWS, "array_cols": COLS, "virtual_cols": o.virtual_cols,
            "wordline_columns": COLS + o.virtual_cols, "virtual_rows": o.virtual_rows,
            "cell": {"wpd_um": o.wpd * 1e6, "wpu_um": o.wpu * 1e6, "wax_um": o.wax * 1e6, "l_um": o.l * 1e6},
            "sense_amp": o.sa, "parasitics": "ESTIMATED (characterization/parasitics.json), not extracted",
            "tick_ps": o.tick * 1e12, "timing_ticks": dict(zip(("t_pre", "t_dev", "t_sa", "t_wr", "t_gap"), o.timing)),
            "data": "per-column operand combinations 00, 01, 10, 11 (one per column)"},
        "scope": {"included": "6T array, distributed bitline/wordline RC (estimated), row decoder, wordline "
                              "drivers, control-line buffers, precharge, sense amplifiers, Vref distribution, "
                              "column logic, latches, masked write drivers",
                  "excluded": "controller logic, clock generation and timing adapter, I/O and data movement, "
                              "Vref / VWL generation (external supplies), shared accumulator"},
        "timing": {"command_overhead_ns": 0.0,
                   "note": "latency_ns per class is the full command window (accept to completion) at the given ticks"},
        "cycle_classes": cls,
        "leakage": {"per_cell_nW": leak["tt_27C"]["per_cell_nW"],
                    "per_column_unit_nW": leak["tt_27C"]["per_column_unit_nW"], "corners": leak,
                    "source": "measured, idle transient (all controls inactive)"},
    }
    with open(os.path.join(CHAR, "sg13g2_v2.json"), "w") as f:
        json.dump(table, f, indent=1)
    cm = CostModel(table)
    # estimated vs simulated: 16x4 kernel program
    evk = M.evaluate(res[1], infok)
    sim_e = sum(x["energy_fJ"]["total"] for x in evk["metrics"])
    sim_t = sum(x["time_ns"] for x in evk["metrics"])
    mk = Machine(rows=ROWS, cols=COLS)
    mk.run(kp, 0)
    est = cm.estimate(mk)
    ver = {"program": "kernel_program(16,4) of array_tests.py", "commands": len(kp),
           "spice_pass": not evk["mismatches"], "simulated_energy_fJ": sim_e, "estimated_energy_fJ": est["dynamic_fJ"],
           "energy_error_pct": 100 * (est["dynamic_fJ"] - sim_e) / sim_e, "simulated_time_ns": sim_t,
           "estimated_time_ns": est["latency_ns"]}
    print("estimate vs simulation:", ver)
    # kernel estimates on functional 256 x 256 banks
    kc = kernel_estimates(cm)
    save("kernel_costs_v2.json", {"estimated_vs_simulated": ver, "kernels": kc,
                                  "note": "256 x 256 bank: per-column costs from the 16x4 macro, wordline scaled "
                                          "from a 64-column row (linear), shared control as measured. The bitline "
                                          "load of a 256-row column is NOT characterized (16-row local bitline "
                                          "assumed: see docs/v2_architecture.md, scaling)."})
    print(json.dumps({k: v["16x4"] if "16x4" in v else v for k, v in list(kc.items())[:3]}, indent=1)[:1500])


def kernel_estimates(cm, n=256):
    rnd = random.Random(1)
    out = {}

    def measure(name, w, fn):
        m = Machine(rows=n, cols=n)
        L = K.Layout(n)
        fn(m, L, w)
        e = cm.estimate(m)
        out.setdefault(name, {})[str(w)] = {
            "instructions": m.stats["instructions"], "cycles": m.stats["cycles"],
            "cycle_mix": {k: m.stats["cycles_" + k] for k in ("compute2", "compute1", "sense0", "latch", "write")},
            "latency_ns": e["latency_ns"], "energy_pJ": e["total_fJ"] / 1e3, "per_lane_fJ": e["per_lane_fJ"],
            "leakage_fJ": e["leakage_fJ"], "data_out_bits": m.stats["data_out_bits"],
            "reduction_ops": m.stats["reduction_ops"], "rows_used": L.used()}

    def prep(m, L, w, signed=False, k=2):
        fs = [L.alloc(f"f{i}", w, signed) for i in range(k)]
        L.init(m, 0)
        lo, hi = (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)
        for f in fs:
            K.load_lanes(m, f, [rnd.randint(lo, hi) for _ in range(n)], 0)
        m.reset_stats()
        return fs

    for w in (1, 2, 4, 8, 16, 32):
        def add(m, L, w=w):
            a, b = prep(m, L, w)
            K.add(m, L, a, b, a, 0)
        measure("add_unsigned", w, add)

        def sub(m, L, w=w):
            a, b = prep(m, L, w, True)
            t = L.row("t"); m.reset_stats()
            K.sub(m, L, a, b, a, t, 0)
        measure("sub_signed", w, sub)

        def cmp_(m, L, w=w):
            a, b = prep(m, L, w, True)
            t, c = L.row("t"), L.row("c"); m.reset_stats()
            K.compare(m, L, "<", a, b, c, t, True, 0)
        measure("compare_signed_lt", w, cmp_)

        def eq(m, L, w=w):
            a, b = prep(m, L, w)
            c = L.row("c"); m.reset_stats()
            K.equal(m, a, b, c, 0)
        measure("equal", w, eq)

        if w <= 16:
            def mul(m, L, w=w):
                a, b = prep(m, L, w)
                p = L.alloc("p", 2 * w); m.reset_stats()
                K.multiply(m, L, a, b, p, None, 0)
            measure("mul_unsigned", w, mul)

            def muls(m, L, w=w):
                a, b = prep(m, L, w, True)
                p, nb = L.alloc("p", 2 * w, True), L.alloc("nb", w, True); m.reset_stats()
                K.multiply(m, L, a, b, p, nb, 0)
            measure("mul_signed", w, muls)

            def dot(m, L, w=w):
                a, b = prep(m, L, w, True)
                p, nb = L.alloc("p", 2 * w, True), L.alloc("nb", w, True); m.reset_stats()
                K.dot_product(m, L, a, b, p, nb, "shared", bank=0)
            measure("dot_signed_shared_acc", w, dot)

        def gfm(m, L, w=w):
            a, b = prep(m, L, w)
            p = L.alloc("p", 2 * w - 1); m.reset_stats()
            K.clmul(m, L, a, b, p, 0)
        measure("gf2_clmul", w, gfm)

        def pop(m, L, w=w):
            a, = prep(m, L, w, k=1)
            c = L.alloc("c", max(1, w.bit_length())); m.reset_stats()
            K.popcount_rows(m, L, list(a.rows), c, 0)
        measure("popcount_vertical", w, pop)
    return out


if __name__ == "__main__":
    main()
