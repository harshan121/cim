# V2 physical architecture: design decisions

> **Circuit-audit corrections** (branch `cim-v2-circuit-audit`; see [v2_audit_summary.md](v2_audit_summary.md)). The original text is kept below; these statements are corrected:
> 1. **Wordline.** The validated macro always carried a 64-column lumped wordline, so it was not "simulated only on the 4-column macro". Explicit split-WL rows of 4–256 cells now settle to VDD (TL-measured).
> 2. **Width limit.** The shared control-line buffers are sized for 4 columns. With the estimated control-line load of 16 columns the macro **fails** at SS; at 64–128 columns SAE never reaches VDD. **Only 16 × 4 is electrically validated**, and the recommended 128 × 64 subarray requires a control-buffer redesign first.
> 3. **Rows.** The measured development window (WL 50 % → SAE 50 %, plus the driver delay) is 1.10 ns at SS, not the nominal 1.30 ns. 128 rows therefore has **+60 ps** margin at SS (marginal); 64 rows has +0.40 ns.
> 4. **Energy.** "I uses 16–19 % more energy than A" holds only for the 16 × 4 macro, where per-command wordline / row-gate overhead dominates. Per column the two are about equal (ADD 117.7 against 128.1 fJ), and at 64 columns the kernels differ by about 4 %.
> 5. **Kernel CSV.** `v2_kernel_comparison.csv` combined 4-column macro energy with 64-lane throughput; it is superseded by `audit_kernel_comparison.csv`.

This document records which physical computational architecture was selected for V2, which were rejected, and why. Measured values are in [v2_pre_mc_report.md](v2_pre_mc_report.md) and the `characterization/v2_*.csv` files.

**Evidence level.** Every result is a deterministic schematic-level ngspice simulation:
- SG13G2 PSP103.6 models;
- estimated wire parasitics;
- no layout extraction;
- no Monte Carlo.

"Passes" means it passes the deterministic corner, voltage and temperature matrix. It is not a statistical qualification. Monte Carlo has not been started.

## 1. Decision summary

| Role | Architecture | Configuration |
|---|---|---|
| **Primary** | **I: split-wordline 6T, simultaneous independent operand readout** | WL = VDD, Vref = 0.70 × VDD, t_dev = 26 ticks (1.30 ns), t_sa = 28 ticks (1.40 ns), column unit `column_unit_v2r` |
| **Fallback** | **A: reference-based 6T two-row computation** | WL = 0.75 × VDD, Vref = 0.70 × VDD, t_dev = 40 ticks (2.0 ns), t_sa = 26 ticks, column unit `column_unit_v2` |
| Rejected | B/C, G (non-precharged), H | see §3 |
| Not pursued beyond stage 1/2 | E, F, J, K, L | dominated or deferred; see §3 |

One tick is 50 ps.

**Why I over A.**
- Each cell connects to only one bitline during computation (row a's left access device drives BL, row b's right access device drives BLB). There is no two-cell contention on a bitline, so the mixed-operand disturbance path that limits A does not exist.
  - Worst storage disturbance is 0.20 V in I, against 0.299 V in A (limit 0.300 V).
  - I passed the perturbation set 40/40; A passed 37/40.
- The wordline runs at VDD, so no reduced compute-wordline supply is needed.
- Sensing is faster, and the two-row command is 4.0 ns against 4.6 ns.
- At SS, I's bitline split develops within the selected t_dev up to 128 rows. A at t_dev = 40 covers 64 rows (128 rows needs t_dev ≥ 42).

**What I costs.**
- A second wordline track per row, with a second driver. The split-WL bitcell has no layout, so its area is a 1.0–1.2 × range of the foundry tile.
- 20 more transistors per column (operand conversion).
- About 16–19 % more energy per two-row command on the same program at TT (1283 fJ against 1074 fJ, or 1110 fJ including A's generated wordline rail), and 19–28 % per kernel. The extra energy is in the wordline and control rails: two split wordlines per accessed row swing to VDD (WL driver supply +124 fJ, WL level +35 fJ), the added row / control gating (+108 fJ) and the operand conversion (column logic +45 fJ); the array and precharge rail is 94 fJ *lower* in I (TT 1.2 V, two-row LOGIC, per-rail breakdown).

**Why A remains the fallback.**
- It is the only other candidate validated at 45 PVT points and in perturbations.
- It uses the standard single-wordline 6T cell, so it carries no split-WL layout risk.
- Its weaknesses are known: no disturbance headroom at FS, sensitivity to Vref −50 mV and VWL +30 mV, and weak wordline drive beyond 64–128 columns.
- With the same latch-pin metric as I, its worst RES setup slack is +82.8 ps. That is positive, but below the 150 ps target. As a fallback it should get t_sa + 2 ticks (not yet simulated).

The ISA, Python golden model and RTL controller are unchanged for both. I is selected by the `split_wl` array mode and the `pair` / `both` controls derived in the macro.

## 2. Candidate I: final timing configuration and peripheral circuit

### 2.1 The failure that was fixed

The run-2 configuration (`column_unit_v2s`, t_sa = 26) failed at SS 1.08 V −40 °C. That run is preserved as `validate_prim9_I2.json`: 16/18 passing, with 38 mismatches in the original 49-command primitives program.

**First causal error.** Command 16, `ADD_BIT a=0 b=15`, column 0. Classification: `capture_timing`, a setup violation at the RES flip-flop. The other 37 mismatches propagated through later writebacks of the wrong value. No sensing errors, storage upsets or arithmetic errors occurred.

**Waveform evidence.** The RES flip-flop needs a 172 ps setup time for rising data at that corner. The function-select output f reached 50 % only about 75 ps before the `ck_res` edge. The critical path, timed from SAE, was:

1. SA decision, about 361–400 ps;
2. NAND2 → inverter of the operand conversion;
3. x = NOR2(s_and, s_nor), with a 0.30 µm NMOS and 5 gate loads (the slow falling edge);
4. XOR2 (sum);
5. 7-way transmission-gate function-select mux plus 2 inverters (about 290 ps);
6. f.

### 2.2 Variants implemented and compared

All variants were screened at the four slow points: SS 1.08 V −40 °C, SS 1.08 V 125 °C, FS 1.08 V −40 °C and SF 1.08 V −40 °C. Each used all 64 full-adder transitions, measured at the latch pins with the 45-PVT setup/hold table.

| Variant | Change | Transistors / column | Worst RES setup slack | Result |
|---|---|---|---|---|
| s (run 2), t_sa 26 | as built | 213 | **−63 ps** (SS −40) | 17 mismatches, `capture_timing`; **rejected** |
| **r**, t_sa 26 | x-node NOR NMOS 0.3 → 0.9 µm; s_and / s_nor drivers 0.6 / 1.2 µm | 213 | +100 ps | 0 mismatches; below the 150 ps target |
| d | direct hazard-free x from both SA rails (no nand / inv stage) | 237 | not run | dominated by e |
| e | d + resized drivers | 237 | **−169 ps** (SS −40), −114 ps (SS 125) | mixed operands must wait for both SAs; weak NAND3 pull-up on the heavy x node; SA outputs loaded; **rejected** |
| g | r + simplified function-select path (`funcsel_b`: 2-input TG on SUM, buffered) | 213 | +102 ps | only +2 ps over r; rejected (adds a second function-select design for no benefit) |
| h | e + `funcsel_b` | 237 | stopped | e-based; rejected with e |
| delayed capture | t_sa 26 → 28 / 31 (no circuit change) | – | s at t_sa 31: positive; r at t_sa 28: see below | combined with r |

The "direct XOR" adder (P = A ⊕ B, SUM = P ⊕ Cin, COUT = AB + P·Cin) is the d/e/h family. It was slower here, not faster. The SA outputs reset to (0, 0) while SAE is low and rise monotonically. A direct XOR must wait for both SA decisions in the mixed case and adds load to the SA outputs. The as-built conversion lets x fall as soon as the first SA resolves.

A separate majority carry (MAJ) was not needed. The CAR latch is strobed two ticks after RES, and with r at t_sa 28 its setup slack is ≥ +470 ps at all 9 corners.

Operand latches and a custom full adder were not implemented. The simpler options (resizing plus 2 ticks of delayed capture) met the target.

### 2.3 Selected configuration: r with t_sa = 28

- **Circuit change:** resizing only.
  - XC3 / XC6 inverters at 0.6 / 1.2 µm (n / p).
  - The x NOR NMOS in `full_adder_r` at 0.9 µm.
  - **Zero added transistors** relative to s.
- **Timing change:** the `t_sa` configuration register goes from 26 to 28 ticks. No RTL change is needed: the value reaches the controller through `cfg_t_sa` (the `+tsa` plusarg in the trace generator).
- **Two-row sense command:** IDLE/DEC 3 + PRE 12 + PREOFF 1 + WL 26 + SAE 28 + CAP 1 + REL 4 + GAP 4 + RESP 1 = **80 ticks = 4.0 ns** *(corrected in V2.1, verified against the RTL trace `results/v2.1/regression/controller_tick_breakdown.txt`); earlier text gave REL 6 + GAP 6*. This compares with 3.9 ns for s at t_sa 26, 4.15 ns for s at t_sa 31, and 4.6 ns for A.
- **Minimum initiation interval:**
  - one command at a time, so the two-row command is 4.0 ns;
  - WRITEBACK is 2.15 ns;
  - a capture → immediate writeback pair is therefore 6.15 ns.

**Worst deterministic slack, 9 corners.** This covers all 64 transitions, the mixed sequence, the primitives and kernel programs, and the original 49-command program.

| Latch | Worst slack | Where |
|---|---|---|
| RES setup | **+202 ps** | SS 1.08 V −40 °C, `ADD_BIT` of rows 0 and 2 in the primitives program (prim9). The FA-transition minimum is +208.9 ps at a = b = 1, cin = 1. |
| CAR setup | ≥ +470 ps | |
| TAG setup | ≥ +257 ps | |
| Hold (all latches) | ≥ +202 ps | |

The provisional deterministic target of ≥ 150 ps of setup headroom is met with about 50 ps to spare.

**Critical path at the worst FA-transition point** (SS 1.08 V −40 °C, a = b = 1, cin = 1; from SAE, ps): SA 361 → s_and 471 → x 561 → sum 661 → f 951 → `ck_res` 1326.

**Extended to all 45 PVT points** (deterministic):

| Run | Result |
|---|---|
| Characterization program, 45 PVT × 2 patterns | 90/90 functional and electrical (RES ≥ +383 ps) |
| Worst-case FA sequence, 45 PVT | 45/45 (RES +208.9 ps) |
| Perturbations | 40/40 |

The worst RES setup point stays at SS 1.08 V −40 °C.

### 2.4 Failure classification kept in the flow

Every mismatch is classified as:
- causal or propagated, by restarting the golden model from the SPICE state after each command;
- by mechanism: sensing, capture timing, arithmetic, latch, writeback or storage retention.

A commanded writeback of a wrong value is a propagated error, not an SRAM upset. The classification runs in every `premc_validate.py` stage.

## 3. Rejected and deferred architectures

| Arch | Decision | Evidence |
|---|---|---|
| B/C: skewed / reconfigurable differential SA, incl. early sensing | **Rejected** | Passive-envelope analysis of the A waveforms: even at the earliest feasible sensing instant, the best intentional skew tolerates only about 110 mV of offset uncertainty, against about 145 mV needed. The 210-run skew sweep was not repeated. A literature circuit was not implemented, since its precondition (feasible early envelopes) was not met. |
| E: shared SA (two phases) | **Not pursued** (analytical) | It adds a second sensing phase of 0.6–1.3 ns per two-row command to save about 7 % of column periphery. In the kernel table it is 6–14 % slower than A (energy of the second phase not characterized). I removes the problem E addresses. |
| F: two conventional reads + local ALU | **Dominated by I** | Single-row full-VDD reads are robust, but every two-row command needs two sequential accesses. It is estimated 27–65 % slower than I in the kernel comparison, using I's measured single-row READ as the access. I gets both operands in one access with the same full-VDD WL and no contention. |
| G: D6CIM-inspired short local bitlines | **Non-precharged access rejected**; the precharged split-WL access became I | Non-precharged: charge-sharing disturbance exceeds 0.30 V from 4–16 cells. The high level (VDD − Vth) is below the inverter threshold at SS/SF, since SG13G2 lacks the HVT/LVT options of the 28 nm original. Precharged split-WL access with inverter readout worked up to 64 rows. |
| H: peripheral differential discharge bias | **Deferred** | Feasible on the ideal-source analysis, but only with replica timing plus sampled, injected SA inputs. That is the highest reference and timing complexity of all candidates, for no benefit over I. |
| J: read-isolated 8T | **Not selected** | Storage disturbance is only about 3 mV. But a single-ended RBL crosses VDD/2 in 0.57 ns (64 rows) and 1.07 ns (128 rows) at SS and never at 256 rows. Each port gives one polarity, so AND and NOR need two ports or two accesses. The cell is larger. Fallback only if a later statistical analysis rejects 6T. |
| K: dual independent read ports | **Not selected** | Same port behaviour as J, at higher cell cost. I provides independent dual-operand readout in the 6T footprint (plus one WL track). |
| L: hybrid (several access modes in one macro) | **Partly adopted** | I already is a hybrid: conventional read/write (both WLs, both bitlines), native two-row Boolean computation and independent operand readout share the same bitlines, SAs and column logic. The masked writeback and RES / CAR / TAG state of A are retained. No further mode was added, since no other mechanism showed an individual benefit (rule: combine only demonstrated techniques). |

Leakage compensation (R5) is not needed. On the longest bitline studied, the cell-current to total off-leakage ratio corresponds to at least 13 000 unselected cells per cell current.

## 4. Recommended organization

- **Subarray: 128 rows × 64 columns** (I, t_dev = 26).
  - The I bitline split meets 149 mV within t_dev at TT/SS/FF up to 128 rows (`split_rows_summary.json`).
  - 256 rows would need t_dev ≥ 35 ticks (+0.45 ns per sense command).
  - 512 rows gives no 149 mV split within 3 ns at SS.
  - *(Circuit audit: superseded. The control-line buffers fail at ≥ 16 columns; the wordline itself scales to 256 columns. See the note at the top.)* The column count is limited by evidence, not by a measured failure. The I wordline has only been simulated on the 4-column macro. A's 0.75 × VDD driver was too weak at SS beyond 64–128 columns. I drives a full-VDD wordline that loads one access device per cell, so it should scale better, but this is **not yet simulated**.
- **Bank:** several subarrays sharing one controller and broadcasting the same command (SIMD across subarrays). The model already supports banks.
  - The synthesized controller is 27 600 µm² at 64 × 64, comparable to one subarray's periphery.
  - Sharing it across 4 subarrays (512 lanes) brings array efficiency from about 0.2 toward the 0.4–0.5 of a 256 × 256 single array, without long bitlines. This is an estimate from `v2_scalability.csv`, not a simulation.
- **Maximum supported dimensions, deterministic evidence:**
  - I: 128 rows at t_dev 26, or 256 rows at t_dev ≥ 35.
  - A: 64 rows at t_dev 40, or 128 rows at t_dev ≥ 42.

## 5. Remaining risks

1. **Split-WL bitcell layout.** No layout exists, so the area range (1.0–1.2 × tile) and the second-WL coupling are unverified.
2. **Wordline width for I** beyond 4 columns is not simulated (§4).
3. **Statistical sense margin.** The 149 mV electrical guard is a deterministic stand-in for SA offset plus Vref error. It is not a Monte Carlo result.
4. **Latch setup headroom (+202 ps)** is deterministic. Clock-tree skew across a wide subarray has not been modelled beyond the 4-column `ck_res` net.
5. **Energy.** I uses about 19–28 % more energy per kernel than A at TT. It is not a better energy-per-operation design, only a faster and more robust one.
6. **Parasitics** are estimated. Bitline and wordline RC come from per-cell estimates, not extraction.

## 6. Proposed final Monte Carlo plan (not started; requires approval)

1. **SA offset and the Vref path:** mismatch MC of the StrongARM SA at the slow corners, to replace the 149 mV deterministic guard by a measured σ.
2. **Bitcell mismatch:** two-row (I: paired single-cell) access at FS 1.32 V 125 °C and SS 1.08 V −40 °C, measuring disturbance and split.
3. **Column logic and latch timing:** mismatch on the r column unit and the `dff`, at SS 1.08 V −40 °C, on the worst sequence `fa_worst`, to turn the +202 ps deterministic headroom into a yield figure.
4. **Fallback A:** the same three items, only if I fails them.

The sample count and acceptance yield are to be agreed before running. No Monte Carlo has been run in this phase.
