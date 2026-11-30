# Autonomous session report: control timing, scaling and architecture (2026-11-30)

**Status:** living document, updated at each milestone. The per-event record is in `experiment_log.md`.

**Labels:**

| Label | Meaning |
|---|---|
| [M-arr] | full array |
| [M-red] | reduced transistor-level circuit (validated against the array within 1 %) |
| [M-char] | primitive characterization |
| [A] | analytical from measured parts |
| [X] | extrapolation |
| [H] | hypothesis |
| [P] | literature, primary text |

## 1. What is running (see the end of this file for the latest snapshot)

- B2 16 × 64 TT full array (started 15:35, about 2.7 h, ≤ 6 GB).
- Reduced-circuit queue, one job at a time, nice 15:
  - TT dependency test;
  - the post-strobe / earlier-launch / narrow-strobe sweeps (SS);
  - FF hold test;
  - B2-style differential row sweep;
  - tree variants and wire sensitivity.
- Matched slow-corner full arrays (I+ re-run, B2) remain queued after B2 TT, about 3 h each. They are candidates for the 32 GB machine.

## 2. Key results so far

1. **The 64-column failure is a command-completion defect, not a functional one.**
   - All 544 RES / CAR captures in the stored array are correct [M-arr].
   - All 22 capture events and 3 writebacks of a worst-case dependency program at SS / 64 columns are correct, including TAG 1→0 before a masked write and RES 1→0 before an unmasked write [M-red].
   - Local transfers complete 480–660 ps after their window.
   - Every consumer samples ≥ 0.7 ns after its producer is valid.
2. **It is not mainly a width effect:**
   - at 16 columns and SS the same overrun occurs (563 ps after the window) [M-red];
   - 16 → 64 columns adds about 70 ps [M-red].
3. **Delay budget at SS / 64 columns:** strobe launch → RES valid 722 ps = 300 ps distribution + 424–430 ps register clk → valid [M-arr, M-red, M-char]. Only 90 ps of it lies inside the command window, because the strobe launches 2 ticks before the window end [code].
4. **Distribution:**
   - intrinsic ≈ 220 ps (4 stages);
   - the width-dependent part is the fixed-size global driver: 32 ps at 16 columns, 310 ps at 256 columns [A];
   - wire Elmore < 15 ps with the schematic wire model [A];
   - pulse integrity: 520 → 511 ps, skew ≤ 3 ps [M].
5. **Register:** keep `dff`. `dff_q2` (output inverter 2×) is the only worthwhile upgrade: −70 ps clk → valid at SS, no control-loading penalty, setup unchanged [M-char, validated method].
6. **I+ 16 × 64 TT full array:** 0 mismatches; setup 390 / hold 433 ps; margin 413 mV; disturbance 0.142 V [M-arr]. 64-column I+ cost table built.

## 3. Bugs found and fixed this session (measurement integrity)

| Bug | Effect | Fix |
|---|---|---|
| Save list missing middle-group clocks | first SS 16 × 64 evaluation crashed | all groups saved; partial evaluation of the stored run |
| Capture sampled against the command boundary | false failures | strobe-launch association (`checker21`, 11 tests) |
| Ideal SA stimulus 350 ps late | false setup failures | calibrated to 1 % |
| Residual bitlines counted as writes | false writeback corruption | motion / `wen`-based check |
| Own setup/hold implementation | 279 vs 171 ps | validated V2 method imported, gate passed |
| Pulse-width test with a shared, overloaded clock buffer | false 500 ps minimum | one buffer per flip-flop |
| Queue runner `pgrep` matching its own shell | stall | `/proc`-based detection |
| Two global OOMs (full arrays) | lost runs | save-only storage, per-job units in a capped slice, measured estimates |

**Every invalid result is recorded and excluded.** None was used for a conclusion.

## 4. Answers (current evidence; final version at session end)

1. **Command timing:** an explicit completion contract.
   - Preferred: **dependency-aware issue (M3)**, a static valid-by table per command class. It keeps the present throughput: no stalls occur at 64 columns.
   - Fallback: fixed in-window completion (M2), +13 ticks per local transfer at SS.
   - An earlier launch is limited to ≤ 210 ps at zero setup margin.
   - *Sweeps pending to confirm.*
2. **Register:** retain `dff`; `dff_q2` if M2 is chosen or for ≥ 256 columns.
3. **Control distribution:**
   - the existing 2-level tree (G = 16) up to 64–128 columns;
   - from 128 columns, a logical-effort-sized global driver (2 stages, final NMOS 4–9 µm) [A, check queued];
   - no local pulse generation or replica timing needed.
4. **Monolithic 128 / 256 columns:** sufficient for timing with the global-driver resize at the schematic wire model. Dependency slack at SS stays positive to about 1024 columns [X]. With pessimistic extracted wiring (R × 10, C × 2.5), 256 columns roughly doubles the tree delay, and banking is then preferable [A].
5. **Hierarchical / banked organization:** beyond about 256 columns, or earlier if extracted wire RC is ≥ 3× the schematic model. The published precedent uses 4 × 128 × 256 arrays per bank with a central controller [P].
6. **Largest credible subarray:**
   - 16 × 64 verified (TT full array; SS completion is a contract issue);
   - 64 × 64 credible from separate row and column evidence (not simulated as a whole);
   - 128 rows marginal for I+ (single-ended).
7. **I+ against B2:** pending the B2 64-column measurement.
   - 4-column debug data: I+ about 0.88× energy, 0.62× latency, 0.55× EDP.
   - The structural density question (rows per column unit: B2 differential) is open; the row study is queued.
8. **Column simplification:**
   - keep the feedback mux (halves chained workloads);
   - fused compute + writeback is not worth it (≈ 3 %);
   - skipping precharge before writes (≈ −10 % add latency) is a candidate [H];
   - column-unit sharing is a density option, a layout question.
9. **Needs layout / extraction:**
   - column-unit area and pitch (periphery is ≈ 90 % of the area at 16 rows);
   - RES-net capacitance (clk → Q);
   - control and bitline wire C (row limit; 128-row margin ±50 %);
   - IR drop;
   - Vref coupling (I+).
10. **Next experiment:** shortened 16 × 64 contract validation at SS and FF (about 1 h each), **pending approval**, then the first layout slice.
