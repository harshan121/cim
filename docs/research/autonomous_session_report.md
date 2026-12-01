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

## 4. Answers (evidence as of 17:55)

1. **Best command timing strategy:** an explicit completion contract; the circuit is unchanged.
   - **Dependency-aware issue (M3):** a static valid-by table per command class (`architecture_tradeoff_study.md` §2.1). It keeps today's throughput. Measured: no stall at 64 columns; the tightest real pair (sense-produced CAR → immediate local consumer) has 187 ps setup at SS [M-red].
   - **Simplest alternative (M2-lite):** +4 ticks per local transfer. It removes every completion violation at SS / 64 columns [M-red] for +0.8 % workload latency.
   - **Rejected:** an earlier strobe launch (setup failures at t_lset 6 [M-red]) and a narrower strobe (pulse-width failures at 200 ps [M-red]).
2. **Register:** retain `dff`. `dff_q2` (2× output inverter) is the only worthwhile upgrade: −70 ps clk → valid at SS, same clock pin, setup unchanged, +1.8 % column gate width. Worth adopting only for M2-strict or ≥ 256 columns [M-char, validated method].
3. **Control distribution:**
   - existing 2-level tree, G = 16, up to 64 columns;
   - **from 128 columns, G1**, the global driver sized by logical effort (2 stages, final NMOS 4.5 / 6.4 µm at 128 / 256 columns, local unchanged). Measured at SS: −37 / −120 ps (128 / 256 columns), pulse width at 256 restored 426 → 493 ps, +5 % energy [M-red];
   - **rejected (measured):** equal-effort whole-path tapering (no gain at 256, +47 % energy), an extra hierarchy level (+92 ps at 64), local pulse regeneration (+123 ps at 64), group 8 (pulse collapse at 256);
   - replica timing is not needed.
4. **Monolithic 128 / 256 columns:** timing-sufficient with G1 at the schematic wire model. At 256 columns, SS: tree 449 ps [M-red], launch → valid ≈ 880 ps, dependency slack ≈ +370 ps [A from measured parts]. The existing tree gives 569 ps and ≈ +250 ps. **Wire sensitivity, measured since [M-red]:** with the existing tree, 256 columns **fail** under both pessimistic wire cases: pulse width 249 ps < 290 ps at R × 3 / C × 1.5, and a collapsed pulse at R × 10 / C × 2.5. 64 columns hold (+23 / +78 ps). G1 under wire scaling is not yet measured. Until it is, and until extraction exists, **monolithic 256 columns is not credible; 128 columns with G1 is, and banking (4 × 64) is the safe choice for 256**.
5. **Hierarchy / banking:** beyond about 256 columns, or earlier if extraction gives ≥ 3× the schematic wire R. Precedent: 4 × 128 × 256 arrays per bank with a central controller and shared logic [P, Wang JSSC 2020].
6. **Largest credible subarray (current evidence):**
   - I+: 64 rows × 64 columns verified (16 × 64 full array at TT; row evidence to 64 rows); 64 × 256 with the global-driver resize [A];
   - B2: 256 rows per column unit is supported by differential sensing (+0.40 ns at SS [M, single column]).
   - Neither combined macro was simulated as a whole.
7. **I+ against B2: yes, for compute; no, for storage density.**
   - Measured 64-column costs, 42 workloads, both all-correct: I+ / B2 = **energy 0.83, latency 0.78, EDP 0.65** (geomean) [M-arr costs].
   - B2 is faster on feedback chains (latency 1.09–1.16).
   - B2 supports **≈ 4× the rows per column unit** (256 vs 64 within the same SS window [M]), which is **≈ 2.3–2.6× storage density** [E].
   - B2 can also skip precharge before writes (measured safe at SS / TT / FF); I+ cannot (disturbance up to 0.337 V at FF). With that B2-only gain, I+ / B2 = latency 0.82, EDP 0.68.
   - **I+ is the better architecture for compute-dense use; B2 for capacity.** I+ can trade +0.64 ns per two-operand access for 256 rows [A].
8. **Column simplification:**
   - keep the feedback mux (halves chained commands);
   - fused compute + writeback ≈ 3 %: reject;
   - skipping precharge before writes: **rejected for I+** (disturbance +89–141 mV), **accepted for B2** (no change) [M, 16 × 4 screening];
   - column-unit sharing between bitline pairs: a density option needing layout.
9. **Needs layout / extraction:**
   - column-unit area and pitch (periphery ≈ 90 % of area at 16 rows; the main density uncertainty);
   - RES-net capacitance (the dominant register delay);
   - control-wire R / C (decides monolithic vs banked beyond 128 columns);
   - bitline C (row limits ±50 %);
   - IR drop and Vref coupling (I+).
10. **Next highest-value experiment:**
    - shortened 16 × 64 contract validation at SS and FF (about 1 h each, **pending approval**);
    - then the first layout slice (one column of each architecture, 16 rows), which fixes the density and wire-dependent conclusions.

## 5. Snapshot 20:20 (latest)

**Completed since 18:59:**
- TT tree variants: the ranking matches SS; the model is within +2 … +4 % at TT [M-red].
- Wire sensitivity: 64 columns robust. 256 columns with the existing tree fail at both pessimistic wire cases (pulse width / pulse collapse) [M-red]. This **tightens answer 4**: monolithic 256 is now conditional on G1 passing a wire-scaled check and on extraction.
- **I+ 16 × 64 SS full array re-run** (123 min, all group clocks saved, full evaluation): 1 mismatch, command 12 RES ← CAR at the window-end check. That is the known completion defect, reproduced deterministically. The waveform checker finds **864 / 864 captures correct** (419 after the window end), with 0 setup / hold / data / glitch failures; command 12 settles 640 ps late [M-arr]. That is the "before" for the contract validation: the failure is reproduced on the complete macro, and its cause is still completion timing only.

**Running:** B2 16 × 64 SS full array (scheduler, started 19:39, about 2 h, ≈ 6 GB at its peak), the last queued full-array job. Nothing else is queued.

**Pending approval:**
1. Shortened 16 × 64 contract validation, t_lpost = 4, at SS then FF (about 1 h each, ≈ 1.7 GB), after B2 SS finishes.
2. G1 under wire scaling at 128 / 256 columns (reduced circuit, 2 × 5 min). Cheap, but outside the approved queue.

## 6. Final consolidated status (2026-12-01 00:50)

**Status classes:**

| Class | Meaning |
|---|---|
| Measured | transistor-level simulation, or field-solver extraction, of the stated circuit / geometry |
| Analytical | derived from measured parts by a stated formula |
| Provisional | the user's decision on the current evidence |
| Unvalidated | an assumption not yet checked |

The full decision record is in `architecture_decision_v21.md`.

### 6.1 Measured

**Root cause.** Command completion, shared by I+ **and** B2. The local-transfer result is valid 640 ps after its window; it was never a functional failure.
- I+ 16 × 64 SS: 864 / 864 captures correct.
- B2 16 × 64 SS: the identical failure (`LOCAL RES ← CAR`), with the same completion times (640 / 290 ps).

**Timing contract k_local 16 / k_sense 8 (schedule-only).**

| Check | Result |
|---|---|
| Reduced circuit, SS / FF / tight programs | all captures in their own window; 0 failures |
| **Full array, shortened worst-path program, SS** | 0 mismatches; completion ≥ 120 ps; hold ≥ 143 ps |
| **Full array, shortened worst-path program, FF** | 0 mismatches; completion ≥ 460 ps; hold ≥ 98 ps (unchanged) |

**CAR setup in ADD is the smallest margin:** 38 ps on the full array (SS), 77 ps on the reduced circuit. `t_carq` = 1 / 2 gives 129 / 180 ps (reduced, SS), with hold unchanged at SS and FF.

**Matched I+ vs B2 (TT, SS; measured per-command costs).**
- I+ / B2: energy 0.83; EDP 0.63 (strategy B) … 0.65 (strategy C).
- B2: 2.5× sense margin, ≈ 4× rows, faster on feedback chains.

**Control trees (reduced circuits, endpoint coverage).**
- Existing tree at 256 columns: collapses (0 / 256 endpoints).
- **Centre-fed G1: valid at every wire corner**, including Miller (666 ps).
- Repeaters: rejected (1.2–1.45 ns).
- 4 × 64 with a G1 spine: valid but slower.
- 128-column wordline with inv2 4.5: 215 ps ≤ the validated 224 ps.

**Capacitance test structures (FasterCap reference, 2.5D and Magic cross-checks).**
- Dense min pitch: 0.26 fF/µm (85 % coupling).
- In the model's terms: C ×2.0–2.6 quiet, ×3.7–4.7 Miller; designed trunk ≤ ×2.9.

### 6.2 Analytical

- Cost of closure:
  - A +27 / +30 %;
  - B +11 / +13 %;
  - C +0.6 / +0.4 % (I+ / B2).
- `t_carq` = 2: ≤ 2.3 % per arithmetic command; array CAR setup projected ≈ 141 ps.
- 2 × 128 contract k: k_local 18, k_sense 11.
- PDK bounds: R ×0.4–1.9 (the R × 3 / × 10 study cases are not physical).

### 6.3 Provisional decisions (user)

- I+ primary, B2 permanent reference (no universal-superiority claim).
- 2 × 128 centre-fed G1 provisional, 4 × 64 fallback (not triggered by the extraction).
- `t_carq = 2` proposed.
- No Monte Carlo until deterministic closure and a full regression.

### 6.4 Unvalidated

| Assumption | Status |
|---|---|
| `t_carq = 2` on the full array | projection only |
| The full regression with the final configuration | not run |
| Area | estimate: 2.5–4.0 µm² per transistor; no column-unit layout |
| Vias, the real column routing, wide-line field-solver convergence (S4 GMRES), and the Galerkin vs collocation disagreement | open |
| 2 × 128 memory (≈ 21 GB) and runtime (6–9 h) | estimates |
| Interim guard (100 ps) | no Monte Carlo yet |

### 6.5 Running simulations

None. All queues are drained; the reduced queue, the contract chain and the extraction passes have finished.

### 6.6 Recommended next stage

1. **Review** the final timing configuration (k_local, k_sense, `t_carq = 2`; the 2 × 128 k values 18 / 11) and the extracted interconnect assumptions.
2. **Full regression** on 16 × 64 with the final configuration (full program, SS / FF). This is an expensive full-array campaign: **needs approval**.
3. Then the 2 × 128 run on the 32 GB machine (prepared: `results/v2.1/queue/prep_2x128/`).
4. In parallel: the column-unit layouts (I+, B2), for area and the RES-net C; vias in the capacitance structures.
5. Review the Monte Carlo readiness criteria (`architecture_decision_v21.md` §9).

