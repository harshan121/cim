"""make spice-logic: transistor-level column logic, full adder and RES/CAR/TAG latches.

Eight full columns, rows 0/1 = (A, B), rows 2/3 = (cin, cin). The carry latch
powers up at 1 (so CLEAR_CARRY must act); ADD_BIT 2,3 loads CAR = cin from the
array, then ADD_BIT 0,1 evaluates all eight (A, B, cin) combinations. All
Boolean functions, NOT/PASS and the three tag instructions follow. Every
instruction's RES/CAR/TAG and memory is compared with the V0 model.
Operating point: results/operating_point.json (make spice-sweep).
"""
import sys

import column_tb as T
import simlib as S
from cim.isa import (ADD_BIT, CLEAR_CARRY, CLEAR_TAG, LOGIC, NOT, SET_ALL_TAGS, SET_TAG)
from cim_tests import operating_point

COMBOS = [(a, b, c) for c in (0, 1) for a in (0, 1) for b in (0, 1)]


def main():
    p = operating_point()
    n = len(COMBOS)
    ic = {}
    for col, (a, b, cin) in enumerate(COMBOS):
        ic[(0, col)], ic[(1, col)], ic[(2, col)], ic[(3, col)] = a, b, cin, cin
    prog = [CLEAR_CARRY(), ADD_BIT(2, 3), ADD_BIT(0, 1)]
    prog += [LOGIC(fn, 0, 1) for fn in ("AND", "OR", "NOR", "NAND", "XOR", "XNOR")]
    prog += [NOT(0), LOGIC("PASS", 1), SET_TAG(0), CLEAR_TAG(), SET_ALL_TAGS(), SET_TAG(1), CLEAR_CARRY()]
    w, sch = T.simulate(prog, 4, n, p=p, ic_mem=ic, ic_latch={"res": 0, "car": 1, "tag": 0}, tag="logic")
    st = T.decode(w, sch, 4, n)
    mism = T.compare_v0(st, prog, 4, n, ic)
    fa = st[2]
    fa_table = [{"A": a, "B": b, "cin": c, "sum": fa["res"][k], "cout": fa["car"][k],
                 "ok": fa["res"][k] == (a ^ b ^ c) and fa["car"][k] == int(a + b + c >= 2)}
                for k, (a, b, c) in enumerate(COMBOS)]
    per_op = [{"instr": txt, "res": s["res"], "car": s["car"], "tag": s["tag"]}
              for txt, s in zip(T.program_text(prog), st)]
    energy = []
    for cy in sch.cycles:
        e, pk = T.cycle_energy(w, sch, cy, n)
        energy.append({"op": cy.op, "energy_fJ_per_col": {k: v * 1e15 for k, v in e.items()},
                       "peak_mA": {k: v * 1e3 for k, v in pk.items()}})
    ok = not mism and all(r["ok"] for r in fa_table) and st[0]["car"] == [0] * n
    res = {"params": vars(p), "program": T.program_text(prog), "v0_mismatches": mism,
           "full_adder": fa_table, "per_instruction": per_op, "cycle_energy": energy, "pass": bool(ok)}
    print(S.save_json("logic.json", res))
    for r in fa_table:
        print(r)
    for r in per_op:
        print(f"  {r['instr']:<16} RES={r['res']} CAR={r['car']} TAG={r['tag']}")
    print("V0 mismatches:", mism, "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
