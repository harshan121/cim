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
