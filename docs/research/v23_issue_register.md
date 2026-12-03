# V2.3 issue register (V2.1 – V2.3)

Every circuit, timing, architecture and infrastructure issue found in V2.1, V2.2 and V2.3, with its final status at
the V2.3 architecture freeze.

Status classes:

| class | meaning |
|---|---|
| **R-V** | resolved and verified, on the circuit it concerns |
| **AV** | avoided by the final architecture selection: the mechanism does not exist in A2 |
| **R-RC** | resolved at reduced-circuit scale (64 rows × 4 columns + 60 virtual WL columns, or 16 × 64); full-array confirmation pending |
| **D-FA** | deferred to full-array verification (V2.4 track A) |
| **D-PI** | deferred to physical implementation: layout, extraction, silicon (V2.4 track A) |
| **OPEN** | open architectural blocker |

**No issue is classified OPEN.** Negative results (D1, W0–W4, latches, H1) are listed as such, never as successful
optimizations.

Evidence classes:
- [Sch]: transistor-level schematic simulation, SG13G2 PSP103, estimated parasitics;
- [MC]: 100-sample mismatch Monte Carlo;
- [A from M]: analysis of measured data;
- [F]: functional model.

## 1. Row path and wordline

| # | issue | found | mechanism | resolution | status | evidence |
|---|---|---|---|---|---|---|
| 1 | **row-enable fan-out** | V2.2 (32 × 64), V2.3 rowctl23 | one 1.2/2.4 µm `cbuf` drives 2 × 64 row gates; W0 delay grows ≈ 7.5 ps/row to 1.04–1.09 ns at 64 rows SS | **W5**: static predecoded row select, 16-row group enable gated by the existing top predecoder output, enable applied at the WL driver (`wldrv_g`); global enable buffers 4.8/9.6 µm | **R-RC** | `v23_wordline_control_optimization.md`; 64-row verification: W5 WL off 532 ps at SS [Sch] |
| 2 | **decoder delay / enable-path depth** | V2.3 rowctl23 | rowsel nand3 → nand4 → driver in the enable path (125–150 ps) | W5: the address path is static (settled during precharge); only NAND2 + INV of the driver are in the enable path | **R-RC** | as #1 |
| 3 | **wordline skew** (operand rows at the two array ends) | V2.2, V2.3 Phase D | W0: 12 ps port-to-port skew at 64 rows; asymmetric sensing failed on the skew-induced 01 class | W5 skew 0.4 ps; the 01-class sensitivity belongs to the asymmetric pair, which was dropped (#17) | **R-RC** (skew); **AV** (01 class) | rowctl23 [Sch]; `phaseD_c9.json` |
| 4 | **short-pulse suppression** | V2.3 rowctl23 | W0 swallows 400 ps enable pulses at 64 rows (the WL never reaches 0.9 VDD) | W5 passes 250 ps; frozen pulses are 500 ps (sense) and 1000 ps (write) | **R-RC** | rowctl23 [Sch] |
| 5 | **wordline turn-off latency** (write WL extending beyond its command) | V2.2 32 × 64 (0.82–0.99 ns late), V2.3 | the WL falls t_off after the enable; with W0 1.09 ns | W5 (t_off 531 ps SS) + **t_gw = 12** GAP ticks. The first schedule, t_gw = 9, failed at SS: far-end WL 0.488 V at 20 write-command ends. With 12 ticks the command ends 700 ps after the enable fall; the measured WL at the command end is ≤ 3.6 mV at SS | **R-RC** | `verify23_gw9/` (failed, preserved), `verify23_i21_*.json` (pass) [Sch] |
| 6 | **continued discharge during sensing** (WL on during regeneration) | V2.2 / V2.3 audit | W0 kept the WL on through SAE; the cells keep loading the lines while the SA regenerates | **t_wo = 12**: SAE fires 600 ps after the enable fall. Far-end WL at SAE ≤ 0.25 mV at all three corners | **R-RC** | verify23 `wl_far_max_at_sae_V` [Sch] |
| 7 | **precharge overlap** (WL still on at the next precharge) | V2.2 | same cause as #5 | covered by #5; checked at every precharge start: ≤ 0.22 mV | **R-RC** | verify23 `wl_far_max_at_precharge_V` [Sch] |
| 8 | WL overshoot ≈ 3 % VDD | V2.3 rowctl23 | Miller coupling through the driver with 20 ps input edges; identical in every variant | none needed; it is an edge-rate artefact of the ideal stimulus | **D-PI** (real edge rates after layout) | rowctl23 |

## 2. Write and local-state timing

| # | issue | found | mechanism | resolution | status | evidence |
|---|---|---|---|---|---|---|
| 9 | **write completion** | V2.2 32 × 64 | the cell flip landed on the window boundary (also produced the 0.756 V "disturb" metric artefact) | covered by #5. Strict criterion: \|q − qb\| ≥ 0.9 VDD at the command's own end. Measured minimum = full rail (1.08 / 1.20 / 1.32 V) at SS / TT / FF | **R-RC** | verify23 `written_min_abs_q_qb_V` [Sch] |
| 10 | **LOCAL RES ← CAR completion** | V2.1 16 × 64, V2.2 32 × 64 (1 mismatch each) | launch → valid = 289 ps control tree + 431 ps clk→Q into the 10 fF RES net = 720 ps; only 80 ps of it in the 15-tick window | **k_local = 16**. In A2 the only use is CAR → row (STORE_CAR), whose write starts ≥ 850 ps after the strobe (t_wsu 2) | **R-RC** (16 × 64 full array SS / FF: 0 failures; 64-row reduced circuit: pass) | `contract21_i21fb_{ss,ff}_l16_s8.json`; verify23 / verify23x [Sch] |
| 11 | sense-produced RES / CAR valid after the window | V2.1 | same register path | **k_sense = 8** for non-fused sense commands; a fused write part starts ≥ 900 ps after CAP | **R-RC** | as #10 |
| 12 | CAR-in-ADD setup 38 ps (16 × 64 SS, group 3) | V2.1 contract run | SA → (amux21) → carry21 → CAR D path against a fixed CAR strobe | **t_carq = 2** (+103 ps, projected array ≈ 141 ps); A2 also removes the amux21 stage from the SA1 path | **R-RC**; array confirmation **D-FA** | `timing_closure_validation.md` [Sch] |
| 13 | FF hold 98 ps (LOCAL CAR ← 1, 16 × 64) | V2.1 | intra-command strobe / data timing on the control tree | unchanged by the contract; positive | **R-V** (16 × 64 FF) | `contract21_i21fb_ff_l16_s8.json` |
| 14 | transparent latches for RES / CAR / TAG | V2.3 §5 | 0.5 ns strobes outlast SAE and the CAR update in the same command | rejected: edge-triggered dffs kept | **AV** (negative result) | `v23_peripheral_complexity_breakdown.md` |

## 3. Sensing

| # | issue | found | mechanism | resolution | status | evidence |
|---|---|---|---|---|---|---|
| 15 | **sense-amplifier mismatch** | V1 (σ 34 mV TT), V2.3 Phase E | random offset of the 1 µm input pair | guard G = \|μ\| + 3σ + 20 mV = 115 / 135 / 154 mV (SS / TT / FF) from 100-sample MC; verified margin 205 / 267 / 282 mV ≥ G | **R-RC** for the guard. σ has ±7 % statistical uncertainty, and the 20 mV Vref allowance is assumed, not measured. **No yield claim** (**D-FA**: larger MC) | `sa23_mc.json` [MC]; verify23 [Sch] |
| 16 | single-ended margin halving and the off-centre Vref | V2.2 root cause | I+ compares one line with Vref: half the differential signal; Vref 0.70 was off-centre | Vref 0.80 VDD; development window 0.50 ns at 64 rows (earliest guarded 0.41 ns at SS) | **R-RC** | `iplus23.json` [A from M]; verify23 [Sch] |
| 17 | **asymmetric threshold drift** (skewed differential pair, D1) | V2.3 Phases B / D / E | threshold moves 17.5 → 72.5 mV with common mode (SS) and 62 / 88 / 128 mV over corners; skew does not reduce σ; the 01 class is sign-ambiguous | **D1 terminated**: no window in any of the six bounded configurations | **AV** (negative result, not an optimization) | `v23_sensing_architecture_selection.md` §3; `phaseD_c9.json` |
| 18 | **common-mode collapse** | V2.2 E1 (B2, minimum pitch) | both lines pulled down → the StrongARM's input CM collapses; resolution 214 ps → ≥ 0.5 ns at SS | A2 compares each line with a fixed Vref (0.80 VDD), so its input CM is bounded by the reference; occurs only with unshielded minimum-pitch bitlines (see #23) | **AV** for A2's single-ended SAs; **D-PI** (keep the Metal2 shields) | `v22_sensing_experimental_validation.md` §5 |
| 19 | **sense-amplifier kickback** | V2.2 E3 | regeneration kicks the BL relative to the Vref node: +90 ps to the guarded window at 256 rows SS; 75 mV onto a 20 fF line | at 64 rows the frozen window 0.50 ns contains a +90 ps reserve over the 0.41 ns earliest window. The verify23 margin is measured at SAE on the full circuit, so kickback during the sensing window is included | **R-RC**; input isolation not needed at 64 rows | V2.2 §2.3; verify23 [Sch] |
| 20 | **replica timing** | V2.1 / V2.2 literature options | fixed-delay SAE does not track PVT | not needed: the tick schedule is corner-independent and verified at SS / TT / FF; the completion items are register / buffer paths (a replica would track them, a replica bitline would not) | **AV** (not adopted) | `architecture_decision_v21.md`, `architecture_tradeoff_study.md` |
| 21 | **reference loading / distribution** | V2.1 / V2.2 | Vref line with a 200 Ω pin + 20 Ω per column and a 2 × 2 µm decap per column tap; kickback on the shared line | measured margin is taken against the local `vref<c>` at SAE (ripple included); Vref ripple within the 20 mV allowance at 16 / 32 × 64 | **R-RC**. The **Vref generator is an ideal source** (not implemented) → **D-FA / D-PI** | `parasitics.json`; verify23 |
| 22 | hybrid read path (H1, separate differential read SA) | V2.3 §9B | would shorten only READ (0.41 → ≈ 0.2 ns) | not adopted: < 4 % of kernel time for +21 T per column | **AV** (negative result) | `v23_final_ppa_comparison.md` §4 |

## 4. Array and physical

| # | issue | found | mechanism | resolution | status | evidence |
|---|---|---|---|---|---|---|
| 23 | **bitline coupling** | V2.2 E1 (extraction) | foundry topology: 2.3 % BL–BL coupling (Metal2 shields), no effect on the margin (≤ 4 mV); unshielded minimum pitch fails both columns | requirement for layout: keep the supply shields between bitline pairs | **D-PI** | `v22_sensing_experimental_validation.md` §5 [Sch, extraction] |
| 24 | storage disturbance (read / half-select) | V1 – V2.3 | access devices load the storage node during development | verify23: ≤ 0.121 / 0.154 / 0.214 V (SS / TT / FF), unchanged in character from V2.2 (≤ 0.224 V FF). Low-node rise / high-node droop split in `v23_instruction_timing_contract.md` §3 | **R-RC** | verify23, wave23 [Sch] |
| 25 | split-WL cell area | V2.1 | the second WL track per row; no layout | device counts are not area; the A2 vs B ordering (3–4 % in devices) could reverse at layout | **D-PI** | `v23_final_ppa_comparison.md` §3.4 |
| 26 | control-distribution energy / delay at 64 columns | V2.1 / V2.2 | 32–34 % of command energy; the tree sets the completion items | measured on the 16 × 64 arrays (k 16 / 8) and reused for 64 × 64 pricing; sensitivity ×0.5–×2 does not change any A2 conclusion | **R-RC** (16 × 64); 64 × 64 **D-FA** | `v23_final_ppa_comparison.md` §6 |

## 5. Architecture

| # | issue | found | mechanism | resolution | status | evidence |
|---|---|---|---|---|---|---|
| 27 | **computational-column complexity** | V2.3 §4 | I+ 219 T; amux21 22 T only for OPR, paid by every sense command (7–8 % energy, one gate level in the CAR setup path) | A2 (`col_i21`): 197 T per column, from the netlist (96 N / 101 P, ΣW 134.4 µm); peripheral total 15 014 T at 64 × 64 | **R-V** (netlist accounting) | `count23.json` |
| 28 | **removed instruction functionality** (OPR / RES operand) | V2.3 §6 | without amux21, RES cannot be operand A; a single-row READ must use both ports; unreused chained expressions need a row write | intermediates go to a row (fused OP → row). Cost measured: expr +9 % energy / +8–9 % time vs A1; READ-heavy select / max / min +6–13 % energy vs A1. No workload becomes unsupported; 32 / 32 correct | **R-V** at architecture level [F, A from M] | `final23.json`; `v23_final_ppa_comparison.md` §4 |
| 29 | RESET as a single command | V2.3 freeze audit | `col_i21` has no clear net; the model listed RESET as 31 ticks | RESET is defined as LOCAL CAR ← 0 ; LOCAL TAG ← 0 (62 ticks); model corrected | **R-V** [F] | `cim/v23/model.py`, `tests/test_v23_model.py` |
| 30 | ISA forms not exercised by verify23 (OP → TAG, READ NOT → TAG, LOCAL TAG ← 0 / 1 / CAR, TAG-masked fused add, masked STORE_CAR, masked fused logic, inverted MOVE, OP without destination, in-place add) | V2.3 freeze audit | coverage gap, not a failure | supplementary program `verify23x` on the frozen circuit at SS / TT / FF | **R-RC** | `verify23x_i21_*.json` [Sch] |

## 6. Simulation infrastructure

| # | issue | consequence | handling | status |
|---|---|---|---|---|
| 31 | controller / timing generator not simulated (ideal PWL control at the first buffer input) | controller energy excluded from all PPA numbers | stated with every energy figure | **D-FA** (RTL + synthesis in V3 / V2.4) |
| 32 | Vref generator ideal | reference generation energy and error not modelled | 20 mV allowance assumed in G | **D-FA / D-PI** |
| 33 | 64 × 64 not simulated in one netlist | 64-column control tree absent from the 64-row run; 64-row loading absent from the 16 × 64 runs | the two reduced circuits cover complementary items; 64 × 64 regression is V2.4 | **D-FA** |
| 34 | evaluator bug in the first verify23 run | 17 mem failures per corner were artefacts: fused pairs were compared with the golden state before the write part | fixed (gold[i + 1]) before the reported runs; the preserved `t_gw 9` files still carry the artefacts (17 / 17 / 17), and only the 20 SS `wl_at_end` failures are physical | **R-V** |
| 35 | ppa23 first run crash (missing far-end WL probes) | 5 simulations repeated | `verify23.probes()`; log `ppa23_crash_noprobes.log` | **R-V** |
| 36 | `ppa23.json` doc string stated t_gw 9 | metadata only: all A1 / A2 / B1 runs used t_gw 12 (stored `cfg`, WRITE = 51 ticks) | doc regenerated by `ppa23.py price`; previous file kept as `ppa23_c9c7019.json` | **R-V** |
| 37 | 100-sample MC | σ ±7 %, guard ±20 % (3σ) | no yield claim | **D-FA** |
| 38 | 14 GB machine | full arrays ≥ 32 × 64 take 4–5 h and 7+ GB per run | 64 × 64 planned for the larger machine | **D-FA** |
