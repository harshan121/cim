# V2.1 computational mapping and cost model

**This is a lightweight framework, not a compiler** (`cim/v21/graph.py`, `cim/v21/kernels.py`, `scripts/v21/bench21.py`). It is kept separate from circuit verification. The circuits are verified in the transistor-level harness; the mapper only produces command streams, which are:
1. executed and checked on the V2.1 functional model (`cim/v21/machine.py`);
2. priced with a measured cost table.

## Representations

| Representation | How it is mapped |
|---|---|
| Two-input truth tables (any of the 16) | one OP2 / OPR with table T; operand order is handled by `swap_T` |
| AIG (AND + inverted inputs) | AND / ANDN / NOR tables. Inversions are absorbed into the truth table (`negate_input_T`), so no NOT pre-pass is needed on LUT architectures. |
| XAG (XOR + AND) | XOR / AND tables |
| MIG (majority) | MAJ3 through the carry: CAR ← c (carry-only add with the ONE row), carry-only ADD(a, b), RES ← CAR (`datapath_candidates.md` §4). It can also be expanded to AND / OR. |
| GF(2) | XOR (add) and AND (multiply); dot products are XOR-of-ANDs |
| Bit-vector / bit-plane arithmetic | kernels: add, sub, compare (u / s), multiply (TAG-predicated shift-and-add), masked add, accumulate |
| Predicated / masked computation | TAG and masked writeback (masks gate writes only; every column computes) |

## Scheduling (`graph.schedule`)

Nodes are processed in the given topological order. The invariant: every node with remaining uses is either in a row or in RES.

| Architecture | Rule |
|---|---|
| With feedback (I+, B2) | The newest result stays in RES and is used as operand A (OPR). If RES holds the second operand, the table is swapped. RES is spilled (WB to a scratch row) only if its value is still live when the next node overwrites RES. Unary nodes on RES become OPR with a table independent of B. Constant results use the local RES ← K transfer. |
| Without feedback (I_ref, I_lut, I_direct) | Every intermediate with remaining uses is written back (OP2 + WB), as in V2. |

**Accounted per workload** (`characterization/v21_benchmarks*.csv`):
- operation counts by kind: OP2 (two memory operands = two row activations on B2, one on I), OPR (one row activation), READ, WB, LOCAL, WRITE;
- spills;
- sense-amplifier activations (OP2 I: 2; OPR: 1; B2 OP2: 2 accesses × 1 SA);
- temporary rows;
- energy and latency from the measured table.

**Cross-column communication and reductions** are not supported in the array. A reduction across lanes (e.g. the sum or popcount of a row) needs one READ per row out of the macro plus host-side work. Its array part is counted as READs, and the host part is listed as not modelled.

**Data-layout conversion:** see `benchmark_methodology.md` §3.

## Results

Command counts are in `result_feedback.md`. Priced results are in `benchmark_results.md`.
