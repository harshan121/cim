# V2.3 prior-art comparison (brief §2)

Evidence classes used below: **[Si]** measured silicon; **[PL]** post-layout simulation; **[Sch]** schematic simulation;
**[Mod]** analytical / functional model; **[Pat]** patent text only (no data).
Bibliographic checks: Wang 2020 and FlexSpIM were read in full (local PDF text extraction, 2026-12-03); the patent was
read from its published text. The circuit references (Jeloka, Chen, Wang TVLSI 2023, Amrutur–Horowitz,
Figueiredo–Vital, Razavi, Schinkel) are verified in `v23_sense_amplifier_literature.md` and `v2_research.md`; they are
not re-verified here.

## 1. Primary references

### P1. J. Wang et al., "A 28-nm Compute SRAM With Bit-Serial Logic/Arithmetic Operations for Programmable In-Memory Vector Computing", IEEE JSSC 55(1):76–85, Jan. 2020 (CRAM) — [Si]

- Cell / array: 8T transposable bit cell (0.782 µm²); compute word lines activate two rows; CBL gives AND, CBLB gives
  NOR of the two operands; pseudo-differential SAs, early low-swing sensing; WL underdrive *not* needed (stated, 
  §V). Fig. 2 (architecture), Fig. 4 (array, compute timing diagram, peripherals).
- Peripherals per column: XOR from AND/NOR, full adder, **C latch** (carry) and **Tag latch** (write enable for
  predication), write-back mux (sum / AND / OR / Cout / Tag). **No general result register**: the sum is written back
  in the same cycle through the CWLD port (Fig. 4 timing; text "Then CWLD is activated, and the sum is written back").
- ISA: 16 single-cycle vector instructions (RA, RB, RD); N-bit add = N + 1 cycles; subtract = invert B then add with
  C = 1; multiply = shift-add with Tag predication (Fig. 5); division; search via Equal.
- Results [Si]: 475 MHz at 1.1 V; 0.56 TOPS/W (8-bit mul) and 5.27 TOPS/W (8-bit add) at 0.6 V / 114 MHz; compute
  logic 4.5 % and controller 5.2 % of the bank; bank 245 × 625 µm; 21 dies (Fig. 8). A comparison memory clock is
  1.2× faster than CRAM because it has no write-back / latch phases.

### P2. US 12,658,239 B1 ("CASH / SPAM" split-6T) — [Pat]

- Verified: granted patent exists; filed 2023-04-18, priority 2022-04-20, published 2026-06-16; inventor Zachary Irving
  Belateche; assignee per front page BTQ Technologies Corp.
- Claims / description: split 6T cell with separate left / right word lines; two single-ended SAs read two operands
  in one access without read disturb and without WL underdrive; lightweight full adder; carry register with carry
  shift across columns; mask register; transpose write driver.
- No silicon, no measured or simulated numbers, no peer-reviewed paper found. **It is a description of the same
  organization as our I+ column (split WL, two single-ended SAs, carry + mask), not evidence that it works.** Our
  I+ evidence is our own [Sch] data.

### P3. FlexSpIM, M. Chauvaux, A. Kneip, C. Frenkel, arXiv 2609.08446 (submitted 8 Sep 2026; venue not verified) — [Si] for the macro

- 40 nm, 512 × 256 6T array (16 kB), 1.37 mm²; 75.5–157 MHz.
- Dual-WL in-column AND / NOR with limited WL activation time; **latch SAs with separate references for BL and BLB**,
  references set from post-layout MC (Fig. 7: SA offset from 10k MC, BL/BLB voltages after 4.1 ns of WL activation
  from 25k MC); configurable delay-chain read-time generator.
- Six-phase operation (BL precharge, SA sampling, WL activation, operation, write precharge, write), ≥ 4 clock
  cycles; carry register; **sum written in place** (Fig. 8: bit-serial accumulation O1 = O1 + W1); bidirectional
  inter-column carry. Fig. 5c gives the read and 1-bit FA module schematics.
- Relevance: the closest published silicon to our I+ / B organization (6T, dual-WL, single-ended SAs vs reference,
  staged sense → write in one operation).

## 2. Techniques adopted in the V2.3 frozen architecture

| technique | source (figure) | principle | advantage | overhead | SG13G2 applicability / our evidence |
|---|---|---|---|---|---|
| dual-row single-ended sensing vs a reference (I+) | P3 Fig. 5c/7 [Si]; P2 [Pat]; Jeloka 2016 [Si] | each SA senses one BL against Vref; two rows read in one access | no differential-pair imbalance problem, all four operand combinations distinguishable | 2 SAs + Vref distribution | [Sch] 16/32×64 arrays, MC σ 31–44 mV (S0), 34 mV baseline guard (§11 of the sensing selection) |
| no readable result register; result written by the producing instruction | P1 Fig. 4 [Si] (same cycle, CWLD); P3 Fig. 8 [Si] (staged, write precharge + write) | the write-back is part of the compute instruction | −22 T per column (amux21), −7–8 % energy per sense command, −0.40 ns per result | loses chained-expression feedback (−13 % time on that class only) | [Mod] `v23_local_state_optimization.md`; 6T has no CWLD port → staged form (P3) |
| carry latch + tag (predication) latch as the only persistent column state | P1 Fig. 4/5 [Si]; P3 [Si]; P2 [Pat] | bit-serial carry; tag = write enable | add / sub / mul / select / min-max with no extra state | CAR 24 T, TAG 18 T (dff) | [Sch] arrays (CAR, TAG, masked WB) |
| subtract by B inversion with C = 1 | P1 [Si] | a − b = a + ¬b + 1 | no separate subtractor | ≈ 8 T (k2/k3) | [Sch] OP2 sub / cmpsub measured |
| WL active only for a limited development time; WL off before / at SAE | P3 [Si] ("limited WL activation time"); P1 early low-swing sensing [Si] | the sensed swing is frozen at SAE, cell current stops | bounded disturb, lower BL energy | precise WL pulse control | [Sch] our schedule already turns WL off at SAE; row-control W4 makes the WL edge track the enable (`v23_wordline_control_optimization.md`) |
| delay-based read-time generation | P3 [Si] (configurable delay chain); Amrutur–Horowitz (replica timing, textbook) | sensing window from a tunable delay instead of a fixed clock count | process tracking | delay line | not adopted beyond a programmable tick count (the brief excludes replica rescue) |
| StrongARM SA | Razavi 2015 | dynamic latch comparator | zero static power, rail outputs | kickback | [Sch] as built (15 T) |
| low-swing / early sensing | P1 [Si]; Chen TCAS-I 2021 [abstract] | sense before full BL discharge | speed, energy | needs a reliable offset budget | [Sch] window 0.82–0.87 ns at 32×64 |

Not adopted: double-tail SA (Schinkel 2007) — kept only as the one bounded candidate of the asymmetric-sensing test
(§9C, `v23_sensing_architecture_selection.md`); leakage compensation (Wang TVLSI 2023) and dual-split-VDD assist —
excluded by the brief (no compensation to rescue an inferior option); WL underdrive — not needed (P1 states the same
for its cell; our split-WL reads one row per bitline, so no short-circuit path between two cells on a bitline).

## 3. How V2.3 compares (no like-for-like performance claim)

| | CRAM (P1) | FlexSpIM (P3) | CASH patent (P2) | V2.3 frozen (this work) |
|---|---|---|---|---|
| evidence | [Si] 28 nm | [Si] 40 nm | [Pat] | [Sch] SG13G2 130 nm, estimated parasitics, reduced columns + 16/32×64 arrays |
| cell | 8T transposable | 6T | split 6T | split-WL 6T |
| operand access | 2 rows, CBL/CBLB | 2 rows, BL/BLB, separate refs | 2 rows, L/R WL | 2 rows, L/R WL, Vref = 0.70 VDD |
| result storage | none (CWLD same-cycle write) | in-place write | carry, mask | RES = write-data register of the fused command (not an operand); CAR; TAG |
| sub | invert + add | add-based | – | native (B inversion) |
| per-op cycles | 1 (N+1 per add) | ≥ 4 clocks | – | 1 fused command (5.75 ns at the as-built ticks) per bit |

Absolute TOPS/W of P1 / P3 are not compared with our numbers: different nodes, silicon vs schematic, and our ops are
bit-serial Boolean/arithmetic per column, not MACs (`v23_final_ppa_comparison.md`).
