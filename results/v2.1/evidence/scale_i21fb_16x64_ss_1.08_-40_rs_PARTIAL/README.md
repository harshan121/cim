# I+ 16 x 64, SS 1.08 V -40 C: PARTIAL evaluation (no re-simulation)

Source: `scale_i21fb_16x64_ss_1.08_-40_rs_EVALFAIL` (complete transient; ck_res of groups 1 and 2 not saved).
Method: `scripts/v21/recover21.py`. The regenerated netlist was verified identical to the simulated one outside
the `.control` block; then `evaluate(partial=True)` ran on the stored output.

| Metric | Value | Coverage |
|---|---|---|
| Mismatches | **1** (command 12, `LOCAL RES <- CAR`, field RES) | all 64 columns, all probed cells |
| RES setup slack (min) | 129 ps | columns 0-15 and 48-63 only (16-47: clock not saved) |
| RES hold slack | not measured: no latch-input transition within 0.6 ns after any strobe | columns 0-15, 48-63 |
| Sense margin (min) | 370 mV | all columns |
| Disturbance (max) | 0.107 V | probed cells |
| Energy (program) | 132.4 pJ | complete |

## Diagnosis of the mismatch (from the waveforms)

- Command 12 window: 30.85-31.60 ns (local transfer, t_lset = 10 ticks).
- **ck_res reaches the columns at 31.81 ns** (groups 0 and 3 within 1 ps). The hierarchical tree's insertion delay
  (about 0.34 ns at SS -40 C) places the strobe 0.21 ns **after the end of the command window**.
- The latch input r carries the correct CAR pattern at the strobe (setup slack 218 ps) and does not change afterwards.
- The harness checks the state at window end + 10 ticks (32.05 ns). At that instant RES is still switching
  (clock-to-Q at SS). Columns going 0->1 have crossed VDD/2 and columns going 1->0 have not, so all read 1.
- By 32.25 ns RES holds the correct value in every probed column and keeps it.

**Classification: timing failure against the harness's command-completion criterion (state valid 0.5 ns after the
command window). Not a logic failure.** In a 64-column array with the selected control tree at SS -40 C, the
10-tick local transfer is shorter than the strobe insertion delay plus clock-to-Q. The result becomes valid about
0.65 ns after the nominal end of the command. The next consumer of RES is much later, but that does not meet
the criterion. It was not observed at 16 x 4 (flat buffers) or in the TT arrays up to 16 x 32.

No threshold was changed. Possible remedies (not applied; V2.1 is frozen until the 64-column results are complete):
a longer local transfer at wide arrays (e.g. t_lset 14), or an early launch of the local-transfer strobes to
compensate the tree delay.
