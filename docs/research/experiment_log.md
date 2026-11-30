# Control-timing / architecture study: experiment log (autonomous session, 2026-11-30)

Health monitor: `~/cim-queue/mon/monitor.log` (every 10 min: memory, ngspice jobs, failed units, kernel OOM messages).
Reduced-job queue: `~/cim-queue/ctrl/{jobs.txt,done.txt,ctrlq.log,out.log}`. Full-array queue: `~/cim-queue/v21/sched.log`.

| Time | Event | Result / decision | Commit |
|---|---|---|---|
| 13:24 | Phase A reconstruction from stored waveforms | strobe 2 ticks before the window end; launch-to-valid 722 ps (298 + 424) | 15b2f77 |
| 13:38 | Reduced circuit B2 correlation | tree / clk-to-valid within 1 % of the array | 78026d1 |
| 13:45 | char21 TT / SS | FO4 79 / 127 ps; Cg about 2.0 fF/µm; RES load 10 fF; min pulse 80 / 120 ps | 53e93b7 |
| 13:54 | scal21 existing_g16 TT / SS | 64 columns: 199 / 301 ps; 256 columns: 369 / 569 ps | 53e93b7 |
| 14:04 | reg21 SS (first) | **invalid**: setup/hold sampled before Q was valid (t_su 274 vs validated 171); fixed and re-queued | 53e93b7 |
| 14:20 | dep21 SS (first) | **invalid**: sampling used the command boundary; SA stimulus 350 ps late; discarded | – |
| 14:40 | checker21 + 10 synthetic tests; real-array check | 544 / 544 captures correct; command 12 settle 640 ps (manual 635) | 53e93b7 |
| 14:45 | Runner stall | `pgrep -f` matched its own shell (fake "pending" job); fixed | 8aa18d3 |
| 14:46 | 16-column discriminator (H2) | RES valid 563 ps after the window (predicted 569): the overrun exists at 16 columns | 8aa18d3 |
| 14:57 | dep21 SS corrected (evaluated from the stored raw data) | 22 captures and 3 writebacks correct, incl. worst-case hazards; local transfers settle 480–660 ps after the window | 5996086 |
| 14:58 | Writeback check false positive | residual bitline levels (no precharge in the reduced circuit) read as drives; fixed + test | 5996086 |
| 15:00 | model21 calibrated (κ 0.82) | −5..+9 % at 16–256 columns; variant predictions recorded before simulation | 5996086 |
| 15:05 | reg21 SS (sampling fixed) | **gate failed**: control dff@3fF gave D→1 setup 279 ps against the validated 171 ps; reg21 setup / hold not used (clk→Q at the RES load is valid: dff 360 / 430, q2 303 / 360, q4 345 / 384, ob3 350 / 390 ps) | 9e1ba4a |
| 15:12 | regsh21 (validated V2 method imported unchanged) | **gate passed**: dff@3fF reproduces 171.0 / −11.3 ps. q2: t_su 181, t_h +7. q4, ob3: no passing capture of 1 at any offset with a 0.3 ns pulse | – |
| 15:15 | Hypothesis: q4 / ob3 need wider clock pulses (output stage loads the slave node) | pulse-width sweep queued (regpw21); rejection if min width > 0.5 × the 511 ps array pulse | – |
| 15:18 | Model extended (1024 columns, LE global driver) | width dependence = global stage 2 (32 → 310 ps, 16 → 256 columns); LE global keeps dependency slack > 0 to ~1024 columns (extrapolation) | 9e1ba4a |
| 15:25 | rows21: single-ended criterion validated on stored V2 data (12 / 12 exact) | differential (B2-like) row sweep queued: hypothesis ≥ 2× rows | – |
| 15:25 | B2 local-transfer path = I+ (same rsel / dff / carry_latch / wpath / amux / tree) | the scheduling fix applies to both identically | – |
| 15:25 | Fused compute + writeback | rejected analytically: saves ≈ 3 % (precharge still needed after the read). Skipping precharge before writes: candidate, untested (needs cells) | – |
| 15:24 | regpw21 v1: every variant min width 500 ps (SS) | **test artifact**: one `cbuf` drove 8 flip-flops → runt pulses; direct trace showed a correct capture at 300 ps; fixed (one cbuf per flip-flop) | c2e91f3 |
| 15:27 | regpw21 v2 | min clock-high width at SS: dff / q2 / ob3 300 ps, q4 350 ps (≈ 290 ps at the pin); TT 200 ps. Edge-rate dependent (120 ps with 50 ps edges). Explains q4 / ob3 failing the 0.3 ns setup/hold test. **Prediction recorded**: the 200 ps-strobe sweep will fail at SS | c2e91f3 |
| 15:35 | **I+ 16 × 64 TT full array** | 0 mismatches; setup 390, hold 433 ps; margin 413 mV; disturbance 0.142 V; 171.3 pJ; 160 min, 5.57 GB | 047696a |
| 15:35 | B2 16 × 64 TT full array started | expected ≈ 18:15 | – |
| 15:35 | regsh21 TT | gate passed (88.9 / −20.6 ps); all output-stage variants identical at TT | 047696a |
| 15:45 | regsh21 SS with a 0.5 ns clock | dff 162 / −40, q2 162 / −31 ps; q4 / ob3 setup undefined (method samples Q too early for slow outputs) | 6e32b22 |
| 15:45 | **Register decision** | keep `dff`; q2 the only worthwhile upgrade (−70 ps), only if contract M2 or ≥ 256 columns | 6e32b22 |
| 15:56 | dep21 TT base (64 columns) | 0 architectural failures; local transfers settle ≤ 400 ps after the window (harness check met 13 / 13); setup ≥ 391, hold ≥ 117 ps | – |
| 16:08 | **dep21 SS, t_lpost = 4** (H1 test) | settle 660 → 460 ps after the window (−200 ps = 4 ticks, 1:1 as predicted); harness violations 11 → 0; setup / hold unchanged (184 / 143); 0 failures. **H1 confirmed**: completion is a scheduling allocation | – |
| 16:19 | dep21 SS t_lpost = 8 | settle 260 ps after the window (1:1 again), 0 failures, setup / hold unchanged | – |
| 16:31 | **dep21 SS t_lset = 6 (launch 4 ticks earlier), t_lpost = 8** | **18 setup failures** (`TAG ← 1`, slack −13 ps): an earlier launch is NOT safe at SS (prediction confirmed). Minimum t_lset ≈ 7 at zero margin; ≥ 8 for an 80 ps guard | – |
| 16:35 | **Coverage gap identified** | the dependency program never puts a CAR-producing local transfer immediately before a CAR-consuming one (estimated slack ≈ +50 ps at SS, existing timing). Dedicated `tight` program queued (existing timing and t_lpost = 4). Until it reports, "no legal sequence fails" is **not** established for this pair | – |
| 16:42 | dep21 SS, 200 ps strobe | capture failures in most local and sense captures; re-classified as **pulse_width_fail** (new checker class with the characterized minimum width; synthetic test added). Prediction (15:27) confirmed: strobe ≥ ≈ 290 ps at the pin at SS | – |
| 16:53 | **dep21 FF 1.32 V 125 °C** (hold corner) | 0 architectural failures; minimum hold slack 99 ps (SS 143 ps). FF SA stimulus delay scaled by FO4 (not array-measured) | – |
| 17:08 | **dep21 tight** (SS, existing timing and t_lpost = 4) | 0 architectural failures. CAR ← const → x ← CAR is safe by construction (the result-select mux already drives D to the constant during the producer: D does not change, setup ∞). The real tight pair is sense-produced CAR → immediate local consumer: setup 187 ps. The +50 ps estimate (16:35) was pessimistic: it ignored the K path. **Gap closed by measurement** | – |
| 17:41 | **rows21: differential (B2-like) vs single-ended (I+) development** | t149 at SS: 64 rows 0.38 vs 0.70 ns; 128 rows 0.49 vs 1.04; 256 rows **0.70** vs 1.74; 512 rows 1.12 vs none. TT 256: 0.41 vs 1.04. Disturbance identical. **Hypothesis (≥ 2× rows) confirmed: ≈ 4×** (256 vs 64 rows inside the 1.10 ns SS window) | – |
| 17:36 | **B2 16 × 64 TT full array** | 0 mismatches; setup 390 / hold 433 ps; margin 1261 mV; disturbance 0.136 V; 191.6 pJ; 121 min, 5.81 GB. The I+ 16 × 64 SS re-run started automatically (matched slow-corner queue) | 6fb630f |
| 17:50 | **64-column I+ vs B2 (measured costs, 42 workloads, all correct)** | I+ / B2 geomean: energy 0.83, latency 0.78 (0.66–1.16), EDP 0.65 (0.49–1.01); B2 faster on feedback chains. The 4-column debug estimate (0.62) was optimistic | 6fb630f |
| 17:48 | No precharge before writes, SS | I+: 0 mismatches but **disturbance 0.197 V vs 0.108 V (+89 mV) → rejected for I+** (masked columns see an undriven, deeply discharged bitline with the wordline on [H]). B2: unchanged (0.105 V), candidate pending TT / FF | – |
| 18:03 | No precharge before writes, TT / FF | I+: disturbance 0.274 V (TT, baseline 0.143), **0.337 V (FF, baseline 0.196)**: rejected. B2: 0.137 / 0.188 V = baseline, 0 mismatches at SS / TT / FF: **accepted for B2** (−12 ticks per write). Effect on the comparison: I+ / B2 latency 0.78 → 0.82, EDP 0.65 → 0.68 (energy kept unchanged) | – |
| 18:35 | scal21 SS variants | valid: G8 (322 / 455 ps at 64 / 128; **256 columns: capture failure, the pulse collapses on the fixed global driver with 32 local loads**), G32 (328 / 397 / 531), regen (424 / 493 / 629: +123 ps at 64, rejected). Model within −12..+10 % where pulses are valid. **Invalid**: le_g16 (sizing ×10⁶ unit bug), hier3 (branch 0 tap floating), regen pulse width (fall anchored to the source). All fixed; the three SS runs re-queued | – |
| 18:36 | **Operational slip** | rewriting the runner's done-list truncated it (opened for writing before reading). Rebuilt from the runner log before any job re-ran. The le_g16 TT run had started with the buggy script: stopped and re-queued. The full array was not affected | – |
| 18:50 | scal21 SS, corrected | equal-effort whole-path (le): 292 / 362 / **577** ps (64 / 128 / 256), +22 % energy at 64. hier3: 393 / 453 / 568. regen: 424 / 493 / 629 (local pulse ≈ 230 ps). **None improves 256 columns; hier3 and regen are worse at 64.** The model's G1 (2-stage global driver, final 6.4 µm at 256 columns, local unchanged; predicted 427 ps) was **never simulated**: `gle_g16` added and queued | – |
| 18:59 | **scal21 G1 (`gle_g16`) SS** | 64 / 128 / 256 columns: 296 / 355 / **449 ps** (existing 301 / 392 / 569; model 294 / 346 / 427, +5 %). Pulse width at 256: 426 → 493 ps. +5 % energy, +12 µm gate width. **G1 validated** | 4f9208b |
| 19:20 | **scal21 TT variants** | G0 199 / 256 / 369 ps, G1 195 / 234 / 297 ps (64 / 128 / 256; model +2 … +4 %). Group 8 461, group 32 349, equal-effort 353, hierarchy 367 ps at 256. Regeneration: capture failures at every width (already rejected). Ranking identical to SS | – |
| 19:29 | **scal21 wire sensitivity, SS, existing tree** | 3 / 1.5: 324 / 444 / 725 ps, width at 256 = 249 ps (< 290 ps: **pulse-width failure**). 10 / 2.5: 379 / 588 ps; **256: pulse collapse** (width 0, energy 481 fJ). The apparent 639 ps at 256 is an artefact of the partial switching: flagged, not used. 64-column model holds (+2 / +4 %) | – |
| 19:39 | **I+ 16 × 64 SS re-run (full array, all group clocks saved)** | 123 min, 5.55 GB. 1 mismatch: command 12 (RES ← CAR), checked at window end: **the known completion defect, reproduced**. Setup slack 128 ps, margin 370 mV, disturbance 0.107 V, 132.4 pJ. B2 16 × 64 SS started automatically | – |
| 20:15 | checker on the re-run (all 4 RES groups, CAR groups 0 / 3; no simulation) | **864 / 864 captures correct**: 445 in window, 419 after. 0 setup / hold / wrong-data / glitch. Command 12 settles 640 ps after the window end in every group. Identical to the stored partial run on the common columns (deterministic reproduction). 640 ps (checker settle band) vs 563 ps (Phase A, 50 % crossing) is a metric difference, not a circuit difference. `checker_real21.py` now takes an evidence directory and an output name (default unchanged) | – |
| 20:15 | Waiter bug | the drain waiter's `pgrep -f` matched its own command line (same pattern as the earlier runner bug) and never fired. Stopped. No effect on any simulation | – |
