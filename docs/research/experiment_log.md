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
