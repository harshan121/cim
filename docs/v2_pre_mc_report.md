# V2 pre-Monte-Carlo report: deterministic characterization and architecture selection

> **Circuit-audit corrections** (branch `cim-v2-circuit-audit`; see [v2_audit_summary.md](v2_audit_summary.md)). The original text is kept below; these statements are corrected:
> 1. **Wordline.** The validated macro always carried a 64-column lumped wordline, so it was not "simulated only on the 4-column macro". Explicit split-WL rows of 4–256 cells now settle to VDD (TL-measured).
> 2. **Width limit.** The shared control-line buffers are sized for 4 columns. With the estimated control-line load of 16 columns the macro **fails** at SS; at 64–128 columns SAE never reaches VDD. **Only 16 × 4 is electrically validated**, and the recommended 128 × 64 subarray requires a control-buffer redesign first.
> 3. **Rows.** The measured development window (WL 50 % → SAE 50 %, plus the driver delay) is 1.10 ns at SS, not the nominal 1.30 ns. 128 rows therefore has **+60 ps** margin at SS (marginal); 64 rows has +0.40 ns.
> 4. **Energy.** "I uses 16–19 % more energy than A" holds only for the 16 × 4 macro, where per-command wordline / row-gate overhead dominates. Per column the two are about equal (ADD 117.7 against 128.1 fJ), and at 64 columns the kernels differ by about 4 %.
> 5. **Kernel CSV.** `v2_kernel_comparison.csv` combined 4-column macro energy with 64-lane throughput; it is superseded by `audit_kernel_comparison.csv`.

This report covers the deterministic (no Monte Carlo) characterization behind the V2 physical-architecture selection. The decisions and their rationale are in [v2_design_decisions.md](v2_design_decisions.md). The literature review is in [v2_research.md](v2_research.md).

**Evidence level.** Everything here is schematic-level ngspice:
- SG13G2 PSP103.6 models through OSDI;
- estimated bitline and wordline RC;
- full-transient runs of the RTL-driven 16 × 4 macro, plus representative columns for scaling.

There is no layout extraction and no silicon. No Monte Carlo was run in this phase. "Passes" means it passes deterministically.

**Acceptance per run.**
- *Functional:* zero mismatches against the Python golden model, and zero unresolved SA decisions.
- *Electrical@149:* additionally,
  - sensing guard ≥ 149 mV on both sides;
  - storage disturbance ≤ 0.30 V;
  - positive setup and hold slack at every RES / CAR / TAG latch pin, against the 45-PVT latch table.

**PVT matrix.**
- Full: 5 corners (TT, SS, FF, FS, SF) × 3 VDD (1.08 / 1.20 / 1.32 V) × 3 temperatures (−40 / 27 / 125 °C) = 45 points.
- Screen: 9 points.

## 1. Results at a glance

| Item | A (fallback) | I (primary: split-WL, column unit r, t_sa 28) |
|---|---|---|
| 45 PVT × 2 data patterns | 90/90 functional and electrical | 90/90 functional and electrical |
| Perturbations (4 worst PVT points) | 37/40 electrical (40/40 functional) | 40/40 functional and electrical |
| Primitives + kernel, 9 corners | 18/18 | 18/18 |
| All 64 FA transitions + mixed sequence, 9 corners | not run | 27/27 |
| Worst-case FA sequence, 45 PVT | not run | 45/45 functional and electrical |
| Worst storage disturbance | 0.299 V (FS 1.32 V 125 °C) | 0.196 V (FF 1.32 V 125 °C); 0.204 V with VWL +30 mV |
| Low / high sensing guard (min) | 553 / 336 mV | 740 / 341 mV |
| Worst RES setup slack at the latch pin | +82.8 ps (9 corners, SS 1.08 V −40 °C, `ADD_BIT`): positive, below the 150 ps target | +202 ps (9 corners); ≥ +383 ps on the 45-PVT characterization program; +208.9 ps on the 45-PVT worst FA sequence |
| Two-row command latency | 4.6 ns | 4.0 ns |
| Two-row compute energy (16 × 4 macro, TT) | 1074 fJ | 1283 fJ |
| Rows per bitline at the selected t_dev (SS) | 64 (128 needs t_dev ≥ 42) | 128 (256 needs t_dev ≥ 35) |

## 2. Candidate I: the SS 1.08 V −40 °C failure and its correction

### 2.1 Run 2 (preserved)

`validate_prim9_I2.json` used column unit s and t_sa = 26.
- 16/18 runs passed.
- Both failures were at SS 1.08 V −40 °C: the primitives program (the original 49-command program) with 38 mismatches, and the kernel program with 49.
- The run-2 45-PVT characterization and perturbations had passed. They do not contain the `ADD_BIT` path that failed.

### 2.2 Causal classification

The golden model is restarted from the SPICE state after every command, so each mismatch is classified as either:
- **causal:** the command itself produced a wrong value from correct inputs;
- **propagated:** a correct operation on an already-wrong stored value, for example a WRITEBACK of a wrong RES.

Causal events are attributed to sensing, capture timing, arithmetic, latch, writeback or storage retention. Commanded writebacks of wrong data are never counted as SRAM upsets.

**Primitives program result:** one causal event, command 16 (`ADD_BIT a=0 b=15`, column 0), class `capture_timing`. All other mismatches propagated from it.

### 2.3 Waveform evidence and latch characterization

**RES flip-flop requirements** (the `dff` master-slave TG flip-flop, driven as in the macro), 45-PVT table `results/v2/premc/latch_timing.json`:

| Quantity | Worst | At |
|---|---|---|
| Setup, rising data | 172 ps | SS 1.08 V 27 °C |
| Setup, falling data | 87 ps | SS 1.08 V −40 °C |
| Hold, rising data | −11 ps | SS 1.08 V −40 °C |
| Hold, falling data | −39 ps | FF 1.32 V 125 °C |
| Clock slew (20–80 %) | up to 154 ps | |

At TT the requirements are 89 ps setup and −21 ps hold.

**At the failing command**, the function-select output f crossed 50 % only about 75 ps before the `ck_res` edge, against 172 ps required. The path from SAE:
1. SA (about 361–400 ps);
2. conversion NAND2 + inverter;
3. x NOR2, a 0.30 µm NMOS driving 5 gate loads (the slow falling edge);
4. XOR2;
5. 7-way TG function select + 2 inverters (about 290 ps).

### 2.4 Variant screen (4 slow points, all 64 FA transitions)

Worst RES setup slack at the latch pin:

| Variant | t_sa | Worst RES setup slack | Mismatches (causal class) |
|---|---|---|---|
| s (as built) | 26 | −63 ps (SS −40) | 17 (capture_timing) |
| r (resized x-node and drivers) | 26 | +100 ps (SS −40) | 0 |
| e (direct XOR + resize) | 26 | −169 ps (SS −40), −114 ps (SS 125) | 50 (capture_timing; 4 arithmetic at SS −40) |
| g (r + simplified function select) | 26 | +102 ps (SS −40) | 0 |
| **r (selected)** | **28** | **+208.9 ps (SS −40)**, 9 corners | 0 |

The CAR figures in the s and r screen files predate a correction to the measurement. CAR strobe edges falling after the command's done tick were missed at first. The corrected CAR slack for r at t_sa 28 is ≥ +470 ps.

### 2.5 Selected configuration, 9 corners (`validate_prim9_I3.json`, `validate_fa9_I3.json`)

| Program | Runs passing | Worst RES setup slack | Worst CAR setup slack | Worst TAG setup slack | Worst hold slack |
|---|---|---|---|---|---|
| Primitives (original 49-command) + kernel | 18/18 | +202.2 ps | +484 ps | +257 ps | +202 ps |
| 64 FA transitions (two halves) + mixed | 27/27 | +208.9 ps | +470 ps | – | +202 ps |

In the original 49-command program at SS 1.08 V −40 °C, the mismatches went from 38 to 0, and the RES setup slack is +208.5 ps.

The mixed program covers:
- carry propagation and clearing;
- consecutive ADDs;
- alternating Boolean and arithmetic commands;
- capture followed by immediate writeback;
- written rows reused as operands.

The 64 transitions are a closed de Bruijn walk. 32 of them are back-to-back; the other 32 have one CARRY_SET in between, the minimum legal spacing.

### 2.6 Selected configuration at 45 PVT and under perturbation

| Stage | File | Result | Worst values |
|---|---|---|---|
| Characterization program, 45 PVT × 2 patterns | `validate_char45_I3.json` | 90/90 functional and electrical | disturbance 0.196 V; guards 740 / 341 mV (eval ≥ 203 mV); RES ≥ +383 ps; TAG ≥ +406 ps; hold ≥ +202 ps |
| Worst-case FA sequence (36 commands, 17 transitions, 12 back-to-back), 45 PVT | `validate_fa45_I3.json` | 45/45 | RES +208.9 ps (SS 1.08 V −40 °C); CAR ≥ +470 ps; hold ≥ +202 ps; disturbance 0.196 V |
| Perturbations: Vref ±50 mV, VWL ±30 mV, t_dev +8 / −4, half-strength WL driver, near / far rows; at TT, SS 1.08 V −40 °C, FF and FS 1.32 V 125 °C | `validate_perturb_I3.json` | 40/40 | disturbance 0.204 V (VWL +30 mV); low guard 630 mV (t_dev −4); high guard 326 mV (Vref +50 mV); RES ≥ +380 ps |

No causal error of any class (sensing, capture timing, arithmetic, latch, writeback, storage retention) occurred in any run of the selected configuration.


## 3. Architecture A (fallback)

Policy: WL 0.75 × VDD, Vref 0.70 × VDD, t_dev 40, t_sa 26 (`~/cim-v0` branch `cim-v2`, files `validate_*_B.json`).

**45 PVT × 2 patterns: 90/90.**
- Worst disturbance 0.299 V at FS 1.32 V 125 °C, at the 0.300 V limit.
- Guards ≥ 553 mV (low) and ≥ 336 mV (high).

**Perturbations: 37/40 electrical.**
- WL driver at half strength at SS −40: low guard 119 mV.
- Vref −50 mV at FS 1.32 V 125 °C: disturbance 0.300 V.
- VWL +30 mV at FS 1.32 V 125 °C: disturbance 0.329 V.
- All 40 are functionally correct.

**Primitives + kernel, 9 corners: 18/18.**

**Re-check with the latch-pin capture-slack metric** (`results/v2/premc/validate_prim9_A_slack.json`). A's circuit and policy are unchanged. A's earlier slack figure (161 ps) measured f settling against the strobe and did not subtract the flip-flop setup time.
- With the same metric as I: 18/18 pass.
- Worst RES setup slack is **+82.8 ps** (SS 1.08 V −40 °C, kernel `ADD_BIT`). CAR ≥ +415 ps, TAG ≥ +211 ps, hold ≥ +202 ps.
- Energies are identical to `validate_prim9_B`.

A therefore meets the positive-slack criterion but **not** the 150 ps provisional headroom applied to I. If A is used, t_sa should be raised by 2 ticks (+100 ps, 4.7 ns per command). That configuration has not been simulated.


**High-side margin audit** (`scripts/v2/margin_audit.py`, `results/v2/premc/margin_audit_{A,I}.json`).

The reported high guard is V(expected-high bitline) − V(local Vref node), measured at the 50 % point of SAE. In 82 of A's 90 45-PVT runs it exceeds the nominal VDD − Vref. The waveform decomposition at three points (characterization program, all expected-high lines) shows where the excess comes from:

| Point | VDD − Vref | Highest guard at SAE | Bitline above VDD at SAE | Local Vref below nominal at SAE | Bitline above VDD, 100 ps before SAE | Peak bitline above VDD |
|---|---|---|---|---|---|---|
| A, SF 1.32 V −40 °C | 396 mV | 488 mV | +91 mV | 1 mV | +90 mV | +127 mV |
| A, TT 1.2 V 27 °C | 360 mV | 435 mV | +72 mV | 3 mV | +82 mV | +115 mV |
| A, FF 1.08 V 125 °C | 324 mV | 352 mV | +20 mV | 7 mV | +65 mV | +91 mV |
| I, SF 1.32 V −40 °C | 396 mV | 489 mV | +92 mV | 1 mV | +90 mV | +101 mV |
| I, FF 1.08 V 125 °C | 324 mV | 356 mV | +25 mV | 7 mV | +69 mV | +72 mV |

- **The excess is bitline overshoot above the precharge level,** not a low reference. The local reference node is within 0–8 mV of nominal at SAE; its lowest point during evaluation is 17–27 mV low.
- **It is not SA kickback.** The overshoot is already present 100 ps before SAE.
- **The likely cause is coupling,** consistent with gate-to-drain coupling from the precharge PMOS turning off and from the wordline rising onto the floating bitline. The two contributions were not separated, and both depend on estimated (not extracted) overlap and coupling capacitances.
- **The result does not depend on the overshoot.** Subtracting it, the high guard at the SAE instant is still at or above VDD − Vref at every audited point (A and I).
- **The guard after kickback is also reported.** `guard_high_eval_min_mV` is the minimum during the first 300 ps of regeneration, which includes kickback: ≥ 200 mV for A over 45 PVT and ≥ 203 mV for I (45-PVT run 2). Both stay above the 149 mV guard.


## 4. Scaling

**Rows per bitline.** Time to a 149 mV split at the worst data pattern and source placement (`split_rows_summary.json` for I; `scale_rows_r0.75.json` for A, on `cim-v2`):

| Rows | I, SS (ns) | I, TT (ns) | I, FF (ns) | A, SS (ns) |
|---|---|---|---|---|
| 16 | 0.44 | 0.27 | 0.21 | 1.06 |
| 32 | 0.53 | 0.32 | 0.25 | 1.22 |
| 64 | 0.70 | 0.43 | 0.33 | 1.51 |
| 128 | 1.04 | 0.63 | 0.49 | 2.10 |
| 256 | 1.74 | 1.04 | 0.81 | none in 2.5 ns |
| 512 | none in 3 ns | 1.86 | 1.45 | none |

The development window is 1.30 ns for I (t_dev 26) and 2.0 ns for A (t_dev 40).
- I: no upsets at any length. Disturbance ≤ 0.12 V at SS and ≤ 0.22 V at FF 1.32 V 125 °C.

**Columns.**
- A's 0.75 × VDD wordline driver is too weak at SS beyond 64–128 columns: the far end reaches only 0.455 V at 256 columns.
- I's wordline was simulated with a 64-column lumped load in the macro *(corrected by the circuit audit: explicit split-WL rows of 4–256 cells settle to VDD; the control lines, not the wordline, limit the width)*.

**Area** (`v2_area_energy.csv`, `v2_scalability.csv`). Component-specific densities from foundry GDS, not one µm²/transistor factor:

| Component | Density |
|---|---|
| Bitcell (foundry BITKIT tile incl. taps) | 3.50 µm² |
| Column logic (COLCTRL2) | 2.87 µm²/T |
| Bitline periphery (BLDRV) | 3.27 µm²/T |
| Row periphery (ROWDEC8) | 5.72 µm²/T |
| Controller | synthesized |

| | A | I |
|---|---|---|
| Column | 193 T, 571 µm² | 213 T, 629 µm² |
| Row periphery per row | 154 µm² | 309 µm² (two WL drivers) |
| Bitcell | foundry tile | 1.0–1.2 × the tile (estimate; no layout) |
| 64 × 64 total | 0.088 mm² | 0.102–0.105 mm² |

The controller dominates small arrays (27 600 µm² at 64 × 64).

## 5. Energy

**Complete-transaction energy** of a two-row compute command on the 16 × 4 macro, all rails included:

| | A | I |
|---|---|---|
| Range over 45 PVT | 783–1517 fJ | 1006–1813 fJ |
| TT | 1074 fJ | 1283 fJ |

**Supplies.**
- I's wordline runs at VDD: 129 fJ on the WL rail at TT, with no generated supply.
- A's 0.75 × VDD wordline needs a generated rail. At TT that rail draws 93.9 fJ per two-row command (`validate_char45_A_rails.json`, which reproduces the char45_B energies exactly). Generated by a linear regulator from VDD, it costs about 31 fJ more, plus 4 fJ for the Vref supply: about 1110 fJ in total.
- **Like-for-like** (same characterization program, TT): I uses 1283 fJ against A's 1074–1110 fJ, 16–19 % more. Most of the difference is the wordline and control rails: two split wordlines per accessed row swing to VDD (WL driver supply +124 fJ, WL level +35 fJ), the added row / control gating (+108 fJ) and the operand conversion (column logic +45 fJ); the array and precharge rail is 94 fJ *lower* in I (TT 1.2 V, two-row LOGIC, per-rail breakdown).

**Kernels** (`v2_kernel_comparison.csv`; measured per-command TT costs on the unchanged ISA, 1–32 bits):
- I is 7–11 % faster than A;
- I uses 19–28 % more energy;
- F (estimate) is 27–65 % slower than I;
- E (estimate) is 6–14 % slower than A.

## 6. Reproduction

| Stage | Command |
|---|---|
| Latch table | `python3 scripts/v2/latch_timing.py` |
| Variant screen | `PREMC_SPLIT=1 PREMC_WL_RATIO=1.0 PREMC_VREF_RATIO=0.70 PREMC_TDEV=26 PREMC_TSA=26 PREMC_COLVAR={s,r,e,g} PREMC_CORNERS=slow python3 scripts/v2/premc_validate.py fa9 <tag>` |
| Selected configuration | the same with `PREMC_TSA=28 PREMC_COLVAR=r`, stages `prim9`, `fa9`, `fa45`, `perturb`, `char45` (tag I3) |
| Row scaling | `python3 scripts/v2/splitcol.py rows` |
| Area, energy, scalability | `python3 scripts/v2/area_energy.py` |
| Kernels | `python3 scripts/v2/kernel_compare.py` |
| Aggregation | `python3 scripts/v2/agg.py <file>`, `python3 scripts/v2/fa_summary.py <file>` |
