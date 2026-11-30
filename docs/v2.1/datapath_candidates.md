# V2.1 datapath candidates

All candidates use the same split-wordline array, sense amplifiers, latches and timing structure. Only the logic between the SA outputs and the latches differs. Netlists: `spice/v21/datapath_v21.spice`, `spice/v21/column_v21.spice`; the reference is `spice/column/column_unit_v2r.spice`. Counts: `scripts/v2/count_devices.py` (`results/v2.1/transistor_counts.txt`).

## 1. Sense-amplifier interface

**What the StrongARM outputs do** (verified in the harness waveforms):
- outp = (inp > inn) and outn = ¬outp after SAE;
- **both are 0 while SAE is low**;
- exactly one rises monotonically after SAE.

**Mapping for split-wordline I.** BL = q(a) and BLB = q̄(b), so:

| Rail | Value |
|---|---|
| SA1 outp | A (true rail) |
| SA1 outn | ¬A |
| SA2 outp | ¬B |
| SA2 outn | B |

So **dual-rail operands come for free**. I_ref ignores this: it rebuilds AND / NOR in a 20 T conversion network, then XOR from NOR, then a 7:1 TG mux.

**Validity.** While SAE is low all rails are 0. Every candidate's logic produces F = 0, G = 0 and COUT = 0 for all-zero rails. After SAE every gate input only rises, so the outputs make **at most one transition**: no glitch, and no false RES / CAR capture before the data is valid.

**Kickback.** The logic loads the SA output inverters only (fanout 3–4 gates per rail, about 4–6 fF). The latch nodes and the bitlines are isolated, so there is no kickback path from the logic to the bitlines.

## 2. Candidates

| ID | Topology between the SAs and the latches | Functions | Native SUB / carry-only | Local transfers | Column T | Gate width |
|---|---|---|---|---|---|---|
| **I_ref** (validated) | conversion: 4 NAND2 + 2 INV (20 T); x = NOR; full adder 22 T; 7:1 TG function select 38 T; masked write driver 40 T | AND OR NOR NAND XOR XNOR, ADD | no (NOT + WB + ADD) | virtual operands: latch cycle 33 ticks / sense0 80 ticks | 213 | 117 µm |
| **I_direct** | G = NAND2 + INV, P = AOI22 + INV, O = NAND2; F = NAND3 of three gated NAND2 (one-hot sg / sp / so); COUT = G + P·CAR (8 T); result select 18 T; lean write path 32 T | the same 6, ADD | no | yes | **189** | 119 µm |
| **I_lut** | 4-bit truth table F = T[2A + B] (4 NAND3 + NAND4, 32 T); carry with native inversion (22 T); result select (18 T); lean write path | **all 16** | **yes** | yes | 197 | 130 µm |
| **I+** | I_lut + operand-A mux (RES or SA1, 22 T) | all 16 | yes | yes | 219 | 147 µm |

**Common V2.1 blocks:**

| Block | Function | Size |
|---|---|---|
| `rsel21` | R = F ⊕ (arith ? CAR : K). SUM when arith = 1; F or ¬F when arith = 0; with all-zero rails, RES / TAG ← CAR or K. | 18 T |
| `carry_latch21` | CAR ← COUT + cset | 6 T + dff |
| `wpath21` | data AOI22 + enable AOI22 + NOR, shared enable inverter, 4-device tri-state drivers per bitline | 32 T, against 40 T |

**The 150–180 T target was not reached.** I_direct (189 T) comes closest. The three 18 T flip-flops (RES, CAR, TAG = 60 T incl. clear) and the two SAs (30 T) are 42 % of every column. Replacing the flip-flops by pulsed latches would save about 24 T, but RES and CAR feed back into their own inputs (RES through the feedback mux, CAR through the carry), so a transparent latch would race. **The flip-flops were kept.**

## 3. Truth table versus fixed-function logic

| Aspect | I_direct (fixed) | I_lut (truth table) |
|---|---|---|
| Logic T (function generation) | 38 | 32 |
| Carry | 8 T, ADD only | 22 T, ADD and SUB / carry-only |
| Functions | 6 + ADD | 16 + ADD / SUB / CMP |
| Global control lines | 3 one-hot selects + K | 4 table lines + 2 carry selects + K |
| Pin load per column (measured, `results/v2.1/pincap21.json`) | – | 1.8 fF per table line |
| TT energy, column part of ADD (16 × 4, `characterization/v21_screen_costs_tt.csv`) | 103 fJ | 101 fJ |
| SS 1.08 V −40 °C RES setup slack, two-operand op, t_sa 28 | 243 ps | **341 ps** |

**The truth table is retained.**
- It costs fewer transistors for function generation than the fixed-function select.
- It is faster, because one NAND3 → NAND4 stage replaces NAND2 → NAND3 plus the inverters.
- It gives all 16 functions, which removes NOT / ANDN pre-passes in graph mapping.
- It enables native subtraction: the carry-generate term selects A·B or A·¬B.

The extra carry transistors (+14 T) buy subtraction and comparison at half the command count (`operand_inversion.md`).

## 4. Majority from the carry logic

COUT = MAJ(A, B, CAR). MAJ3 of three rows is computed **without new hardware** in carry-only mode:
1. CAR ← 0 (local);
2. carry-only ADD(c, ONE row), which leaves CAR = c;
3. carry-only ADD(a, b), which leaves CAR = MAJ(a, b, c);
4. RES ← CAR (local);
5. WB.

That is 5 commands, of which 2 are sense accesses. The AIG form ab + c(a + b) takes 4 sense accesses + WB with feedback, or 8 commands without.

## 5. Measured screening summary (16 × 4 macro, 64-column wordline, flat buffers)

| Candidate | TT functional | SS 1.08 V −40 °C functional / min RES setup (t_sa 28) | FF 1.32 V 125 °C functional / disturbance |
|---|---|---|---|
| I_ref (harness) | 0 mismatches | 0 / 135 ps (two-operand ADD) | 0 / 0.196 V |
| I_direct | 0 | 0 / 51 ps (local, t_lset 8); 243 ps two-operand | 0 / 0.196 V |
| I_lut | 0 | 0 / 121 ps (local, t_lset 8); 341 ps two-operand | 0 / 0.196 V |
| I+ | 0 | 0 / 121 ps (local, t_lset 8); **169 ps** two-operand (the feedback mux adds about 170 ps) | 0 / 0.196 V |
| B2 | 0 | 0 / 121 ps (local, t_lset 8); 411 ps | 0 / 0.188 V |

The harness setup metric uses the **worse** of the rising / falling flip-flop setup at that PVT point, so it is more conservative than the validated value-dependent metric. That is why I_ref shows 135 ps here against 202–209 ps in `validate_*_I3.json`.

**Timing consequences:**
- t_lset = 10 for all V2.1 candidates (local transfers: 15 ticks = 0.75 ns).
- I+ keeps t_sa = 28. At t_sa = 25 the slack was 19 ps; at t_sa = 24 **43 mismatches** (failure preserved: `results/v2.1/evidence/scr_i21fb_ss_1.08_-40_tsa24`).
- B2 uses t_sa = 25 and t_dev = 14 (`conventional_baseline.md`).
