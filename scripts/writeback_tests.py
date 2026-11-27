"""make spice-writeback: local result writeback and tag-masked writeback.

Rows: 0 A, 1 B (sources), 2 D0, 3 D1 (destinations), 4 T (tag pattern),
5 U (never addressed). Destination rows start at the complement of the value
they are expected to receive, so every intended write must flip a cell and every
blocked write is visible. All rows are compared with V0 after every instruction
(sources unchanged, only the selected destination changes), and the final READs
re-sense every row through the bitlines.
"""
import sys

import column_tb as T
import simlib as S
from cim.isa import (ADD_BIT, CLEAR_TAG, COPY, LOGIC, MASKED_WRITE_RESULT, NOT, READ,
                     SET_ALL_TAGS, SET_TAG, WRITE_RESULT, CLEAR_CARRY)
from cim_tests import operating_point

A = [0, 0, 1, 1]
B = [0, 1, 0, 1]
TAGS = [1, 0, 1, 0]
U = [1, 0, 0, 1]


def main():
    p = operating_point()
    xor = [a ^ b for a, b in zip(A, B)]
    orr = [a | b for a, b in zip(A, B)]
    rows = {0: A, 1: B, 2: [1 - x for x in xor], 3: [1 - x for x in orr], 4: TAGS, 5: U}
    ic = {(r, c): v[c] for r, v in rows.items() for c in range(4)}
    prog = [
        LOGIC("XOR", 0, 1), WRITE_RESULT(2),                          # normal writeback
        SET_TAG(4), LOGIC("OR", 0, 1), MASKED_WRITE_RESULT(3),        # tag = 1010 -> cols 0, 2
        CLEAR_TAG(), NOT(2), MASKED_WRITE_RESULT(2),                   # cleared tag blocks write
        SET_ALL_TAGS(), LOGIC("OR", 0, 1), MASKED_WRITE_RESULT(3),    # set tags allow write
        CLEAR_CARRY(), ADD_BIT(0, 1), WRITE_RESULT(2),                 # carry update + writeback
        COPY(4, 2),                                                    # READ + WRITE_RESULT
    ] + [READ(r) for r in range(6)]
    w, sch = T.simulate(prog, 6, 4, p=p, ic_mem=ic, tag="wb")
    st = T.decode(w, sch, 6, 4)
    mism = T.compare_v0(st, prog, 6, 4, ic)
    checks = {
        "normal_writeback": st[1]["mem"][2] == xor,
        "masked_tag_1010": st[4]["mem"][3] == [orr[0], rows[3][1], orr[2], rows[3][3]],
        "cleared_tag_blocks": st[7]["mem"][2] == st[6]["mem"][2],
        "all_tags_write": st[10]["mem"][3] == orr,
        "sources_unchanged": all(s["mem"][0] == A and s["mem"][1] == B for s in st),
        "unselected_rows_unchanged": all(s["mem"][4] == TAGS and s["mem"][5] == U for s in st),
        "final_reads_match_memory": [s["res"] for s in st[-6:]] == st[-1]["mem"],
    }
    writes = []
    t = w["time"]
    for cy in sch.cycles:
        if cy.kind != "write":
            continue
        r = cy.rows[0]
        e, pk = T.cycle_energy(w, sch, cy, 4)
        flips = []
        for c in range(4):
            d = w[f"v(q{r}_{c})"] - w[f"v(qb{r}_{c})"]
            before = S.at(t, d, cy.t0 + 0.1e-9) > 0
            tc = S.cross(t, d, 0.0, not before, after=cy.t_eval0)
            flips.append(None if tc is None or tc > cy.t1 else (tc - cy.t_eval0) * 1e12)
        writes.append({"op": cy.op, "row": r, "flip_time_ps_per_col": flips,
                       "energy_fJ_per_col": {k: v * 1e15 for k, v in e.items()}})
    ok = not mism and all(checks.values())
    res = {"params": vars(p), "program": T.program_text(prog), "initial_rows": rows,
           "v0_mismatches": mism, "checks": checks, "writes": writes,
           "final_memory": st[-1]["mem"], "pass": bool(ok)}
    print(S.save_json("writeback.json", res))
    for k, v in checks.items():
        print(f"  {k:<28} {v}")
    for wr in writes:
        print(f"  {wr['op']:<20} row {wr['row']} flips(ps)={wr['flip_time_ps_per_col']} "
              f"E/col={wr['energy_fJ_per_col']['total']:.1f} fJ")
    print("V0 mismatches:", mism, "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
