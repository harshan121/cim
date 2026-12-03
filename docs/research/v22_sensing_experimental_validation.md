# V2.2 experimental validation of the sensing and memory-depth root causes (E1–E4, completed)

**Starting point:** commit `6025fd8` (`v22_sensing_density_root_cause.md`) and the stopped campaign of commit `e17dd6e`. That version of this report is kept in git history.

**Continuation:** 2026-12-02. The stopped campaign was resumed, not restarted:
- every earlier result that used the current fixture was reused;
- nothing was simulated twice.

**What was not changed:** the V2.1 checkpoint, the PDK, the architecture netlists, the bitcells and the circuit fixture (`col22.py`). No Monte Carlo and no full-array simulation was run.

> **Status: complete for every item requested, with the limits in §11.**
> - Every guarded row-capacity point is **bracketed**: it passes at the reported window and fails 50 ps below it, on the 50 ps grid.
> - The only exceptions are two minimum-pitch cases that fail at every probed window, and B2 / I+ points at the 0.10 ns grid floor (reported as ≤ 0.10 ns).

| Item | Status | Content |
|---|---|---|
| E3: real B2 vs real I+ column, rows × corners × windows | **complete** | 34 guarded w_min searches; 34 development trajectories; 51 signal / energy runs; 8 V_crit checks |
| E1: coupling and sensing robustness | **complete** | 564 / 564 planned cases, plus 72 re-timed cases (audit, §1.7); 8 w_min searches under coupling |
| E2: reference-voltage sweep (0.70 / 0.75 / 0.80 / 0.83 / 0.86 × VDD) | **complete** | 25 guarded w_min searches (SS 128 / 192 / 256 rows, FF 128 / 256) |
| Fixture fairness audit | **complete** | §1.7; one timing error found in the E1 aggressor definitions and corrected; one guard asymmetry quantified |
| Validation of the analytical predictions | **complete** | §3 |
| Standby in energy per operation and break-even | **complete** | §7, using E4 and the measured restore energies |
| Matched 64-column I+ vs B2 cost table | **complete, with missing measurements listed** | §8 |
| 32 × 64 full arrays (I+, B2, SS) | **complete** (2026-12-03, run on this PC by user decision) | §13 |
| 64 × 64 full arrays | **not run**: deferred until the V2.3 sensing architecture is selected (V2.3 brief) | §13.5 |

**Labels:**

| Label | Meaning |
|---|---|
| [M] | measured: reduced real-column circuit, this campaign |
| [M-arr] | measured in the stored V2.1 full arrays |
| [M-PEX] | field-solver extraction |
| [A] | analytical from measured data |
| [X] | extrapolated beyond the deepest simulated row count |
| [E] | estimate |
| [CF] | counterfactual of the root-cause report |

---

## 0. Answers

### 0.1 Row capacity and margin

1. **The root-cause predictions hold on the real columns** (§3) [M].

   | Quantity | Root-cause prediction | Measured |
   |---|---|---|
   | Slope ratio of development time against N | 3.33 / 3.52 (SS / TT) | **3.24 / 3.46 / 3.55** (SS / TT / FF) |
   | Required-swing ratio (the analytical cause) | 3.22 / 3.47 | 3.23 / 3.37 / 3.47 (corner-specific) |
   | I+ rows inside its own 1.03 ns window (SS) | 139 (1.10 ns from the driver input, schematic C) | **139** (partly coincidental, §3 P2) |
   | B2 rows inside the same window | 500 (3.6×) | **476 (3.42×)** |
   | Pre-sense margin at 16 rows (SS) | 2.55× | **2.42×** (938 vs 387 mV) |

   - The margin ratio during regeneration (4.1× predicted) is only partly reproduced: **3.04×** [M], 2.6× as V_crit (the largest adverse offset still decided correctly).
   - The reduced-circuit Vref model is known to be optimistic for I+ here (§1.5).

2. **At the as-built timing, B2's row advantage largely disappears. The differential advantage is spent on a short window** [M]:

   | Corner | I+ rows (window 1.03–1.19 ns) | B2 rows (window 0.45–0.55 ns) | Ratio |
   |---|---|---|---|
   | SS | 139 | 171 | **1.22×** |
   | SS with 100 ps slack | 125 | 128 | **1.02×** |
   | TT | 266 [X] | 461 | 1.73× |
   | FF | 365 [X] | 595 [X] | 1.63× |

   - The **3.4× row advantage exists only when B2 is given the longer I+ window**: B2 then needs a sense command 0.58 ns longer (+12 ticks).
   - B2 can have short latency **or** deep bitlines, not both.

3. **The first failure mechanism, as rows grow, is development time for both columns** [M].
   - For I+ it is aggravated by SA kickback onto the bitline relative to the Vref node: this adds **90 ps** to the guarded w_min at 256 rows (SS) beyond the 149 mV crossing.
   - B2's kickback is common-mode: B2 adds 0–40 ps.
   - Read disturbance is flat in N, identical in the two columns, and below the 0.30 V limit at every corner (≤ 0.118 / 0.161 / 0.224 V at SS / TT / FF).
   - The held-high line survives at every Vref up to 0.86 × VDD.

### 0.2 Reference voltage (E2)

4. **A higher Vref extends I+ depth modestly but not to the next power of two** [M].

   | Vref | Rows at SS inside 1.03 ns | Root-cause prediction |
   |---|---|---|
   | 0.70 × VDD (as built) | 139 | 139 |
   | 0.75 | 157 | – |
   | 0.80 | 170 | 186 |
   | 0.83 | 188 | – |
   | 0.86 | 200 | 230 |

   - **The counterfactual overestimated the gain by 10–15 %**: the regeneration loss grows with Vref.
   - **256 rows needs a guarded window of 1.25 ns even at 0.86 × VDD**, against 1.03 ns as built (+5 ticks). At 0.86 the high-side margin is only 7–11 mV above the guard: there is no allowance for Vref generation error.
   - **Verdict:** Vref repositioning gives +22 % (0.80) to +43 % (0.86) continuous rows at SS. It does **not** make 256-row I+ bitlines feasible within the as-built window.

### 0.3 Coupling (E1)

5. **Foundry layout: no new limit for either architecture** [M].
   - With the extracted foundry topology (supply-shielded Metal2), **both columns pass every aggressor scenario** at 16 and 128 rows, SS and FF. This includes the corrected regeneration-time aggressor.
   - Aggressors change w_min by 0 ps for both.
6. **Minimum-pitch unshielded layout: both fail** [M].
   - I+ fails 7 / 8 scenarios at SS and 4 / 4 at FF.
   - **B2 fails 6 / 8 at SS 128 rows and 3 / 4 at SS 16 rows.** Earlier this was assumed safe for B2 and had not been measured.
   - New B2 failure mode: the held line is pulled down to ≈ 0.80 V, the SA's input common mode collapses, and resolution slows from 214 ps to ≥ 0.5 ns (§5).
   - **The shielded Metal2 topology is required for any cell, not only for the split-WL cell.**

### 0.4 Energy

7. **Measured standby leaves the I+ energy advantage in place** (§7) [A from M].

   | Configuration | Energy at d = 1 | Break-even duty cycle |
   |---|---|---|
   | Matched 16 × 64 | 0.83× | none: I+ lower at every duty cycle at TT and FF |
   | 1 × 256 | 0.92× | none |
   | 2 × 128 | 0.75× | none at FF; 0.001 % at TT |
   | 4 × 64 | 0.68× | **1.9 % at FF**; 0.03 % at TT |

   - Matched 16 × 64: the ratio falls further, to **0.67× at FF** as d → 0, because the I+ 16-row bank leaks less: 42.7 vs 49.8 µW.
   - Equal capacity is 16 kb per 64 lanes.

---

## 1. Methodology

### 1.1 Fixture (`scripts/v22/col22.py`, unchanged from e17dd6e)

**Columns under test:** one **real** column unit, I+ `col_i21fb` or B2 `col_conv21`, copied verbatim from `spice/v21/column_v21.spice`.

**Cells and lines:**
- N explicit cells: `sram6t_split` for I+, `sram6t` for B2; PD 0.30 / PU 0.15 / AX 0.15 µm.
- Distributed bitlines carrying the extracted per-row capacitance and coupling (§1.2), with aggressor lines on both sides.
- `wldrv2` driving a 64-column distributed wordline; the victim column is at the far end.
- Worst-case background data.

**I+ reference:**
- The as-built Vref chain: 200 Ω pin and 64 taps.
- The 63 other columns' SA pairs are lumped into 8 scaled groups that fire with the same SAE.

**Offset:** a series source at each SA input injects an adverse input-referred offset (`vos`).

**Windows:** measured from WL-driver **output** 50 % to SAE 50 %, calibrated against the stored 16 × 64 arrays.

| As-built window | SS | TT | FF |
|---|---|---|---|
| I+ | 1.03 ns | 1.14 ns | 1.19 ns |
| B2 | 0.45 ns | 0.55 ns | 0.515 ns |

### 1.2 E1 coupling extraction (complete at e17dd6e, unchanged)

**Geometry:** IHP bitcell GDS, column pitch 2.81 µm, row pitch 1.07 µm. Metal2 runs VSS / BL / VDD / BLB / VSS, so every bitline has a supply line 0.30 µm away on each side.

**Tools:** FasterCap (reference) with Galerkin and 2.5D cross-checks; all 12 runs converged [M-PEX].

| Per row (fF) | BL↔BLB | BL↔neighbour | ground / shields / WL | total wire | coupling share |
|---|---|---|---|---|---|
| Schematic model (`none`) | 0 | 0 | 0.180 | 0.180 | 0 % |
| **Foundry (FasterCap)** | 0.0037 | 0.0012 | 0.213 | **0.218** | **2.3 %** |
| Unshielded (supplies removed) | 0.034 | 0.015 | 0.079 | 0.128 | 38 % |
| Min pitch (bound) | 0.118 | 0.118 | 0.041 | 0.276 | 85 % |

### 1.3 Criteria (identical for both columns)

| Quantity | Definition |
|---|---|
| **Correctness** | Every SA decision complementary and correct at SAE + 0.9 ns, for every data pattern (I+ 4 patterns, B2 2) |
| **Guarded correctness** | Correct with an **adverse 149 mV offset** injected at every SA input |
| **w_min** | Smallest window on the 50 ps grid that is guarded-correct for every pattern. Every reported value is bracketed by a measured failure 50 ps below |
| **N_max** | Rows at which w_min(N) reaches the window; piecewise-linear in N between measured rows. [X] when beyond the deepest simulated N |
| **Pre-sense margin** | Worst signed SA input at SAE (vos = 0) |
| **Dynamic margin** | Worst signed SA input between SAE and resolution |
| **V_crit** | Largest adverse offset still decided correctly at the as-built window (10 mV grid) |
| **Timing slack** | As-built window − w_min |
| **Development time (w149)** | First window at which every SA input reaches 149 mV, from the trajectory (§1.4) |
| **Read disturb** | Worst excursion of the accessed cells' storage nodes during the wordline pulse |
| **Restore energy** | Precharge-rail energy to restore the bitlines, measured in a restore phase 0.6 ns after SAE |

### 1.4 Continuation method (`scripts/v22/run22.py`, analysis `scripts/v22/ana22c.py`)

1. **Content-keyed result cache** (`results/v2.2/cache22*.jsonl`).
   - The key is every case field that changes the circuit or the check, plus the run mode.
   - **Seeding:** the cache was first seeded from every preserved result that used the current fixture: 329 unique results from `partial_e3w`, `partial_e2w`, `e1_coupling`, `aborted_run2` and `aborted_run3`.
   - **Excluded:** `aborted_run1` (explicit 126-SA Vref chain and 5 ps step, a different fixture).
   - **Consistency check:** the 31 results present in two earlier runs agree, so the positional resume of the stopped runs did not mix results.
   - Each concurrent process wrote its own shard.
2. **Development trajectories** (mode `traj`, 52 runs).
   - Settings: vos = 0, SAs not fired, wordline held to the longest window of interest.
   - **Why one run suffices:** before SAE the circuit is identical to a guarded run's, so one run gives the pre-sense signal of every window, the development time, the swing, the disturbance and the cumulative WL / Vref energy.
   - **Waveform handling:** each waveform is reduced in the worker to a 10 ps window grid, and only the needed vectors are saved (`save_only`).
   - **Pattern symmetry** was verified: pattern 11 at 256 rows gives the same w149 as 00 to 0.1 ps (SS and FF).
3. **Guarded confirmation** (mode `std`, the exp22 criterion).
   - The first probe is placed at the trajectory prediction. It includes the measured regeneration loss of the discharging side, and the high side keeps the plain 149 mV guard.
   - The search then steps to the neighbour that closes the bracket.
   - **The trajectory only decides where to probe. Every reported w_min is a guarded measurement.**
   - Prediction error: 1 grid step for B2 and shallow I+; up to 3 steps for deep I+ (kickback, §2.3).
4. **Signal runs** (mode `sig`, 51 runs): at the as-built window, vos = 0, followed by a restore phase so that the restore energy is measured.
5. **Simulation volume:** 1,051 new simulations (≈ 50 CPU-h including a 48 min system suspend, §1.6) plus 329 reused results.
   - Largest process: 270 MB (B2, 512 rows).
   - Every run was under a systemd memory cap.

### 1.5 Known fixture limitations (carried over)

- **Lumped Vref dummies:** against the explicit 126-SA chain, the lumped model is **+18 mV optimistic on the I+ dynamic margin** and −19 mV pessimistic on the Vref kick.
- **I+ high-side kick at 16 rows:** −96 mV in the fixture against −141 mV in the full array. This is why the regeneration-margin ratio at 16 rows is lower here than in the full array (§3).
- **Check time:** the original E1 cases were checked at SAE + 1.2 ns, the continuation at SAE + 0.9 ns, and the signal runs at SAE + 0.55 ns (before the restore). This matters only for the slow-resolving minimum-pitch cases.

### 1.6 Run record (continuation)

| Time | Event | Consequence |
|---|---|---|
| 17:19 | Cache seeded; trajectories launched (12 workers, 6 GB cap) | – |
| 17:27–18:15 | **System suspend** (logind) during the trajectory run | No data lost; wall-clock times of in-flight runs include the suspend; a `systemd-inhibit` idle lock held thereafter |
| 18:37 | First guarded probes at 256 rows failed with pre-sense 165–179 mV: the regeneration loss had been omitted from the probe placement | Search restarted with the measured loss in the predictor; finished probes kept (cache) |
| 18:50 | E1 audit: aggressor timing error found (§1.7, A4) | 72 corrected cases added (`run22.py e1c`); original cases kept and relabelled |
| 20:39 | Last w_min search finished (84 / 84); V_crit checks after | – |

### 1.7 Fixture fairness audit

| # | Item | Finding | Effect on the comparison |
|---|---|---|---|
| A1 | SA, precharge, cell sizing, background data, check time, wire model | Identical `sense_amp`, `precharge` and cell device sizes; same worst-case background rule; same coupling set per row | Fair |
| A2 | **Guard** | 149 mV = 102 mV (3σ SA offset, V1 MC, 100 samples, `results/sense_amp.json`) **+ a Vref-error allowance that exists only in I+**. Applying 149 mV to B2 is pessimistic for B2 | Quantified: with the matched 102 mV guard, B2 w_min falls by 0.05–0.30 ns (§2.1). **B2 rows at its own SS window: 256 instead of 171.** Main tables keep 149 mV for both (conservative against B2) |
| A3 | Window origin | Both windows start at the WL-driver output. The driver delay differs: I+ 216 / 141 / 110 ps, B2 236 / 155 / 120 ps (SS / TT / FF), because B2 loads 2 access gates per column on one WL and I+ 1 per WL | Fair as a sensing comparison. The command time includes the delay; I+ pays two drivers per row instead (area, standby: §6) |
| A4 | **E1 aggressor timing (error, corrected)** | exp22 timed `fall@` / `rise@` from the WL-driver **input**. So `fall_regen_left` started 196 ps (I+) / 216 ps (B2) **before** SAE, not during regeneration, and the `*_late_*` aggressors ≈ 370 ps before SAE instead of 150 ps | B2 slightly disadvantaged (larger driver delay). Re-run with times referenced to the true SAE (`*_c` scenarios, §5). Foundry: no change for either. Min pitch: both fail either way |
| A5 | Vref dummies lumped | +18 mV optimistic for I+ (dynamic) | Favours I+ |
| A6 | Wordlines | I+: two WLs with two drivers, 1 gate per column each. B2: one WL, 2 gates. Physical, as built | Fair |
| A7 | Energy | The precharge rail during development carries only leakage. The restore energy is now measured explicitly (signal runs) | Previously missing, now measured |
| A8 | Single-pattern trajectories | I+ patterns 00 / 11 symmetric to < 1 mV in every probe and to 0.1 ps in w149 at 256 rows; B2 patterns symmetric | Valid; final w_min always uses all patterns |
| A9 | Post-SAE development | The wordline turns off ≈ 0.2 ns after SAE, so lines keep developing during slow SS regeneration. Hence w_min < w149 at small N (I+ 16 rows: 0.20 vs 0.26 ns) | Same mechanism in both |
| A10 | Positional resume of the stopped runs | 31 duplicate results agree; labels match their cases | No contamination |

---

## 2. E3: real B2 column against real I+ column

### 2.1 Guarded w_min, development time, slack, margins, disturb [M]

**Columns:**
- **w_min:** guarded, bracketed (fail at −50 ps).
- **w149:** trajectory, at vos = 0.
- **Slack:** as-built window − w_min.
- **Pre-sense / dynamic:** worst SA input at the as-built window, vos = 0.
- **t_res:** SA resolution time (worst of both SAs for I+).
- **w_min (102 mV):** the B2 fair-guard variant (A2).

**SS 1.08 V, −40 °C:**

| Column | N | w_min (ns) | w149 (ns) | Slack (ns) | Pre-sense / dynamic (mV) | t_res (ps) | Disturb (V) | Correct at vos = 0 | w_min, 102 mV guard |
|---|---|---|---|---|---|---|---|---|---|
| I+ (window 1.03) | 16 | 0.20 | 0.258 | +0.83 | 387 / 297 | 413 | 0.109 | ✓ | – |
| | 32 | 0.30 | 0.355 | +0.73 | – | – | 0.112 | – | – |
| | 64 | 0.50 | 0.548 | +0.53 | 336 / 334 | 413 | 0.115 | ✓ | – |
| | 128 | 0.95 | 0.935 | **+0.08** | 206 / 182 | 413 | 0.117 | ✓ | – |
| | 192 | 1.40 | 1.321 | −0.37 | – | – | 0.118 | – | – |
| | 256 | 1.80 | 1.708 | **−0.77** | **−34 / −67** | 313 | 0.118 | **✗** | – |
| B2 (window 0.45) | 16 | 0.15 | 0.127 | +0.30 | 938 / 904 | 214 | 0.106 | ✓ | ≤ 0.10 |
| | 32 | 0.15 | 0.161 | +0.30 | – | – | 0.110 | – | 0.15 |
| | 64 | 0.25 | 0.223 | +0.20 | 379 / 381 | 204 | 0.114 | ✓ | 0.20 |
| | 128 | 0.35 | 0.343 | **+0.10** | 210 / 212 | 214 | 0.116 | ✓ | 0.25 |
| | 192 | 0.50 | 0.461 | −0.05 | – | – | 0.117 | – | 0.35 |
| | 256 | 0.60 | 0.580 | −0.15 | 110 / 111 | 253 | 0.118 | ✓ (below guard) | 0.45 |
| | 384 | 0.85 | 0.819 | −0.40 | – | – | 0.118 | – | 0.60 |
| | 512 | 1.10 | 1.059 | −0.65 | 56 / 56 | 343 | 0.118 | ✓ (below guard) | 0.80 |

**TT 1.2 V, 27 °C:**

| Column | N | w_min (ns) | w149 (ns) | Slack (ns) | Pre-sense / dynamic (mV) | t_res (ps) | Disturb (V) | Correct at vos = 0 | w_min, 102 mV guard |
|---|---|---|---|---|---|---|---|---|---|
| I+ (window 1.14) | 16 | 0.15 | 0.151 | +0.99 | 436 / 326 | 168 | 0.145 | ✓ | – |
| | 64 | 0.35 | 0.322 | +0.79 | 376 / 376 | 168 | 0.155 | ✓ | – |
| | 128 | 0.60 | 0.550 | +0.54 | 361 / 361 | 168 | 0.158 | ✓ | – |
| | 192 | 0.85 | 0.777 | +0.29 | – | – | 0.160 | – | – |
| | 256 | 1.10 | 1.005 | +0.04 | 223 / 171 | 168 | 0.160 | ✓ | – |
| B2 (window 0.55) | 16 | ≤ 0.10 | 0.065 | ≥ +0.45 | 1260 / 1115 | 121 | 0.141 | ✓ | ≤ 0.10 |
| | 64 | 0.15 | 0.122 | +0.40 | 882 / 874 | 121 | 0.153 | ✓ | ≤ 0.10 |
| | 128 | 0.20 | 0.189 | +0.35 | 510 / 510 | 120 | 0.157 | ✓ | 0.15 |
| | 256 | 0.35 | 0.319 | +0.20 | 273 / 274 | 120 | 0.160 | ✓ | 0.25 |
| | 512 | 0.60 | 0.584 | −0.05 | 140 / 140 | 140 | 0.161 | ✓ | 0.45 |

**FF 1.32 V, 125 °C:**

| Column | N | w_min (ns) | w149 (ns) | Slack (ns) | Pre-sense / dynamic (mV) | t_res (ps) | Disturb (V) | Correct at vos = 0 | w_min, 102 mV guard |
|---|---|---|---|---|---|---|---|---|---|
| I+ (window 1.19) | 16 | ≤ 0.10 | 0.112 | ≥ +1.09 | 465 / 336 | 107 | 0.200 | ✓ | – |
| | 64 | 0.25 | 0.247 | +0.94 | 410 / 410 | 107 | 0.215 | ✓ | – |
| | 128 | 0.45 | 0.425 | +0.74 | 392 / 392 | 107 | 0.220 | ✓ | – |
| | 192 | 0.65 | 0.604 | +0.54 | – | – | 0.222 | – | – |
| | 256 | 0.85 | 0.783 | +0.34 | 384 / 345 | 107 | 0.223 | ✓ | – |
| B2 (window 0.515) | 16 | ≤ 0.10 | 0.050 | ≥ +0.42 | 1381 / 1218 | 89 | 0.193 | ✓ | ≤ 0.10 |
| | 64 | ≤ 0.10 | 0.082 | ≥ +0.42 | 1072 / 1050 | 89 | 0.212 | ✓ | ≤ 0.10 |
| | 128 | 0.15 | 0.132 | +0.37 | 658 / 655 | 89 | 0.218 | ✓ | ≤ 0.10 |
| | 256 | 0.25 | 0.231 | +0.27 | 355 / 355 | 98 | 0.222 | ✓ | 0.20 |
| | 512 | 0.45 | 0.434 | +0.07 | 179 / 180 | 108 | 0.224 | ✓ | 0.35 |

![w_min vs rows](fig/v22e_wmin_vs_rows.svg)

*Figure 1.* Measured guarded w_min (markers) and trajectory w149 (lines) against rows, with the as-built windows (dashed) [M].

![Margin vs rows](fig/v22e_margin_vs_rows.svg)

*Figure 2.* Worst SA input at the as-built window: pre-sense (solid) and during regeneration (dashed) [M].

### 2.2 Row capacity [M; X where marked]

| N_max (rows) | SS | TT | FF |
|---|---|---|---|
| I+ at its window, 0 / 100 ps slack | **139 / 125** | 266 [X] / 241 | 365 [X] / 333 [X] |
| B2 at its window, 0 / 100 ps slack | **171 / 128** | 461 / 358 | 595 [X] / 467 |
| B2 at the I+ window, 0 / 100 ps slack | **476 / 425** | 1065 [X] / 963 [X] | 1459 [X] / 1331 [X] |
| B2 at its window, 102 mV guard (A2) | 256 / 192 | > 512 | > 512 |
| **B2 / I+ at equal (I+) window** | **3.42** (trajectory fit 3.45) | 4.0 [X] (3.58) | 4.0 [X] (3.66) |
| **B2 / I+ at as-built windows** | **1.22** (1.02 with 100 ps) | 1.73 | 1.63 |

**Powers of two at SS:**

| Window | I+ | B2 |
|---|---|---|
| Own as-built window | 128 (slack 80 ps) | 128 (slack 100 ps) |
| I+ window (1.03 ns) | 128 | 384 (512 needs 1.10 ns) |

### 2.3 Failure mechanisms [M]

| Mechanism | I+ | B2 |
|---|---|---|
| **Development time** (expected-low / differential signal short of the guard) | **The limiting mechanism at every corner** for N ≥ 128 (SS), ≥ 256 (TT / FF) | **The limiting mechanism** at every corner |
| **Regeneration loss** (kickback onto the SA input) | Low side −25 mV (128), −32 mV (256) at SS: guarded w_min exceeds w149 by up to 90 ps (SS 256) and 95 ps (TT 256). High side at 16 rows: −96 / −124 / −146 mV (SS / TT / FF) | ≈ 0 at N ≥ 64 (common-mode); −34 to −173 mV at 16 rows, where the signal is ≥ 938 mV |
| **High-side margin** (held line against Vref) | Is the weaker side at small N (16–64 rows at SS, up to 192 rows at TT and 256 at FF; pre-sense 336–465 mV, not failing). Fails only with Vref > ≈ 0.87 × VDD (§4) | – |
| Read disturb | ≤ 0.118 (SS), 0.161 (TT), 0.223 (FF) V, flat in N; limit 0.30 V | Identical to within 6 mV |
| Leakage droop of the held line | Not limiting (FF 256 rows: high-side pre-sense 384 mV) | Not limiting |
| SA resolution time | 413 / 168 / 107 ps (SS / TT / FF), N-independent; slower than B2 because of the low-impedance Vref input | 204–343 ps (SS), rising at depth because the differential input is small |
| **Functional failure without offset** | **I+ 256 rows SS at its as-built window: wrong at vos = 0** (−34 mV) | B2 512 rows SS: correct at vos = 0 (56 mV), fails the guard |

### 2.4 Dynamic margin V_crit at the as-built window [M]

Largest adverse offset still decided correctly, 10 mV grid, pattern 00.

| | I+ SS | B2 SS | I+ FF | B2 FF |
|---|---|---|---|---|
| 16 rows | 0.36 V | 0.94 V (2.6×) | 0.44 V | 1.36 V (3.1×) |
| 128 rows | 0.20 V | 0.21 V (1.05×) | 0.44 V | 0.66 V (1.5×) |

At 128 rows SS, each at its own window, the two columns have the same decision margin. B2's 2.3× shorter window absorbs its swing advantage.

### 2.5 Read energy per access [M]

SS, as-built window, fixture, 64-column wordline, one column unit.

| | I+ | B2 |
|---|---|---|
| Wordline(s), per access (64 columns) | 118.9 fJ (two WLs) | 74.2 fJ |
| SAs, per column | 18.5 fJ (two SAs) | 11.6 fJ |
| Vref source, per access (bank) | 58.6 fJ | – |
| Bitline restore per column, 16 rows (one / two discharging lines) | 18.7 / 30.6 fJ | 18.3 fJ |
| Bitline restore per column, 128 rows | 39.4 / 71.4 fJ | 22.7 fJ |
| Bitline restore per column, 256 rows | 36.4 / 65.1 fJ (fails) | 21.1 fJ |
| Effective C_BL from restore energy (16 / 128 / 256 rows) | 14.5 / 57.2 / 95.5 fF | 14.5 / 62.5 / 108.4 fF |

**Accounting per two-operand operation:**
- **I+:** one access.
- **B2:** two accesses (LOADA + OPB), i.e. 2 × (74.2 + 64 × 11.6) fJ of WL and SA energy against I+ 118.9 + 64 × 18.5 + 58.6 fJ.

**Swing cross-check:** the trajectory's swing at (window + WL-driver delay) agrees with the measured restore swing to 1–9 % at 128–512 rows (`kbl22.json`). The development-to-restore energy chain is therefore consistent.

**The effective per-row capacitance is 0.30 (I+) to 0.36 (B2) fF / row** [M]. This is 1.2–1.4× the 0.255 fF model (0.218 extracted wire + 0.037 device).
- The energy model of the root-cause report therefore under-counts bitline energy per row.
- It does so for both columns alike, so ratios are unaffected.
- The cost model (§7) now uses these measured energies.

---

## 3. Validation of the analytical predictions

| # | Prediction (`v22_sensing_density_root_cause.md`) | Measured (real columns, foundry coupling) | Verdict |
|---|---|---|---|
| P1 | Slope ratio of t149 vs N = required-swing ratio: 3.33 / 3.52 (SS / TT) vs 3.22 / 3.47 | Slopes I+ 6.04 / 3.56 / 2.80, B2 1.87 / 1.03 / 0.79 ps per row (SS / TT / FF; deep rows). **Ratio 3.24 / 3.46 / 3.55**; swing ratio from the measured precharge level 3.23 / 3.37 / 3.47 | **Validated** (≤ 3 %). Row capacity is set by the required swing |
| P2 | Rows at the I+ window (SS): 139 vs 500 (3.6×) | **139 vs 476 (3.42×)** guarded; 144 vs 497 (3.45×) from the trajectories | **Ratio validated** (−5 %). The absolute agreement (139 = 139) is partly coincidental: the prediction used a 1.10 ns window from the WL-driver **input** and the 0.18 fF/row schematic C; this measurement uses 1.03 ns from the driver **output** (≈ 1.25 ns from the input) and the extracted C. The two differences offset each other |
| P3 | "4×" only with ≥ 100 ps slack; 128 vs 256 at powers of two | 125 vs 425 (3.4×) with 100 ps; powers of two 128 vs 384 | **Partly validated.** "4×" is not reached at SS; continuous ratio 3.4× |
| P4 | Margin ratio 2.55× (SS) / 3.05× (TT) at 16 rows | **2.42× / 2.89×** (pre-sense, fixture); FF 2.97× | **Validated** (−5 %) |
| P5 | Effective ratio during regeneration 4.1× (SS) | **3.04×** (dynamic); V_crit ratio **2.6×** | **Partly validated.** The fixture's I+ high-side kick is −96 mV against −141 mV in the array (lumped Vref, §1.5); with the array kick the ratio would be 3.7× [A] |
| P6 | Vref 0.80 → ≈ 186 rows (1.34×), 0.86 → 230 (1.65×) at SS | **170 (1.22×), 200 (1.43×)** | **Rejected in magnitude** (−9 % / −13 %). Cause: the guarded w_min exceeds the 149 mV crossing by 90 ps at 0.70 and 155 ps at 0.86 (SS, 256 rows); the regeneration loss grows with Vref, i.e. with the SA input common mode [M; mechanism inferred] |
| P7 | High-side ceiling 0.865 (512 rows) – 0.92 × VDD (16 rows) | 0.866 (256) – 0.917 (16) × VDD at SS; 0.88–0.94 at TT / FF | **Validated** |
| P8 | Remaining gap at the best Vref ≈ 2.2× | B2 476 / I+ 200 = **2.4×** | **Validated** (approximately) |
| P9 | First failing mechanism: development time; disturb flat; leakage not limiting | As predicted; plus the regeneration loss as a second-order I+ term | **Validated** |
| P10 | Extracted wire C lowers the depth of both columns by the same factor | w_min `none` → `foundry`: I+ 0.85 → 0.95 (128), 1.65 → 1.80 (256); B2 0.35 → 0.35 (128), 0.55 → 0.60 (256) | **Validated** (≈ 10 %; equal within the grid) |
| P11 | B2 at its own 0.50 ns window: 134 rows | 171 at its as-built 0.45 ns window from the driver output (≈ 0.69 ns from the input) | **Not comparable:** the window definitions differ (input vs output origin) and the stored "B2" was the split-cell emulation. The measured value replaces the prediction |

**Conclusion of the validation:**
- The analytical decomposition (required swing → slope → rows) is confirmed **quantitatively** on the real columns.
- The quantitative miss is the Vref gain, by 10–15 %. The measured values replace the prediction.
- The B2 depth at its own window was predicted under a different window definition; the measured value replaces it.

---

## 4. E2: reference voltage [M]

**Guarded w_min (ns)** at each Vref, all patterns, bracketed:

| Corner, N | 0.70 | 0.75 | 0.80 | 0.83 | 0.86 |
|---|---|---|---|---|---|
| SS 128 | 0.95 | 0.85 | 0.80 | 0.75 | 0.70 |
| SS 192 | 1.40 | 1.25 | 1.15 | 1.05 | 1.00 |
| SS 256 | 1.80 | 1.65 | 1.50 | 1.35 | **1.25** |
| FF 128 | 0.45 | 0.40 | 0.35 | 0.35 | 0.30 |
| FF 256 | 0.85 | 0.75 | 0.70 | 0.65 | 0.55 |

**Row capacity and high-side margin:**

| Quantity | 0.70 | 0.75 | 0.80 | 0.83 | 0.86 |
|---|---|---|---|---|---|
| **N_max at SS (1.03 ns)** | **139** | **157** | **170** | **188** | **200** |
| Trajectory projection at SS (149 mV crossing) | 144 | 165 | 193 | 214 | 239 |
| N_max at FF (1.19 ns) [X] | 365 | 417 | 435 | 486 | 584 |
| High-side pre-sense at SS, 256 rows, as-built window (projected) | 329 mV | 274 | 220 | 188 | **156** |

![Vref vs rows](fig/v22e_vref_rows.svg)

*Figure 3.* I+ rows inside the as-built window against Vref: measured (guarded), trajectory projection, and the root-cause prediction [M / CF].

**Findings:**
1. **Gain:** 1.13× / 1.22× / 1.35× / 1.43× in rows at SS for 0.75 / 0.80 / 0.83 / 0.86, continuously.
2. **No power-of-two step:** 256 rows is not supported at any Vref ≤ 0.86 within the 1.03 ns window. It needs 1.25 ns at 0.86, i.e. +5 ticks.
3. **0.86 leaves no Vref-error allowance.** The high side clears the 149 mV guard by 7 mV at 256 rows (SS). The guarded runs pass on the high side, but any generation error, IR drop or coupling on Vref beyond what the fixture contains would fail first there.
4. **Recommendation from evidence:**
   - Repositioning Vref is a modest gain (+20–35 % rows at 0.80–0.83, with 50–100 mV high-side allowance left).
   - It does not change the architecture comparison: B2 at equal window keeps **2.5–2.8×** the rows at 0.80–0.83.
   - No new reference is adopted here (no architecture change at this stage).

---

## 5. E1: coupling and sensing robustness [M]

**Notation:**
- Cells give the worst dynamic SA input (mV, vos = 0, over all patterns).
- ✓ / ✗ = guarded correctness with the 149 mV offset.
- "!" = wrong even at vos = 0.
- `*_c` = aggressor re-timed to the true SAE (audit A4). The uncorrected rows are kept as measured, with their actual timing in brackets.

### 5.1 128 rows, SS

| Scenario | I+ foundry | I+ unshielded | I+ min pitch | B2 foundry | B2 unshielded | B2 min pitch |
|---|---|---|---|---|---|---|
| no coupling (`none`), quiet | 234 ✓ | | | 236 ✓ | | |
| quiet | 182 ✓ | 262 ✓ | 149 ✓ | 212 ✓ | 248 ✓ | 173 ✓ |
| cell_both | 184 ✓ | 202 ✓ | −163 ✗! | 211 ✓ | 246 ✓ | 165 ✗ |
| cell_left | 182 ✓ | 206 ✓ | −125 ✗! | 210 ✓ | 213 ✓ | 55 ✗ |
| fall_late_both (≈ 370 ps before SAE) | 185 ✓ | 201 ✓ | −164 ✗! | 212 ✓ | 244 ✓ | 138 ✗! |
| fall_late_left (≈ 370 ps before SAE) | 182 ✓ | 206 ✓ | −124 ✗! | 208 ✓ | 198 ✓ | −37 ✗! |
| fall_regen_left (actually 196 / 216 ps before SAE) | 182 ✓ | 206 ✓ | −125 ✗! | 208 ✓ | 198 ✓ | −35 ✗ |
| rise_early_both | 179 ✓ | 284 ✓ | −156 ✗! | 212 ✓ | 250 ✓ | 158 ✓ |
| rise_late_left (≈ 370 ps before SAE) | 179 ✓ | 267 ✓ | −107 ✗! | 209 ✓ | 208 ✓ | −34 ✗! |
| **fall_late_left_c** (150 ps before SAE) | 182 ✓ | | −124 ✗! | 209 ✓ | | −33 ✗ |
| **fall_regen_left_c** (20 ps after SAE) | 182 ✓ | | −109 ✗ | 212 ✓ | | 44 ✗ |
| **rise_late_left_c** (150 ps before SAE) | 180 ✓ | | −107 ✗! | 209 ✓ | | −29 ✗! |

### 5.2 128 rows, FF, and 16 rows, SS

| Case | I+ foundry | I+ unshielded | I+ min pitch | B2 foundry | B2 unshielded | B2 min pitch |
|---|---|---|---|---|---|---|
| FF quiet / cell_both / cell_left / rise_late_left | 392 / 388 / 388 / 392 ✓ | 262 / 193 / 193 / 265 ✓ | 14 ✗ / −186 ✗! / −195 ✗! / 112 ✗ | 655 / 654 / 652 / 652 ✓ | 744 / 723 / 682 / 703 ✓ | 530 / 422 / 288 / 251 ✓ |
| SS 16 rows quiet / cell_both / cell_left / fall_regen_left | 297 / 295 / 296 / 296 ✓ | – | 138 ✓ / −57 ✗! / −56 ✗! / −49 ✗! | 904 / 901 / 901 / 902 ✓ | – | 798 ✓ / 673 ✗ / 634 ✗ / 637 ✗ |

### 5.3 w_min under coupling, 128 rows, SS (guarded, bracketed)

| | I+ quiet | I+ cell_left | B2 quiet | B2 cell_left |
|---|---|---|---|---|
| Foundry | 0.95 | 0.95 | 0.35 | 0.35 |
| Min pitch | 0.80 | **fails at every probed window ≤ 1.00 ns** | 0.40 | **fails at every probed window ≤ 0.90 ns** |

![Coupling](fig/v22e_coupling.svg)

### 5.4 Findings

1. **Foundry topology: no aggressor scenario changes w_min, and none changes the margin by more than 4 mV, for either column.** This holds at 16 / 128 rows, SS / FF, including a true regeneration-time aggressor. Coupling creates **no new depth limit** with the foundry Metal2 shields.
2. **Unshielded but realistic pitch:** both columns pass every scenario. The 38 % coupling costs up to 70 mV (I+, FF) and 60 mV (B2, FF).
3. **Minimum pitch, unshielded:** **both fail.**
   - **I+:** a neighbour discharging pulls the held line through the reference comparison; it fails at vos = 0.
   - **B2:** the differential pair rejects symmetric aggressors (`cell_both`, `rise_early_both` keep 158–165 mV) but not one-sided ones (−37 to 55 mV).
   - **B2 also has a second mechanism:** when both lines are pulled down, the SA input common mode collapses (held line 0.80 V, low line 0.12 V at 16 rows). The StrongARM at SS −40 °C then needs 0.48–0.51 ns to resolve even with a 680 mV input, and **does not resolve within 0.9 ns** with the 149 mV offset. This is a resolution-time failure, not a signal shortfall.
   - The earlier statement that differential sensing tolerates these aggressors better is **confirmed only for symmetric aggressors**.
4. **Disturbance** is unchanged by coupling: ≤ 0.13 V at SS and ≤ 0.224 V at FF for both columns.
5. **Energy:** coupling changes the read energy by < 1 % in the foundry topology.

---

## 6. E4: standby power [M] (complete at e17dd6e; unchanged)

**Setup:** idle bank (no clocks, wordlines off, SAs in reset, registers holding). One column plus N cells and row drivers is simulated and scaled to a 64-column bank. **Not modelled:** decoders, control trees, the Vref generator, IO.

| Bank, FF 1.32 V 125 °C, precharge on (µW) | 64 rows | 128 rows | 256 rows |
|---|---|---|---|
| I+ | 77.2 | 123.1 | 215.0 |
| B2 | 81.6 | 123.9 | 208.7 |

**Linearity:** every component is constant or exactly proportional to N (fit residual < 2 nW).

| Linear model P(N) = P_fix + N p_row | P_fix | p_row | P(16) |
|---|---|---|---|
| I+ FF | 31.2 µW | 0.718 µW / row | **42.7 µW** |
| B2 FF | 39.2 µW | 0.662 µW / row | **49.8 µW** |
| I+ TT | 0.195 µW | 0.0023 µW / row | 0.231 µW |
| B2 TT | 0.180 µW | 0.0021 µW / row | 0.213 µW |

- I+ has the lower fixed part: no OPA register, a smaller logic block.
- I+ has the larger per-row part: two wordline drivers per row.

![Standby](fig/v22e_standby.svg)

---

## 7. Energy per operation including standby, and break-even (`results/v2.2/ana22.json`) [A from M]

### 7.1 Matched 16 × 64 (one bank each, 64 lanes)

**Model:**
- Active energy: the measured per-command costs at SS (`characterization/v21_primitive_costs_ss64.csv`), 42 workloads.
- Standby: P(16) from §6 during idle time: E = E_active + P · t · (1 − d) / d.
- At d = 1 the bank's own leakage during a command is inside the measured command energy.

**Energy per workload execution, all 64 lanes (pJ):**

| Workload | Duty cycle | TT standby: I+ / B2 | FF standby: I+ / B2 |
|---|---|---|---|
| 8-bit add | 1 | 140.8 / 161.6 | 140.8 / 161.6 |
| | 0.1 | 140.9 / 161.7 | 160.0 / 191.3 |
| | 0.01 | 142.0 / 163.0 | 352.1 / 488.4 |
| 8 × 8 multiply | 1 | 1091 / 1283 | 1091 / 1283 |
| | 0.01 | 1103 / 1296 | 3160 / 4310 |
| long feedback chain | 1 | 85.4 / 98.8 | 85.4 / 98.8 |
| | 0.01 | 86.5 / 99.7 | 280.6 / 299.3 |

**Geomean energy ratio I+ / B2 (42 workloads):**

| Duty cycle | TT | FF |
|---|---|---|
| 1 | 0.830 | 0.830 |
| 0.1 | 0.830 | 0.805 |
| 0.01 | 0.831 | 0.722 |
| → 0 | 0.844 | 0.668 |

**Break-even: none.** I+ has lower energy at every duty cycle at TT and FF, because it has both the lower latency and, at FF, the lower 16-row bank standby.

### 7.2 Equal capacity (16 kb per 64 lanes)

**What is now measured:**
- **Development extension:** from the **measured guarded w_min** with a 100 ps timing guard, replacing the stored-row-study fallback of e17dd6e. I+ 1 × 256 needs **+18 ticks** (w_min 1.80 ns); I+ 2 × 128 +1; I+ 4 × 64 0; B2 1 × 256 +5 (w_min 0.60 ns).
- **Bitline energy scale:** from the **measured restore energies** (§2.5) × the trajectory swing at the extended window (`kbl22.json`).

| I+ / B2 1 × 256 | Energy, d = 1 | Latency | EDP | Feedback chains (latency) | Energy, FF, d = 1 % | Energy, FF, d = 0.1 % | Break-even duty (FF / TT) |
|---|---|---|---|---|---|---|---|
| I+ 1 × 256 | 0.92 | 0.85 | 0.78 | 1.07–1.31 (B2 faster on all four) | 0.88 | 0.88 | none / none |
| I+ 2 × 128 | 0.75 | 0.74 | 0.55 | 1.03–1.09 (chain_short 0.91) | 0.86 | 0.87 | none / 0.001 % |
| I+ 4 × 64 | 0.68 | 0.73 | 0.49 | 1.02–1.08 (chain_short 0.90) | 1.03 | 1.07 | **1.9 % / 0.03 %** |

![Duty cycle](fig/v22e_duty.svg)

**Changes from e17dd6e:**
- I+ 1 × 256 is slightly worse (energy 0.90 → 0.92, latency 0.82 → 0.85): the measured extension (+18 ticks) is longer than the stored-row estimate (+15).
- The 4 × 64 break-even moves from 1.6 % to 1.9 % duty at FF.
- The conclusions are unchanged.

**Shared compute periphery and dual-mode sensing:** the analytical results of e17dd6e are unchanged; see `ana22.json`.

| | Result |
|---|---|
| Area, shared periphery | 2 × 128: 1.18–1.20× B2; 4 × 64: 1.34–1.41× B2 |
| Dual-mode sensing (DM-B) | +6 T per column; the feedback-chain disadvantage is recovered (chain_long 1.13 → 0.95) |

Neither is simulated (§11).

---

## 8. Matched 64-column I+ vs B2 cost table

Existing validated results are used wherever possible.

| Quantity (64 columns) | I+ | B2 | I+ / B2 | Basis |
|---|---|---|---|---|
| Column-unit transistors | 219 | 224 | 0.98 | [code] |
| Cell area | 3.0 µm² × 1.1 (second WL track) | 3.0 µm² | 1.10 | [E] (no split-WL layout) |
| Wordline drivers per row | 2 | 1 | 2 | [code] |
| Sense window as built, SS / TT / FF | 1.03 / 1.14 / 1.19 ns | 0.45 / 0.55 / 0.515 ns | 2.3 / 2.1 / 2.3 | [M-arr] |
| Rows inside the as-built window, SS (0 / 100 ps slack) | 139 / 125 | 171 / 128 | 0.81 / 0.98 | [M] |
| Rows inside the as-built window, TT | 266 [X] | 461 | 0.58 | [M] |
| Rows at equal (I+) window, SS | 139 | 476 | 0.29 | [M] |
| Timing slack at 16 rows, SS / TT / FF | +0.83 / +0.99 / ≥ +1.09 ns | +0.30 / ≥ +0.45 / ≥ +0.42 ns | – | [M] |
| Timing slack at 128 rows, SS | +0.08 ns | +0.10 ns | – | [M] |
| Sense margin at 16 rows, SS (full array) | 370 mV | 944 mV | 0.39 | [M-arr] |
| Sense margin at 16 rows, SS / TT / FF (fixture, pre-sense) | 387 / 436 / 465 mV | 938 / 1260 / 1381 mV | 0.41 / 0.35 / 0.34 | [M] |
| V_crit at 16 rows, SS / FF | 0.36 / 0.44 V | 0.94 / 1.36 V | 0.38 / 0.32 | [M] |
| V_crit at 128 rows, SS / FF | 0.20 / 0.44 V | 0.21 / 0.66 V | 0.95 / 0.67 | [M] |
| Read disturb, SS / TT / FF (16–256 rows) | ≤ 0.118 / 0.160 / 0.223 V | ≤ 0.118 / 0.161 / 0.224 V | 1.0 | [M] |
| SA resolution, SS / TT / FF | 413 / 168 / 107 ps | 214 / 121 / 89 ps | 1.9 / 1.4 / 1.2 | [M] |
| WL energy per access, SS | 118.9 fJ | 74.2 fJ | 1.6 (B2 needs 2 accesses per two-operand op) | [M] |
| SA energy per column per access, SS | 18.5 fJ | 11.6 fJ | 1.6 (same) | [M] |
| Vref source energy per access, SS | 58.6 fJ | – | – | [M] |
| Bitline restore per column, 16 rows, SS | 18.7 fJ (one line) | 18.3 fJ | 1.0 | [M] |
| Effective C_BL at 16 rows | 14.5 fF | 14.5 fF | 1.0 | [M] |
| Energy per workload, 16 × 64, geomean, d = 1 | – | – | **0.83** | [M-arr per-command costs] |
| Latency, geomean (strategy B / C) | – | – | **0.76 / 0.78** | [M-arr] |
| EDP, geomean | – | – | **0.63–0.65** | [M-arr] |
| Feedback chains (latency) | – | – | 0.92–0.99 EDP; B2 9–13 % faster | [M-arr] |
| 8-bit add, per lane, SS | 2201 fJ, 53.9 ns | 2525 fJ, 73.5 ns | 0.87 / 0.73 | [M-arr] |
| Bank standby, 16 rows, TT / FF | 0.231 / 42.7 µW | 0.213 / 49.8 µW | 1.09 / 0.86 | [A from M] |
| Bank standby, 64 rows, TT / FF | 0.341 / 77.2 µW | 0.312 / 81.6 µW | 1.09 / 0.95 | [M] |
| Energy ratio with standby, d → 0, TT / FF | – | – | 0.84 / 0.67 | [A from M] |
| Break-even duty cycle (16 × 64) | – | – | none | [A from M] |
| Worst RES setup slack, SS | 128 ps | 218 ps | – | [M-arr] |
| Worst hold slack, FF (reduced) | 98 ps | not measured | – | [M-red] |
| Control-distribution share of command energy | 34 % | 32 % | – | [M-arr] |

**Missing measurements**, needed to close this table:

| # | Missing | Why it matters | Where |
|---|---|---|---|
| M1 | 64 × 64 **full-array** I+ and B2 runs (32 × 64 done, §13) | The 32 × 64 runs validate the fixture's signal model, but they show a row-dependent enable-path delay that the fixture does not model (§13.3) | After the V2.3 sensing selection |
| M2 | Split-WL **cell layout** | Cell area factor (×1.1 assumed); confirmation that the Metal2 shields can be kept (required, §5) | Layout |
| M3 | On-chip **Vref generator** (bias power, accuracy) and the **decoder / control** standby | Standby (§6) excludes them; the 0.86 × VDD option has no allowance for generator error | Circuit design + E4 extension |
| M4 | **SA offset statistics** at the slow corner (Monte Carlo) | The 149 / 102 mV guards are deterministic stand-ins; row capacity depends on them directly (§2.2, A2) | Deferred by instruction |
| M5 | B2 reduced-circuit setup / hold slack | I+ has a 77 ps CAR setup slack; B2 not observed | Reduced contract run |
| M6 | Dual-mode sensing and shared periphery at transistor level | Both analytical | Circuit change (not at this stage) |
| M7 | Explicit 126-SA Vref chain at depth | The lumped model is +18 mV optimistic for I+ | Reduced run (≈ 4× slower) |

---

## 9. Hypotheses: confirmed, rejected, open

| # | Hypothesis | Verdict | Evidence |
|---|---|---|---|
| H1 | Bitline coupling creates a depth limit | **Rejected for the foundry topology** (both columns); **confirmed for unshielded minimum pitch, for both columns** (B2 now measured) | §5 [M-PEX, M] |
| H2 | Extracted wire C > model | **Confirmed:** 0.218 fF wire; effective per-row C from restore energy 0.30–0.36 fF | §1.2, §2.5 |
| H3 | Kickback asymmetry costs I+ margin; B2 rejects it | **Confirmed:** I+ guarded w_min exceeds w149 by up to 90 ps (SS 256) and 155 ps at Vref 0.86; B2 ≤ 40 ps | §2.3, §4 |
| H4 | I+ 256 rows not supported at the as-built window | **Confirmed:** needs 1.80 ns (SS); wrong even at vos = 0 | §2.1 |
| H5 | B2 supports ≈ 3.6–4× the rows of I+ | **Confirmed at equal window (3.42× SS)**. **Rejected at as-built windows: 1.22× (SS), 1.6–1.7× (TT / FF)** | §2.2 |
| H6 | Vref 0.80–0.86 gives 186–230 I+ rows | **Rejected in magnitude:** 170–200 rows; 256 rows needs 1.25–1.50 ns | §4 |
| H7 | The energy advantage survives equal capacity | **Confirmed** for 1 × 256 and 2 × 128 at all duty cycles (FF); 4 × 64 only above 1.9 % duty at FF | §7 |
| H8 | Idle-bank standby below ≈ 450 µW | **Confirmed:** 77–215 µW per bank at FF | §6 |
| H9 | Dual-mode sensing recovers feedback-chain latency | **Analytical**, not simulated | §7 |
| H10 | Shared periphery reduces banking area | **Analytical** (1.18–1.41×), global wiring not included | §7 |
| H11 (new) | Differential sensing is immune to one-sided coupling | **Rejected for minimum pitch:** B2 fails one-sided aggressors and suffers common-mode collapse | §5 |
| H12 (new) | B2's matched-guard (102 mV) advantage | **Quantified:** B2 256 rows at its own SS window (vs 171 with 149 mV) | §2.2 |

---

## 10. Classification of the conclusions

| Class | Conclusions |
|---|---|
| **Measured** [M], real columns | <ul><li>Guarded w_min, development time, slack, margins, V_crit, resolution time, disturb and read energies against rows at SS / TT / FF (§2)</li><li>Row capacity at SS inside both as-built windows and at equal window</li><li>Vref sweep at SS / FF (§4)</li><li>Coupling × aggressor matrix for both columns, including corrected timing (§5)</li><li>Standby (§6)</li></ul> |
| **Analytical from measured** [A] | <ul><li>Energy per operation with standby, break-even duty cycles, equal-capacity cost model (§7)</li><li>16-row standby (linear fit, exact to 2 nW)</li><li>Dual-mode sensing, shared periphery</li></ul> |
| **Extrapolated** [X] | Row capacity beyond 256 (I+) and 512 (B2) rows at TT / FF |
| **Estimates** [E] | Split-WL cell area factor ×1.1 |
| **Unresolved** | See §11 |

---

## 11. Remaining limitations and unresolved questions

1. **Full arrays at depth (M1).** The 32 × 64 runs (§13) confirm the fixture's signal model to within 2–8 mV. However, the fixed command schedule loses development time to a row-select enable path whose delay grows with N, and the fixture does not model it (§13.3). Every row capacity in §2.2 assumes the as-built window measured from the WL-driver output. That holds only if the enable path is sized with N. 64 × 64 is not run.
2. **Statistics (M4).** The guards are deterministic. The row capacity at SS changes by 1.5× between the 149 mV and the 102 mV B2 guard (§2.2), so an offset Monte Carlo would materially change absolute depths. The relative I+ / B2 conclusion survives: it is conservative against B2.
3. **Vref generation (M3).** The 0.86 × VDD result assumes an ideal source at the pin. Real generator error, distribution IR drop beyond the modelled chain, and noise are not included. They eat the 7 mV high-side allowance first.
4. **Lumped Vref dummies (M7).** +18 mV optimistic on the I+ dynamic margin; likely part of the 3.0× vs 4.1× regeneration-ratio difference (§3, P5).
5. **Minimum-pitch w_min.** I+ and B2 with `cell_left` fail at every probed window (to 1.00 / 0.90 ns). Whether they pass at any window was not resolved within the 6-probe budget per search. It is not needed for the conclusion: minimum-pitch unshielded layouts are excluded.
6. **Grid floor.** B2 at TT / FF ≤ 64 rows and I+ FF 16 rows pass at the smallest grid window (0.10 ns); their w_min is reported as ≤ 0.10 ns.
7. **Kickback growth with Vref.** The increase of the regeneration loss with Vref (P6) is measured. The attribution to the SA input common mode is inferred, not isolated.
8. **Analytical items.** Dual-mode sensing (TG switching), shared periphery (global data lines) and the split-WL layout are not simulated.

---


## 12. Reproduction

```bash
# environment: ngspice-47 + PSP103 OSDI, IHP-Open-PDK e73adb4 (see checkpoint_v21.md); 14 GB machine
cd cim-v0-archi
python3 scripts/v22/run22.py status            # what is cached (results/v2.2/cache22*.jsonl)
# every command below only simulates cases missing from the cache (a full rerun from an empty cache: ~50 CPU-h)
systemd-run --user --unit=v22c-traj -p MemoryMax=6G -p MemorySwapMax=0 -E CIM_WORKERS=12 \
    --working-directory=$PWD python3 scripts/v22/run22.py traj      # 52 trajectories
CIM_WORKERS=6  CIM_CACHE_TAG=sig     python3 scripts/v22/run22.py sig      # 51 signal / restore-energy runs
CIM_WORKERS=12 CIM_CACHE_TAG=confirm python3 scripts/v22/run22.py confirm  # 84 guarded w_min searches -> wmin22.json
CIM_WORKERS=6  CIM_CACHE_TAG=e1      python3 scripts/v22/run22.py e1       # E1 matrix (564)
CIM_WORKERS=3  CIM_CACHE_TAG=e1c     python3 scripts/v22/run22.py e1c      # corrected aggressor timing (72)
CIM_WORKERS=8  CIM_CACHE_TAG=vcrit   python3 scripts/v22/run22.py vcrit    # V_crit spot checks
python3 scripts/v22/ana22c.py    # -> e3_rows.json, e2_vref.json, e1_summary.json, e1_coupling.json, kbl22.json
python3 scripts/v22/ana22.py     # -> ana22.json (cost model, standby, matched 64-column energy)
python3 scripts/v22/fig22.py     # -> docs/research/fig/v22e_*.svg
```

The checkpoint, with result hashes and continuation commands, is in `docs/research/checkpoint_v22.md`.

---

## 13. 32 × 64 full arrays (added 2026-12-03) [M-arr]

### 13.1 Runs

**Script:** `scripts/v21/scale21.py` (V2.1 Phase-13 program, every cell instantiated, all group clocks saved). It ran on this PC by user decision, in one `systemd-run` unit (MemoryMax 9 G, no swap, idle inhibitor) with a memory watchdog (`results/v2.2/fullarray_memwatch.log`).

**Analysis:** `scripts/v22/full22.py`, which writes `results/v2.2/fullarray_32x64.json`.

| | I+ 16 × 64 | I+ 32 × 64 | B2 16 × 64 | B2 32 × 64 |
|---|---|---|---|---|
| Command | `scale21.py i21fb R 64 ss 1.08 -40 28 26 10 1` | (same) | `scale21.py conv21 R 64 ss 1.08 -40 25 14 10 0 16` | (same) |
| Wall time / peak RSS | 2 h 03 / 5.55 GB | **5 h 03 / 7.10 GB** | 1 h 53 / 5.83 GB | **4 h 14 / 7.29 GB** |
| Mismatches | 1: `LOCAL RES ← CAR` (known completion defect, fixed by contract k 16 / 8) | **1, same** | 1, same | **1, same** |
| Minimum sense margin (no offset) | 370 mV | **351 mV** | 944 mV | **371 mV** |
| Fixture prediction at the same instant | 387 mV | 359 mV | 938 mV | 634 mV at 0.45 ns; **369 mV at the real 0.29 ns** |
| RES setup slack, minimum | 128 ps | 119 ps | 218 ps | 218 ps |
| Storage disturbance, reported / corrected (§13.4) | 0.107 / 0.106 V | 0.756 / **0.110 V** | 0.105 / 0.100 V | 0.109 / **0.106 V** |
| Program energy | 132.4 pJ | 143.6 pJ (+8.5 %) | 148.3 pJ | 157.8 pJ (+6.4 %) |
| Sense command energy, mean (OP2 or OPB / READ) | 9.32 / 6.46 pJ | 10.12 / 7.33 pJ | 8.07 / 6.62 pJ | 8.53 / 7.13 pJ |

### 13.2 Margins against the fixture

- **I+:** the full array is 8 mV below the fixture at 32 rows (17 mV at 16 rows).
  - The I+ margin is set by the held line against Vref (sa2). That is insensitive to the development time, because the falling side is already saturated.
- **B2:** at 16 rows the full array equals the fixture (944 against 938 mV).
  - At 32 rows it reaches only 371 mV, against the fixture's 634 mV at the as-built window.
  - The fixture trajectory read at the full array's **real** window (0.29 ns, §13.3) gives 369 mV: **agreement to 2 mV**.

**The fixture's bitline physics is confirmed at 32 rows. Its timing reference is not.**

### 13.3 New finding: the enable path delay grows with the row count

The command schedule fixes SAE relative to the precharge release, and the WL arrives later in deeper arrays. Measured from precharge release to WL-driver output 50 % (`scripts/v23/timing23.py`, `results/v2.3/timing_breakdown.json`):

| | 16 rows | 32 rows | Effective development window (WL 50 % → SAE 50 %) |
|---|---|---|---|
| I+ OP2 / READ | 305–313 ps | **465–518 ps** | 1.03 → **0.82–0.87 ns** |
| B2 OPB / LOADA | 290 ps | **448–455 ps** | 0.45 → **0.29 ns** (−36 %) |

**Cause** (identified in the netlist; the split between the two parts was not measured):
- one fixed `aen` buffer (`cbuf` wn 1.2 / wp 2.4 µm) drives the row-select gate of **every** row, so its fan-out doubles from 16 to 32 rows;
- the row-select gate changes from the 3-input `rowsp2` (two predecode groups) to the 4-input `rowsp3` (three groups).

**Consequences:**
1. **B2 is window-starved first.**
   - Its as-built window is short (0.45 ns), so losing 160 ps costs 36 % of it.
   - At 64 rows the guarded B2 read needs ≥ 0.23 ns (§2.1, SS, 149 mV).
   - With another fan-out doubling and the same schedule, the B2 window is projected at about 0.13 ns. [X] linear in fan-out; not measured.
   - **B2 64 × 64 SS with the as-built schedule is expected to fail**, unless `aen` is buffered per row group or B2's `t_dev` is lengthened.
2. **The row capacities in §2.2 are upper bounds.** They assume the window starts at the WL-driver output, i.e. an enable path sized with N.
   - The I+ / B2 comparison at equal window is unaffected.
   - The as-built comparison (1.22×) moves in I+'s favour if the enable path is not resized.
3. **The fix is a sizing / tree change, not a cell change:** a per-group `aen` buffer, the same as the per-group SAE tree. Its cost is not measured here.

### 13.4 Storage-disturbance metric artifact (I+ 32 × 64)

The reported 0.756 V is not a disturbance:
- `macro21` excludes written cells only inside the write command's own window.
- The write WL pulse outlasts the window by 0.55–0.60 ns at 16 rows and 0.82–0.99 ns at 32 rows.
- At 32 rows, the intended flip of the written cells lands on the window boundary (enable-path delay, §13.3), so its tail is counted in the next command.

Excluding also the previous command's written row, the disturbance is 0.110 V (I+) and 0.106 V (B2). Every flipped, probed cell holds |q − qb| = 1.075–1.078 V at far-end WL fall, so **every write is complete**.

### 13.5 64 × 64 on this PC [X]

The 16 → 32 growth was:

| | Peak memory | Wall time |
|---|---|---|
| I+ | +1.55 GB | ×2.5 |
| B2 | +1.46 GB | ×2.2 |

A linear projection to 64 rows gives **≈ 10–10.5 GB per run and 10–13 h**. Running it on this PC (15 GB total) would need:
- the unit cap raised to about 12 GB;
- nothing else running.

It is feasible but marginal. The MacBook remains preferable.

**Per the V2.3 brief, 64 × 64 is not run until the sensing architecture is selected.** §13.3 also shows that the as-built B2 schedule would have to be corrected first.
