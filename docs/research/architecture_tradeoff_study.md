# Architecture trade-off study: I+ versus B2, control alternatives, column simplification

## Labels

| Label | Meaning |
|---|---|
| [M-arr] | full array |
| [M-red] | reduced circuit |
| [M-char] | primitive characterization |
| [A] | analytical from measured parts |
| [E] | estimate |
| [H] | unverified hypothesis |
| [P] | literature, primary text |

**Status:** §3 is complete. §4 (the 64-column I+ versus B2 numbers) is filled from the measured 64-column cost tables when the B2 16 × 64 TT run has finished. Until then the 4-column table gives a **debug-only** comparison, marked as such.

## 1. Control alternatives G0–G7 (cause-ranked, cheapest first)

| Alternative | Addresses | Evidence | Benefit at 64 columns | Benefit at 256 columns | Cost | Decision |
|---|---|---|---|---|---|---|
| **G0-contract**: existing circuit, explicit completion contract | completion (cause 1) | [M-red] dependency test: no architectural failures; post-strobe sweep queued | removes the violation; latency cost depends on the contract model (§2) | same, until dependency slack < 0 (≈ 512 columns, SS) [A] | none in area | **adopt** |
| G1: LE-sized global driver (2 stages, local unchanged) | width-dependent fan-out (cause 4) | **[M-red]** `gle_g16`; model within +5 % | −5 ps | **−120 ps (569 → 449), pulse 426 → 493 ps** | +5 % energy, +12 µm gate width (final NMOS 6.4 µm) | **adopt for ≥ 128 columns** |
| G2: group size 8 / 32 | local fan-out | **[M-red]** | 8: +21 ps; 32: +27 ps | 8: **capture failure** (pulse collapse); 32: −38 ps but 333 ps local slew | – | keep G = 16 |
| G2+: extra hierarchy level | global fan-out | **[M-red]** | **+92 ps** | −1 ps | 1 buffer per 4 groups, +15 % energy | **reject** |
| G3: local pulse generation | pulse integrity, distribution of narrow pulses | **[M-red]**: pulse integrity is not limiting (520 → 511 ps at 64 columns) | **+123 ps** | +60 ps | ≈ 20 T per group, +16 % energy | **reject (measured)** |
| G4: replica-assisted timing | PVT tracking of completion | completion = buffers + flip-flop; a replica built from the same buffer and `dff` type tracks it by construction [A]; a replica bitline does not [Ab: Amrutur 1998 addresses sensing] | allows SS-tracked completion instead of worst-case fixed | same | 1 replica path per macro | defer (fixed contract sufficient) |
| G5: banked subarrays (e.g. 4 × 64 instead of 1 × 256) | width-dependent delay; wordline / bitline length | Wang et al. JSSC 2020: 4 arrays × 128 × 256 per bank, controller in the middle, logic shared between two arrays [P] | – | 64-column arrays keep the 64-column timing (297 ps) instead of 542 ps; controller broadcast adds one buffered stage | per-array decoders / drivers; peripherals unchanged per column | preferred over a monolithic 256-wide array if extracted wires are pessimistic (§4 of the scaling model) |
| G6: simplified column | area / energy | §3 | – | – | – | see §3 |
| G7: hybrid (G5 + G1 + contract) | all | – | – | – | – | **recommended scaling path** |

## 2. Execution contracts

Applied identically to I+ and B2. The local-transfer path is device-identical in both: the same `rsel21`, `dff`, `carry_latch21`, `wpath21`, `amux21` and control tree [code].

| Model | Definition | Throughput impact | Hardware |
|---|---|---|---|
| M1: existing | nominal windows; results complete up to 0.66 ns after the window [M-red] | – | – |
| M2: fixed completion-in-window | each command extended until its result is valid inside its window: local + k_l ticks, sense + k_s, writeback + k_w (SS, 64 columns: k_l ≈ 13, k_s ≈ 6 [M-red]) | local transfers 0.75 → ≈ 1.4 ns; sense commands +0.3 ns | none |
| M3: dependency-aware issue | next command issues at the M1 rate; a consumer waits only if its producer is not valid at the consumer's use time. Measured dependency slack ≥ 0.7 ns at SS / 64 columns, so **no stalls occur in any tested sequence** | = M1 | a per-command completion table in the controller (static, per PVT class) |

**Measured / derived throughput cost** (42 workloads, command counts from the functional model; latency against M1):

| Contract | I+ (geomean / worst) | B2 (geomean / worst) |
|---|---|---|
| +4 ticks per local transfer: meets the present completion criterion at SS / 64 columns [M-red] | +0.8 % / +4.5 % | +0.5 % / +2.4 % |
| Strict in-window completion: +13 local, +6 sense | +8.3 % / +21 % | +7.9 % / +15 % |
| M3 (dependency-aware) | 0 % | 0 % |

The I+ / B2 ratios are unchanged under every contract (both pay identically).

**Recommendation [A]: M3**, formally specified as per-command "valid-by" times (a static table), with the worst-case column and a guard band. It keeps M1 throughput and gives the architecture a defined completion contract.
- M2 is the fallback if the controller cannot track dependencies. Its cost is up to +13 ticks per local transfer.
- The queued `t_lpost` sweeps verify that extra post-strobe ticks change only completion, not correctness. That is the property M2 relies on.

### 2.1 Contract specification: I+ and B2, 64 columns, measured on the reduced circuit (SS / TT) [M-red]

Ticks of 50 ps from command start. "Valid-by" = latest receiver-valid (10 / 90 %) time of the result over all 64 columns, plus a guard of 2 ticks (100 ps; interim, pending Monte Carlo: `next_experiment_plan.md` §1).

| Command class | Issue length now | Minimum safe launch | Valid-by, SS (measured + guard) | Valid-by, TT | Earliest consumer of the result (SS) |
|---|---|---|---|---|---|
| Local transfer (`RES / TAG / CAR ← CAR / 0 / 1`) | 15 | strobe ≥ tick 11 (t_lset ≥ 8): t_lset = 6 failed setup (−13 ps); t_lset 10 → 184 ps setup | 15 + 13.2 + 2 → **31** | 15 + 8 + 2 → 25 | next local transfer's capture (D pre-set by the K path for constant sources; sense CAR → local consumer: 187 ps setup) |
| Sense command (OP2 / OPR / READ, I+: 80; B2 OPB: 65) | 80 | unchanged (tuned) | 80 + 5.8 + 2 → **88** | 80 + 1 + 2 → 83 | next local transfer (setup ≥ 153 ps measured) / next sense (SA time) |
| Writeback / write | 43 | unchanged | cell written within WWL (array-verified at TT; not in the reduced circuit) | – | a later READ of that row (precharge + development: ≥ 0.8 ns) |
| Strobe pulse | 0.5 ns | ≥ 290 ps at the pin (SS); 200 ps failed by pulse width | – | – | – |

**Execution models (latency cost over 42 workloads, §2 table):**
- **M3 (recommended):** issue at the present lengths; the controller holds a consumer only if its producer's valid-by has not passed at the consumer's use point. With the measured slacks, **no stall occurs at 64 columns**.
- **M2-lite:** +4 ticks per local transfer (+0.8 %). This meets the harness criterion (valid ≤ window end + 10 ticks) at SS without dependency tracking.
- **M2-strict:** local transfers 31 ticks, sense 88 (+8.3 %). Every result is valid inside its own window.

## 3. Can the computational column be simplified?

I+ column = 219 T [M]: precharge 3, 2 × SA 30, `amux21` 22, `lut4` 32, `carry21` 22, `rsel21` 18, RES / TAG `dff` 18 + 18, CAR `carry_latch21` 24, `wpath21` 32.

| Idea | Benefit | Cost / risk | Evidence | Decision |
|---|---|---|---|---|
| Remove the RES feedback mux (`amux21`, −22 T, −10 %) | area −10 % | chained workloads double in commands: `chain_long` 12 → 22, parity16 16 → 30, energy ×2 [M, 4-column table] | measured | **keep** |
| Fuse compute + writeback into one command | fewer commands | the read discharges the bitlines, so the write still needs precharge: saves only decode / response ≈ 4 of 123 ticks (≈ 3 %) [A] | analytical | reject |
| Skip precharge before writes (WB, WRITE) | −12 ticks per write ≈ −0.6 ns | **I+: disturbance +89 / +131 / +141 mV at SS / TT / FF (0.337 V at FF)**: masked columns see an undriven, deeply discharged bitline with the wordline on [H]. **B2: disturbance unchanged, 0 mismatches at SS / TT / FF** | measured (16 × 4 screening, `scr_*_nopre`) [M] | **reject for I+; accept for B2.** Shifts the comparison toward B2: I+ / B2 latency 0.78 → 0.82, EDP 0.65 → 0.68 |
| Upsize the register output stage (`dff_q2`) | RES clk → valid −70 ps at SS (430 → 360) [M] | setup +10 ps, hold +19 ps, energy +1.5 fJ / capture, width +0.9 µm; clock-pin C unchanged (output stage only) | measured | see `register_architecture_study.md` |
| Share one column unit between 2 bitline pairs (column mux) | bits per area ≈ ×1.8 (periphery ≈ 90 % of area at 16 rows) [E] | half the parallel lanes per array; mux on BL / BLB (sensing margin) | estimate | candidate for the density-oriented variant (layout first) |
| More rows per column unit | bits per area (cells 10 % → 40 % of area at 128 rows) [E] | I+ single-ended: 128 rows marginal at SS [M, V2]; B2 differential: row study queued | partly measured | decisive for density; see §4 |
| Merge `rsel21` into an 8-entry LUT | −~8 T | more select lines (control loading) | [A] | reject (marginal) |
| CAR as a direct writeback source (store-carry fusion: one AOI input more in `wpath21`) | saves `LOCAL RES ← CAR` before storing a final carry (1 local transfer per add / multiply partial) | +2–4 T | [A] | small; candidate after the contract is fixed |

## 4. I+ versus B2 (quantitative, measured 64-column costs)

### Data
- Per-command costs from the two instantiated 16 × 64 TT arrays (`scale_i21fb_16x64_tt_1.2_27_rs`, `scale_conv21_16x64_tt_1.2_27`), both with 0 mismatches:
  - I+: setup 390 ps, margin 413 mV, disturbance 0.142 V;
  - B2: setup 390 ps, margin 1261 mV, disturbance 0.136 V.
- Table: `characterization/v21_primitive_costs_tt64.csv` (anal21). Benchmarks: `characterization/v21_benchmarks_tt64.csv` (bench21). Comparison: `results/v2.1/ctrl/tradeoff21_64_tt.json`.
- 42 workloads, **all functionally correct on both** (functional model). Each architecture at its own validated timing: I+ t_dev 26 / t_sa 28; B2 t_dev 14 / t_sa 25 (LOADA t_sa 16).
- **Gap:** `LOCAL_RES_0` was not in either 64-column program and is never estimated. It affects one workload (`xag_rand24`) equally for both.

### Per-command, 64 columns, TT [M-arr]

| Command | I+ energy / time | B2 energy / time |
|---|---|---|
| Two-memory-operand op (add) | 12.9 pJ / 4.00 ns | LOADA 7.1 pJ / 2.80 ns + OPB 10.5 pJ / 3.25 ns = 17.6 pJ / 6.05 ns |
| Feedback op (OPR, logic) | 9.3 pJ / 4.00 ns | 10.5 pJ / 3.25 ns |
| READ | 8.6 pJ / 4.00 ns | 8.8 pJ / 3.25 ns |
| WB | 9.6 pJ / 2.15 ns | 8.4 pJ / 2.15 ns |
| `RES ← CAR` | 6.9 pJ / 0.75 ns | 5.5 pJ / 0.75 ns |

### Workloads, I+ / B2 [M-arr costs × model command streams]

| Metric | Geomean | Min | Max |
|---|---|---|---|
| Energy per lane | **0.83** | 0.74 | 0.96 |
| Latency (M1) | **0.78** | 0.66 | **1.16** |
| EDP | **0.65** | 0.49 | 1.01 |
| Latency, M2-lite contract | 0.78 | – | – |

**Classes:**
- comparisons 0.66 / 0.49 (latency / EDP);
- add / sub / accumulate 0.75 / 0.65;
- multiply 0.77–0.93 / 0.64–0.89;
- masked add 0.76–0.89 / 0.61–0.77;
- **feedback chains favour B2 on latency**: `chain_long` 1.13, parity16 1.16, `bitmap_filter8` 1.09. B2's single-operand commands are shorter (3.25 vs 4.0 ns), while I+ still uses 13 % less energy on them.

**Examples (per lane, 64 lanes):**

| Workload | I+ | B2 |
|---|---|---|
| add8 | 2.8 pJ, 50 ns | 3.3 pJ, 66 ns |
| mul8 | 22.2 pJ, 489 ns | 26.3 pJ, 614 ns |
| acc88 | 22.6 pJ, 400 ns | 26.1 pJ, 531 ns |
| cmps8 | 1.8 pJ, 33 ns | 2.3 pJ, 49 ns |

**Compute throughput per area [E]** (16 rows, periphery 2.5–4 µm² per transistor): add8 33–22 against 25–16 lane-ops / ns / mm². At 16 rows the column units dominate both areas, which are nearly equal (219 vs 224 T).

**With B2 skipping write precharge** (accepted for B2 only): I+ / B2 latency geomean 0.82 (0.66–1.17), EDP 0.68 (0.49–1.02). Energy is kept unchanged (assumption: the precharge energy moves to the next read).

**Debug-to-measured change.** The 4-column debug table predicted latency 0.62. The measured 64-column costs give 0.78: B2's tuned 64-column commands are relatively cheaper. **Conclusions use the measured value.**

**Structural (not in the per-command costs):**
- Periphery is ≈ 90 % of the area at 16 rows for both architectures [E]. Density is decided by rows per column unit:
  - I+ single-ended sensing: 64 rows with margin, 128 marginal at SS [M, V2];
  - B2: differential, about 2× signal per row (row study queued) [H].
- **Measured (`rows21`):** differential sensing reaches the guard 2–2.5× faster, so B2 supports ≈ 256 rows per column unit at SS against 64 for I+ in the same 1.10 ns window.
- **Density estimate [E]** (periphery ≈ 220 T × 2.5–4 µm²; cells 2.9 µm², I+ split cell × 1.1):
  - B2 at 256 rows: ≈ 0.16–0.21 bit/µm²;
  - I+ at 64 rows: ≈ 0.06–0.09 bit/µm²;
  - **B2 ≈ 2.3–2.6× the storage density.**
- **I+ can recover density** at a latency cost: about 39 ticks of development for 256 rows (V2 audit) adds ≈ 0.64 ns per two-operand access (4.0 → ≈ 4.65 ns). B2 needs its own longer development at 256 rows too (0.70 ns to guard against its 0.70 ns window at 16 rows: ≈ +0–0.2 ns) [A].
- **Workload dependence [E]:** for compute-bound work (operands resident in few rows), I+ keeps its per-command advantage at equal area. For capacity-bound work (many operands per column), B2's density dominates.
