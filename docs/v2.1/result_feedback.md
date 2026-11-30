# V2.1 local result feedback (RES as an operand)

## Mechanism (I+ = `col_i21fb`; also given to the conventional baseline B2)

**`amux21` (22 T).** Operand A rails = selr ? (RES, ¬RES) : (SA1 outp, SA1 outn).

**OPR(b, T, mode)** computes F(RES, M[b]):
- **I+:** only the **right** wordline of row b is driven (port B), and only SA2 is enabled (sae2).
- **B2:** one ordinary read.

Supported operand combinations:

| Combination | Command |
|---|---|
| memory + memory | OP2 |
| RES + memory | OPR |
| memory + RES | OPR with the operand-swapped truth table (`cim/v21/graph.py:swap_T`) |
| local unary (RES op constant) | OPR with T independent of B |

**Feedback hazard.** RES is an edge-triggered master-slave flip-flop. Its new value appears clock-to-Q (about 100 ps at TT, more at SS) after the strobe. The flip-flop hold requirement is ≤ −11 ps, and the path back to its D input (Q → amux → LUT → rsel) is several gate delays, so the update cannot race. The measured hold slack is positive in every screen (e.g. +344 ps at FF 1.32 V 125 °C). Every OPR in the screens and arrays was compared with the golden model after the command: 0 mismatches.

## Costs and benefits (measured, TT, 16 × 4 macro, 64-column wordline)

| Item | Value |
|---|---|
| Added area | 22 T per column (amux21), 17 µm gate width; 2 control lines (selr, selrb: 5.9 / 4.7 fF per column) |
| Two-operand path delay | +170 ps at SS (two-operand OP2 RES setup slack 341 → 169 ps): **I+ keeps t_sa 28** |
| OPR energy | 768–894 fJ, against 1101–1137 fJ for OP2: one wordline and one SA instead of two each |
| Saved per chain stage | one writeback (848 fJ, 2.15 ns) and one temporary row; the next stage is OPR instead of OP2 |

**Command counts** (`cim/v21/graph.py`, checked by `tests/test_v21_graph.py`):

| Workload | Without feedback | With feedback |
|---|---|---|
| (((a ⊕ b) ∧ c) ∨ d) | 6 | **4** |
| 12-input dependent chain | 22 | **12** |
| 16-input parity (XOR chain) | 30 | **16** |
| GF(2) dot product, 8 terms | 30 | **24** (products must be spilled) |
| random 24-node AIG, 2 outputs | 40 | **39** (fanout forces spills) |

## Limits of a single RES

- **Fanout.** A value with more than one later use must be spilled (WB to a scratch row) before RES is overwritten. The mapper does this automatically. Graphs with high fanout or reconvergence (random AIGs, dot products) gain little.
- **Lifetime.** RES holds one value. Two independent partial results (e.g. a balanced tree) require spilling one of them.
- **Arithmetic.** ADD with RES feedback (OPR add) chains accumulation of a memory row onto RES only for 1-bit lanes. Multi-bit accumulation still needs one writeback per bit plane, because RES holds a single bit.

**More local registers were not added.** The benchmark set shows the benefit concentrated in dependent chains, which one RES serves. Graphs with fanout benefit little even with a second register, unless the scheduler reorders aggressively (not attempted).
