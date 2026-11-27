"""make characterize: per-operation energy / latency of the SG13G2 6T column at the operating point.

Runs one full-column simulation (4 columns, (A,B) = 00/01/10/11) covering
every V0 instruction that has a circuit implementation. It writes
characterization/sg13g2_6t.json, then applies it through cim.characterization
to the V0 4-bit and 8-bit addition kernels.

Energy for each instruction cycle is measured per rail over [cycle start + t_pre,
next cycle start + t_pre]. That window includes the precharge that restores
this instruction's bitline swing and excludes the previous one.
Rails: Vdd = bitline precharge + cells, Vwl = wordline final stage,
Vdds = sense amps, Vddp = logic, latches, write control, WL pre-driver,
Vddw = write drivers.
Not covered: decoder / control-signal generation, clock distribution, reference
generation (Vref is an ideal source), data I/O. Those costs are not included.
"""
import json
import os
import sys

import column_tb as T
import simlib as S
from cim import CIMBank, kernels
from cim.characterization import CostModel
from cim.encoding import encode_unsigned
from cim.isa import (ADD_BIT, CLEAR_CARRY, CLEAR_TAG, LOGIC, MASKED_WRITE_RESULT, NOT, READ,
                     SET_ALL_TAGS, SET_TAG, WRITE, WRITE_RESULT)
from cim_tests import operating_point

OUT = os.path.join(S.REPO, "characterization", "sg13g2_6t.json")
A, B = [0, 0, 1, 1], [0, 1, 0, 1]


def measure(p):
    ic = {**{(0, c): a for c, a in enumerate(A)}, **{(1, c): b for c, b in enumerate(B)},
          **{(2, c): 0 for c in range(4)}, **{(3, c): 1 for c in range(4)}}
    prog = [READ(0), LOGIC("AND", 0, 1), LOGIC("XOR", 0, 1), NOT(0), CLEAR_CARRY(), ADD_BIT(0, 1),
            ADD_BIT(0, 1), SET_TAG(1), CLEAR_TAG(), SET_ALL_TAGS(), WRITE_RESULT(2),
            SET_TAG(1), MASKED_WRITE_RESULT(3), WRITE(3, [1, 0, 1, 0])]
    w, sch = T.simulate(prog, 4, 4, p=p, ic_mem=ic, tag="char")
    st = T.decode(w, sch, 4, 4)
    mism = T.compare_v0(st, prog, 4, 4, ic)
    rows = []
    t = w["time"]
    for cy in sch.cycles:
        e, pk = T.cycle_energy(w, sch, cy, 4)
        pre = {r: S.energy(t, w[f"i({r})"], p.vdd, cy.t1, cy.t1 + p.t_pre) / 4 * 1e15 for r in ("Vdd",)}
        row = {"op": cy.op, "energy_fJ_per_col": {k: v * 1e15 for k, v in e.items()},
               "precharge_after_fJ_per_col": pre["Vdd"],
               "peak_mA_4col": {k: v * 1e3 for k, v in pk.items()}}
        if cy.kind == "compute":
            stored = [tuple(st[cy.instr_index - 1]["mem"][r][c] if cy.instr_index else
                            ic[(r, c)] for r in cy.rows) for c in range(4)]
            m = T.compute_metrics(w, sch, cy, stored, 4)
            row["latency_ps"] = {"wl_to_sae": m["t_wl_to_sae"] * 1e12, "sa_delay": m["sa_delay"] * 1e12,
                                 "wl_to_sa_output": m["latency"] * 1e12,
                                 "sae_to_latch_clock_scheduled": p.t_sa * 1e12}
        elif cy.kind == "write":
            r = cy.rows[0]
            fl = []
            for c in range(4):
                d = w[f"v(q{r}_{c})"] - w[f"v(qb{r}_{c})"]
                before = S.at(t, d, cy.t0 + 0.1e-9) > 0
                tc = S.cross(t, d, 0.0, not before, after=cy.t_eval0)
                if tc is not None and tc < cy.t1:
                    fl.append((tc - cy.t_eval0) * 1e12)
            row["latency_ps"] = {"wl_to_cell_flip_max": max(fl) if fl else None,
                                 "wl_pulse_scheduled": p.t_wr * 1e12}
        rows.append(row)
    return prog, rows, mism


def summarise(p, rows, mism):
    def avg(op):
        rs = [r for r in rows if r["op"] == op]
        if not rs:
            return None
        e = {k: sum(r["energy_fJ_per_col"][k] for r in rs) / len(rs) for k in rs[0]["energy_fJ_per_col"]}
        out = {"status": "measured", "energy_fJ_per_col": e, "samples": len(rs),
               "precharge_after_fJ_per_col": sum(r["precharge_after_fJ_per_col"] for r in rs) / len(rs)}
        if "latency_ps" in rs[0]:
            out["latency_ps"] = rs[0]["latency_ps"]
        return out

    ops = {
        "READ": avg("READ"), "LOGIC_2ROW": None, "LOGIC_1ROW": avg("LOGIC.NOT"),
        "ADD_BIT": avg("ADD_BIT"), "CLEAR_CARRY": avg("CLEAR_CARRY"), "SET_TAG": avg("SET_TAG"),
        "CLEAR_TAG": avg("CLEAR_TAG"), "SET_ALL_TAGS": avg("SET_ALL_TAGS"),
        "WRITE_RESULT": avg("WRITE_RESULT"), "MASKED_WRITE_RESULT": avg("MASKED_WRITE_RESULT"),
        "WRITE": avg("WRITE"),
        "RESET": {"status": "unavailable", "reason": "no circuit implementation in V1"},
        "WRITE_DATA_MASKED": {"status": "unavailable", "reason": "data-masked WRITE not wired"},
    }
    l2 = [r for r in rows if r["op"] in ("LOGIC.AND", "LOGIC.XOR")]
    ops["LOGIC_2ROW"] = {"status": "measured", "samples": len(l2),
                         "energy_fJ_per_col": {k: sum(r["energy_fJ_per_col"][k] for r in l2) / len(l2)
                                               for k in l2[0]["energy_fJ_per_col"]},
                         "precharge_after_fJ_per_col": sum(r["precharge_after_fJ_per_col"] for r in l2) / len(l2),
                         "latency_ps": l2[0]["latency_ps"]}
    # requested cost categories, each with the rail/phase it comes from
    L2, AB, RD = ops["LOGIC_2ROW"], ops["ADD_BIT"], ops["READ"]
    cat = {
        "precharge_after_two_row_op": {"fJ_per_col": L2["precharge_after_fJ_per_col"], "from": "Vdd during next precharge"},
        "precharge_after_single_row_read": {"fJ_per_col": RD["precharge_after_fJ_per_col"], "from": "Vdd during next precharge"},
        "precharge_after_write": {"fJ_per_col": ops["WRITE_RESULT"]["precharge_after_fJ_per_col"], "from": "Vdd during next precharge"},
        "single_row_read": {"fJ_per_col": RD["energy_fJ_per_col"]["total"], "from": "READ cycle, all rails"},
        "two_row_computation_array": {"fJ_per_col": L2["energy_fJ_per_col"]["Vdd"] + L2["energy_fJ_per_col"]["Vwl"],
                                      "from": "LOGIC cycle, Vdd + Vwl (bitline swing + wordlines)"},
        "bitline_sensing": {"fJ_per_col": L2["energy_fJ_per_col"]["Vdds"], "from": "LOGIC cycle, Vdds (2 SAs)"},
        "boolean_evaluation": {"fJ_per_col": L2["energy_fJ_per_col"]["Vddp"], "from": "LOGIC cycle, Vddp (logic + RES latch)"},
        "full_adder_evaluation": {"fJ_per_col": AB["energy_fJ_per_col"]["Vddp"], "from": "ADD_BIT cycle, Vddp (logic + RES + CAR latch)"},
        "carry_update": {"fJ_per_col": ops["CLEAR_CARRY"]["energy_fJ_per_col"]["total"], "from": "CLEAR_CARRY cycle, all rails"},
        "normal_writeback": {"fJ_per_col": ops["WRITE_RESULT"]["energy_fJ_per_col"]["total"], "from": "WRITE_RESULT cycle, all rails"},
        "masked_writeback": {"fJ_per_col": ops["MASKED_WRITE_RESULT"]["energy_fJ_per_col"]["total"],
                             "from": "MASKED_WRITE_RESULT cycle (tags = B = 0101), all rails"},
    }
    return {"conditions": {"corner": p.corner, "temp_C": p.temp, "vdd": p.vdd, "vwl": p.vwl, "vref": p.vref,
                           "c_bl_fF": p.c_bl * 1e15, "t_wl_ns": p.t_wl * 1e9, "t_pre_ns": p.t_pre * 1e9,
                           "columns_measured": 4, "data": "columns (A,B) = 00,01,10,11; costs averaged",
                           "tools": S.tool_versions()},
            "cycle_ns": p.t_cycle * 1e9,
            "rails": {"Vdd": "bitline precharge + cells", "Vwl": "wordline final stage",
                      "Vdds": "sense amplifiers", "Vddp": "logic, latches, write control, WL pre-driver",
                      "Vddw": "write drivers"},
            "excluded": ["row decoder", "control/clock generation and distribution",
                         "Vref generation (ideal source)", "data I/O", "leakage of unmodelled rows"],
            "v0_mismatches": mism, "ops": ops, "categories": cat, "cycles": rows}


def kernel_estimates(model):
    out = {}
    for width, lanes in ((4, 8), (8, 8)):
        bank = CIMBank(rows=3 * width, cols=lanes, trace=True)
        bank.load_planes(0, encode_unsigned(list(range(lanes)), width))
        bank.load_planes(width, encode_unsigned([(5 * i) % (1 << width) for i in range(lanes)], width))
        bank.trace.clear()
        kernels.add_unsigned(bank, 0, width, 2 * width, width)
        out[f"add_unsigned_{width}bit_{lanes}lanes"] = model.estimate(bank)
    return out


def main():
    p = operating_point()
    prog, rows, mism = measure(p)
    data = summarise(p, rows, mism)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    model = CostModel.load(OUT)
    est = kernel_estimates(model)
    S.save_json("kernel_costs.json", est)
    print(OUT)
    for k, v in data["categories"].items():
        print(f"  {k:<34} {v['fJ_per_col']:8.1f} fJ/col   ({v['from']})")
    for k, e in est.items():
        print(f"{k}: {e['cycles']} cycles, {e['latency_ns']:.1f} ns, {e['energy_fJ']:.0f} fJ total "
              f"({e['energy_fJ_per_column']:.0f} fJ/lane), unavailable={e['unavailable']}")
    print("V0 mismatches:", mism)
    return 0 if not mism else 1


if __name__ == "__main__":
    sys.exit(main())
