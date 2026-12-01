# V2.2 experimental validation of the sensing and memory-depth root causes (E1–E4 + analytical study)

**Starting point:** commit `6025fd8` and `v22_sensing_density_root_cause.md`. The V2.1 checkpoint, the PDK and the architecture netlists are unchanged.

> **Completion status: read this first.** The simulation campaign was **stopped by user request at 11:03 (2026-12-01)**, before completion. Everything simulated was saved and is reported here, including aborted runs, negative results and fixture problems (§1.5).

| Item | Status | What is valid |
|---|---|---|
| E1 coupling extraction | **complete** | 12 FasterCap / 2.5D runs, all converged |
| E1 sensing under coupling | **partial**: 231 of 564 cases | I+ at 128 rows: complete at SS (all 4 coupling sets × 8 scenarios × 4 data × 2 offsets), partial at FF. **No B2 coupling cases ran** |
| E3 real B2 column | **partial**: first search probe only (54 runs) | one pass / fail point per (architecture, corner, N); gives **bounds** on the required window, not converged row capacities |
| E2 reference voltage | **partial**: first probe (18 runs) | bounds at 0.80 × VDD only; 0.83 / 0.86 not reached |
| E4 standby power | **complete** | 24 runs: TT and FF 125 °C, I+ and B2, 64 / 128 / 256 rows, precharge on and off |
| Dual-mode sensing, shared periphery, cost model | **complete** (analytical) | uses E4 measured. Row timing falls back to the stored row study because E3 is incomplete |

**Labels:**

| Label | Meaning |
|---|---|
| [M] | measured in this campaign's simulations |
| [M-PEX] | field-solver extraction |
| [A] | analytical from measured data |
| [E] | estimate |
| [B] | bound from an incomplete search: one probe, pass or fail |

---

## 0. Answer: can the disadvantages be substantially reduced while keeping the existing bitcell?

**Partly yes for latency and area. Not yet demonstrated for memory depth.**

1. **Feedback-chain latency: yes (analytical, high confidence).**
   - The split-WL cell already supports a same-row differential read.
   - Sensing single-operand commands differentially, with B2's window, turns B2's 9–16 % lead on feedback chains into a **4–7 % I+ lead**.
   - Cost: **+6 transistors per column (+2.7 %)** if SA1's reference input is switched to BLB, or +21 transistors (+9.6 %) for a third SA [A].
2. **Banking area: substantially yes (analytical).** If shallow banks share the column compute logic (one active bank), equal-capacity area falls:
   - 4 × 64: from 2.3–2.6× B2 to **1.34–1.41×**;
   - 2 × 128: from 1.5–1.6× to **1.18–1.20×** [A].
3. **Coupling: not a new limit for the existing cell's layout** [M-PEX + M].
   - The IHP foundry bitcell shields every bitline with VDD and VSS Metal2 lines, so bitline-to-bitline coupling is **2.3 %** of the line's wire capacitance.
   - With that coupling, I+ at 128 rows (SS) decides every aggressor scenario correctly with a 149 mV adverse offset. Aggressors change the margin by **≤ 4 mV**.
   - **But** a split-WL cell layout that lost the shields and put bitlines at minimum pitch **fails** in 7 of 8 aggressor scenarios (SA input −107 to −164 mV).
   - **The shielded Metal2 topology must be kept in any split-WL cell layout.**
4. **Memory depth via a higher reference: not demonstrated** [B].
   - At 0.80 × VDD, 256 rows still fails at SS even with a 1.2 ns window, which is longer than the 1.03 ns as built.
   - The predicted 186–230 rows could be neither confirmed nor refuted: the 128 / 192-row searches did not converge before the stop.
   - **Do not adopt a new reference on present evidence.**
5. **Standby / energy at equal capacity: the I+ energy advantage survives at TT for any realistic duty cycle.** The exception is 4 × 64 below about 0.03 % duty.
   - At FF 125 °C, 4 × 64 loses its advantage below **≈ 1.6 % duty cycle**.
   - 1 × 256 and 2 × 128 keep it at every duty cycle [A from M].

---

## 1. Methodology

### 1.1 Test fixture (`scripts/v22/col22.py`)

**Scope:** one **real** column unit on an N-row bitline pair, with explicit cells. Nothing in the architecture is modified.

**The columns under test:**
- **I+:** `col_i21fb` with `sram6t_split` cells.
- **B2:** `col_conv21` with `sram6t` cells.
- Both are copied verbatim from `spice/v21/column_v21.spice` at run time. The only fixture addition is a series voltage source at each SA input, which injects an input-referred offset (`vos`, 0 = original circuit).
- Cell sizes are unchanged: PD 0.30 / PU 0.15 / AX 0.15 µm.

**Bitlines:**
- Distributed, 0.53 Ω per row.
- Per-row ground capacitance plus BL↔BLB and BL↔neighbour-line coupling capacitors, taken from the extraction (§1.2).
- Aggressor lines LA / RA have the same per-row capacitance and their own precharge.

**Aggressor modes:**

| Mode | Behaviour |
|---|---|
| quiet | precharged, no discharge |
| cell | discharged by a cell-equivalent stack on the victim's wordline (a neighbouring column reading a 0 at the same time) |
| fall@t | discharged by a 1 µm NMOS (write-driver strength) from time t |
| rise@t | line held at 0 V, pulled up by a 2 µm PMOS from time t |

**Scenarios:**

| Scenario | Aggressor activity |
|---|---|
| quiet | both quiet |
| cell_both / cell_left | cell mode, both sides / left only |
| fall_late_both / fall_late_left | fall 150 ps before SAE |
| fall_regen_left | fall 20 ps after SAE, during regeneration |
| rise_early_both | rise at 0.10 ns |
| rise_late_left | rise 150 ps before SAE |

**Wordlines:**
- `wldrv2` (the V2.1 default, 3.0 / 1.5 µm) driving a 64-column distributed wordline; the victim column is at the far end.
- Gate load: 1 access gate per column per wordline (I+), 2 (B2).

**Unselected cells:** worst-case background (they leak the expected-high line).

**Vref (I+):**
- 200 Ω pin, then 64 chained `vref_tap` (20 Ω + 2 × 2 µm NMOS decap), as built by `macro21`; the real column sits at the far tap.
- The other 63 columns' SA pairs are present as 8 lumped StrongARM pairs with 8× (7×) device widths. They fire with the same SAE, so the shared-node kickback of 128 SAs is included. Validation is in §1.5.

**Timing:**
- Window = wordline-driver **output** 50 % to SAE 50 %, the full-array definition, **calibrated against the stored 16 × 64 arrays**:

  | | SS | TT | FF |
  |---|---|---|---|
  | I+ | 1.03 ns | 1.14 ns | 1.19 ns |
  | B2 | 0.45 ns | 0.55 ns | 0.515 ns |

- The wordline turns off at SAE.
- Calibration check at 16 rows, SS: the fixture B2 gives a 984 mV pre-sense signal and a 0.171 V low line, against 944–964 mV and 0.18–0.20 V in the full array. I+ gives 403 mV against 370–403 mV.

**Correctness and margins:**
- **Correctness:** both SA outputs complementary and correct at the check time (SAE + 0.9 ns for E2 / E3; SAE + 1.2 ns for E1, which started before the tail was shortened).
- **Guarded correctness:** correct with an **adverse 149 mV offset** injected at every SA input. The guard is thereby made dynamic: kickback, coupling and regeneration act on the offset-shifted input.
- **Pre-sense margin:** signed SA input at SAE.
- **Dynamic decision margin:** minimum signed SA input between SAE and SA resolution.

### 1.2 E1 coupling extraction (`scripts/v22/pex/blstruct22.py`, `run_bl.sh`, `blcap22.py`)

**Geometry read from the IHP bitcell GDS** (`RM_IHPSG13_1P_BITKIT_CELL` in `RM_IHPSG13_1P_256x32_c2_bm_bist.gds`):
- column pitch **2.81 µm**;
- row pitch **1.07 µm**;
- Metal2 lines 0.20 µm wide at **VSS −1.0 / BL −0.5 / VDD 0 / BLB +0.5 / VSS +1.0 µm** from the column centre, so every bitline has a supply line at 0.30 µm on each side;
- a Metal3 wordline strap per row.

**Structures:** three columns, 16 and 32 rows long; per-row values = (C₃₂ − C₁₆) / 16.
- **BLF:** the foundry topology.
- **BLU:** the same with the supply lines removed (the bound if a split-WL layout lost the shields).
- **minpitch:** the earlier dense structure (minimum width and space neighbours), as a pessimistic bound.

**Tools:** KPEX 0.11.1 with FasterCap 6.4.0 (reference; collocation) and Galerkin and 2.5D cross-checks. **All 12 runs converged.**

| Per row (fF) | BL↔BLB | BL↔neighbour column | to ground / shields / WL | total wire | coupling share |
|---|---|---|---|---|---|
| Schematic model (`none`) | 0 | 0 | 0.180 | 0.180 | 0 % |
| **Foundry (FasterCap)** | 0.0037 | 0.0012 | 0.213 | **0.218** | **2.3 %** |
| Foundry (Galerkin / 2.5D) | 0.0044 / 0 | 0 / 0 | 0.226 / 0.246 | 0.230 / 0.246 | ≤ 2 % |
| Unshielded (supplies removed) | 0.034 | 0.015 | 0.079 | 0.128 | 38 % |
| Min pitch (earlier S3, bound) | 0.118 | 0.118 | 0.041 | 0.276 | 85 % |

**What this means:**
- **The previous report's coupling risk (rank 5) is resolved for the foundry topology.** The 84–85 % coupling share came from a generic minimum-pitch structure; the real cell puts supply shields between the bitlines.
- The real wire capacitance is **0.218 fF per row, 21 % above the 0.18 fF model** [M-PEX]. Junction capacitance is in the transistor models.

### 1.3 Experiment drivers

**E1–E3:** `scripts/v22/exp22.py`.
- Row capacity is obtained by searching the smallest 50 ps-grid window that satisfies guarded correctness for every data pattern.
- The search starts from the stored t149 estimate and steps outwards until bracketed, then bisects.
- Dynamic margin V_crit = the smallest adverse offset that causes a wrong decision.

**E4:** `scripts/v22/stby22.py`.

**Analytical part:** `scripts/v22/ana22.py`.

**Figures:** `scripts/v22/fig22.py`.

### 1.4 Reproduction

```bash
# extraction (user-space tools, see pex_toolchain.md)
source /home/harshan/eda/pex_env.sh
python scripts/v22/pex/blstruct22.py /home/harshan/eda/pexwork/v22/gds
bash scripts/v22/pex/run_bl.sh
python3 scripts/v22/pex/blcap22.py /home/harshan/eda/pexwork/v22   # -> results/v2.2/e1_blcap.json
# simulations (each under a 1 GB systemd cap)
systemd-run --user --unit=v22-e3 -p MemoryMax=1G -p MemorySwapMax=0 -p Nice=10 -E CIM_WORKERS=2 \
    --working-directory=$PWD python3 scripts/v22/exp22.py e3          # likewise e1, e2
CIM_WORKERS=2 python3 scripts/v22/stby22.py                          # E4
python3 scripts/v22/ana22.py && python3 scripts/v22/fig22.py
```

**Memory:** the largest case measured (I+, 512 rows) peaked at 440 MB per ngspice process; every experiment ran under a 1 GB cap.

### 1.5 Problems, aborted runs and fixture changes (kept as evidence)

| Time | Event | Consequence |
|---|---|---|
| 09:4x | First launch with 126 explicit dummy SAs on the Vref chain and a 5 ps step: 18.6 s per I+ case at 16 rows, ~1 sim/min at depth | **Aborted** (`results/v2.2/aborted_run1`) |
| 09:54 | Dummy SAs lumped into 8 scaled groups; 10 ps step. **Validation** (16 rows, SS, a = b = 1, against the explicit chain): SA-input kick −105 vs −121 mV; dynamic margin 300 vs 282 mV; Vref kick −68 vs −49 mV; 4× faster. The full-array scatter (kick −106 median / −141 worst) spans both | adopted; lumped model is +18 mV optimistic on the I+ dynamic margin and −19 mV pessimistic on the Vref kick |
| 10:05 | Still too slow; E2 / E3 restarted with a reduced matrix and estimate-started search (`aborted_run2`) | – |
| 10:15 | E1 crashed: rise-aggressor mode left a floating node (singular matrix) | fixed (1 GΩ DC path), resumed from saved cases |
| 10:20 | **E3 OOM-killed at its 1 GB cap** (3 parallel 512-row runs) | restarted with 2 workers |
| 10:42 | I+ 512-row runs measured at **> 15 min each**; dropped (the stored row study shows I+ cannot meet the guard at 512 rows within any as-built window); I+ beyond 256 rows extrapolated (`aborted_run3`) | – |
| 11:03 | **All runs stopped by user request** | partial results below |

---

## 2. E1: bitline coupling (I+, 128 rows; `results/v2.2/e1_coupling.json`)

**Worst values over the 4 data patterns** [M]. Dynamic = minimum SA input during regeneration. "Guarded OK" = correct with the 149 mV adverse offset.

| SS 1.08 V −40 °C | none | **foundry** | unshielded | minpitch |
|---|---|---|---|---|
| quiet | 233 mV ✓ | **182 mV ✓** | 262 mV ✓ | 149 mV ✓ (at the guard) |
| cell_both (neighbours read, same timing) | – | 184 ✓ | 201 ✓ | **−163 ✗** |
| cell_left (asymmetric) | – | 182 ✓ | 206 ✓ | −125 ✗ |
| fall_late_both (150 ps before SAE) | – | 185 ✓ | 201 ✓ | −164 ✗ |
| fall_late_left | – | 182 ✓ | 206 ✓ | −124 ✗ |
| fall_regen_left (during regeneration) | – | 182 ✓ | 206 ✓ | −125 ✗ |
| rise_early_both (opposite direction) | – | 179 ✓ | 284 ✓ | −157 ✗ |
| rise_late_left | – | 179 ✓ | 267 ✓ | −107 ✗ |

| FF 1.32 V 125 °C (partial) | none | foundry |
|---|---|---|
| quiet | 404 ✓ | 392 ✓ |
| cell_both / cell_left | – | 387 / 387 ✓ |

**Other quantities** (SS, foundry):

| Quantity | Value |
|---|---|
| Disturbance | 0.117 V (FF 0.220 V), unchanged by coupling |
| SA-input kickback | −25 mV |
| Vref kick | −68 mV (lumped chain) |
| Energy | no material change |

![Coupling](fig/v22e_coupling.svg)

**Findings:**
1. **Foundry topology:** no aggressor scenario changes the I+ margin by more than 4 mV. Coupling does **not** create a new depth limit.
2. **The margin difference between `none` and `foundry` (233 vs 182 mV at 128 rows) is not coupling.** The extracted wire capacitance is 21 % higher, so development is slower. This shortens the I+ depth limit by roughly that factor, and B2's equally.
3. **Unshielded** bitlines have *less* total capacitance (no shields), so the margin is higher. The 38 % coupling costs up to 60 mV in aggressor scenarios but stays above the guard at 128 rows.
4. **Minimum-pitch, unshielded** bitlines fail outright. A neighbour discharging pulls the held-high I+ line through Vref.
5. **B2 was not measured** (the run was stopped). The claim that differential sensing tolerates these aggressors better remains **unverified**. Symmetric aggressors are common-mode for B2, but `cell_left` / `fall_regen_left` / `rise_late_left` are not.

---

## 3. E3: real B2 column against I+ (`results/v2.2/partial_e3w.json`) [B]

Only the first probe of each search ran. Foundry coupling, 149 mV adverse offset, all data patterns.

| Architecture, corner | N | Probe window (ns) | Guarded result | Worst pre-sense / dynamic (mV) | Disturbance (V) |
|---|---|---|---|---|---|
| I+ SS (as built 1.03 ns) | 16 | 0.30 | pass | 256 / 259 | 0.109 |
| | 32 | 0.40 | pass | 226 / 228 | 0.112 |
| | 64 | 0.55 | pass | 156 / 147 | 0.115 |
| | 128 | 0.90 | fail | 138 / 115 | 0.117 |
| | 256 | **1.60** | **fail** | 128 / 95 | 0.118 |
| I+ TT (1.14) | 64 / 128 / 256 | 0.30 / 0.50 / 0.90 | fail / fail / fail | 114 / 108 / 103 (pre) | 0.155–0.160 |
| I+ FF (1.19) | 64 / 128 / 256 | 0.20 / 0.35 / 0.70 | fail ×3 | 38–97 (pre) | 0.215–0.223 |
| B2 SS (as built 0.45 ns) | 16 | 0.15 | pass | 204 / 213 | 0.108 |
| | 32 | 0.20 | pass | 214 / 221 | 0.116 |
| | 64 | 0.25 | pass | 176 / 180 | 0.121 |
| | **128** | **0.35** | **pass** | 153 / 155 | 0.124 |
| | 256 | 0.55 | fail | 140 / 141 | 0.125 |

**Bounds this gives:**

| | Required window | Rows supported at its as-built window (SS) | Rows supported at the I+ window (1.03 ns, SS) |
|---|---|---|---|
| I+ | w_min(64) ≤ 0.55; 0.90 < w_min(128); w_min(256) > 1.60 ns | ≥ 64; **256 not supported** | – |
| B2 | w_min(128) ≤ 0.35; w_min(256) > 0.55 ns | ≥ 128 (window 0.45 ns); 256 needs > 0.55 ns | not bounded by these probes |

**Consistency with the root-cause report:**
- The probes agree with the stored-study ranking.
- I+ at 256 rows fails even at **1.6 ns**, slower than the stored-model estimate (t149 ≈ 1.52 ns from the driver output) because of the 21 % higher extracted wire capacitance.
- B2 holds ≥ 128 rows inside its own 0.45 ns window, while I+ needs between 0.90 ns and ~1.0 ns for 128.
- **Whether the ratio is still 3.6× (rows at equal window) and 2.5× (margin) could not be converged.** The guarded probes show pre-sense signals of the same order (I+ 128–256 mV; B2 140–214 mV), because each was probed near its own threshold. They are not margin comparisons at equal conditions.

**Signal swing against usable and dynamic margin** [M, from the probes and E1]:
- In I+ the dynamic margin is 9–33 mV *below* the pre-sense signal at SS for 64–256 rows (+3 mV at 16 rows): kickback onto the bitline relative to Vref.
- In B2 it is equal or slightly *above*, because a common-mode kick is rejected.
- This confirms the kickback-asymmetry root cause on the real B2 column.

---

## 4. E2: reference voltage (`results/v2.2/partial_e2w.json`) [B]

| Vref | Corner | N | Probe window | Guarded | Pre / dynamic (mV) |
|---|---|---|---|---|---|
| 0.80 × VDD | SS | 128 | 0.65 | fail | 111 / 85 |
| | SS | 192 | 0.65 | fail | 14 / −22 |
| | SS | 256 | **1.20** | **fail** | 123 / 77 |
| | FF | 128 | 0.25 | fail | 49 / 16 |
| | FF | 192 | 0.25 | fail (2 patterns) | −46 / −95 |

**Status:**
- **256 rows at 0.80 × VDD fails at SS even with a window 170 ps longer than built.** That is consistent with the counterfactual (~186 rows at 0.80), but the projected 186–230 rows remain **unverified**.
- 0.83 / 0.86, the dynamic-margin sweep and the interaction with coupling were not reached.
- Per the instruction, **no new reference is recommended.**

---

## 5. E4: standby power (`results/v2.2/e4_standby.json`) [M]

**Setup:**
- Idle bank: no clocks, wordlines off, SAs in reset, registers holding, cells with random data.
- One column plus N cells and N row drivers (2 per row for I+) is simulated; the bank is 64 columns plus row drivers plus the Vref chain.
- **Not modelled:** row decoders, control buffers / trees, the Vref generator (external pin), IO.

| Bank, FF 1.32 V 125 °C, precharge on (µW) | Cells | Precharge (bitline leakage) | Row drivers | Registers | Logic / carry / SA / write | Vref pin | **Total** |
|---|---|---|---|---|---|---|---|
| I+ 64 rows | 26.9 | 12.7 | 7.1 | 9.0 | 21.3 | 0.18 | **77.2** |
| I+ 128 | 53.7 | 24.7 | 14.2 | 9.0 | 21.3 | 0.18 | **123.1** |
| I+ 256 | 107.5 | 48.7 | 28.3 | 9.0 | 21.3 | 0.18 | **215.0** |
| B2 64 | 26.9 | 12.7 | 3.5 | 10.4 | 28.0 | – | **81.6** |
| B2 256 | 107.5 | 48.7 | 14.2 | 10.4 | 28.0 | – | **208.7** |

TT 1.2 V 27 °C totals are 0.31–0.78 µW, 250–300× lower.

With precharge off (floating bitlines), the precharge term disappears (≈ 0.4 µW): FF totals 66 / 100 / 168 µW (I+) and 71 / 101 / 162 µW (B2).

**Equal capacity** (16 kb, 64 lanes, FF, precharge on) [M]:

| Organization | Standby | vs B2 |
|---|---|---|
| B2 1 × 256 | 209 µW | 1.00 |
| I+ 1 × 256 | 215 µW | 1.03 |
| I+ 2 × 128 | 246 µW | 1.18 |
| I+ 4 × 64 | 309 µW | 1.48 |

**Retained-register power** (RES / CAR / TAG, plus OPA for B2): 9.0 µW (I+) and 10.4 µW (B2) per bank at FF. **Reference-generation power:** the pin current is 0.18 µW. A real on-chip generator would add its bias current and is not modelled [E].

![Standby](fig/v22e_standby.svg)

**Findings:**
- Cells and bitline leakage dominate and are organization-independent.
- Banking adds replicated column units and, for I+, two wordline drivers per row.
- The previous report's open question ("is idle-bank leakage below ≈ 450 µW?") is answered: **77 µW per 64-row bank at FF 125 °C**.

---

## 6. Updated equal-capacity cost model (`results/v2.2/ana22.json`) [A from M]

**Inputs:**
- Active energy and latency: the 42 workloads re-priced from the measured per-command costs, with:
  - swing-aware bitline energy;
  - extra development ticks from the stored row study with a 100 ps guard, because E3 did not converge: B2 1 × 256 +6, I+ 1 × 256 +15, 2 × 128 +1, 4 × 64 0.
- Standby: E4 measured.
- Energy per workload at duty cycle d = active + (banks − 1) × P_bank × t_active + banks × P_bank × t_idle.

| I+ / B2 1 × 256 | Energy, d = 1 | Latency | EDP | Feedback chains (latency) | Energy, FF, d = 1 % | Energy, FF, d = 0.1 % | Break-even duty (FF / TT) |
|---|---|---|---|---|---|---|---|
| I+ 1 × 256 | 0.90 | 0.82 | 0.74 | 1.03–1.26 (B2 faster on all four) | 0.86 | 0.85 | none / none |
| I+ 2 × 128 | 0.74 | 0.73 | 0.54 | 1.01–1.08 (chain_short 0.90) | 0.85 | 0.86 | none / none |
| I+ 4 × 64 | 0.67 | 0.72 | 0.48 | 1.00–1.06 (chain_short 0.89) | 1.02 | 1.06 | **1.6 % / 0.027 %** |

![Duty cycle](fig/v22e_duty.svg)

**Shared compute periphery** [A]:
- Per bank: precharge, 2 SAs, select and write switches = 45 transistors.
- Shared per column: 186 transistors.

| Area vs B2 1 × 256 | Replicated column units | Shared compute periphery |
|---|---|---|
| I+ 2 × 128 | 1.48–1.58× | **1.18–1.20×** |
| I+ 4 × 64 | 2.28–2.59× | **1.34–1.41×** |

With sharing, lanes stay 64 (one active bank). Global data-line wiring and its delay and energy are not included.

---

## 7. Dual-mode sensing (analytical; `ana22.json` "dual_mode") [A]

**Basis:**
- A single-operand command (READ, OPR) reads one row. Turning on **both** wordlines of that row gives an ordinary differential read of the split cell: BL = q, BLB = q̄.
- The root-cause report showed (§4.2) that this split-cell differential read has exactly the differential timing.
- The I+ `READ` already turns on both wordlines; `OPR` uses only the right wordline and would need the row's "both" mode, which the row gates already provide for READ.

| Option | Added circuitry | Transistors per column | SA reuse | Timing for READ / OPR | Risks |
|---|---|---|---|---|---|
| DM-A | third StrongARM on (BL, BLB) + 2:1 operand select | +21 (+9.6 %) | no | B2 window and t_sa: 4.00 → 3.25 ns | area; extra BL / BLB gate load |
| **DM-B** | transmission-gate pair switching SA1's reference input from the Vref tap to BLB, plus a control inverter | **+6 (+2.7 %)** | **yes** (SA1) | same | TG series resistance and ~2 fF on BLB (< 3 % of C_BL(16)); kickback becomes common-mode (beneficial) |

**Effect on the 42 workloads** (16 rows, measured costs):

| | Latency geomean | EDP | chain_long | parity16 | bitmap_filter8 |
|---|---|---|---|---|---|
| As built | 0.778 | 0.646 | 1.134 (B2 faster) | 1.157 | 1.088 |
| Dual-mode | **0.759** | **0.631** | **0.950** | **0.962** | **0.926** |

The **entire** feedback-chain disadvantage is recovered. Dual-operand commands keep independent single-ended sensing and their 26-tick window. Energy is unchanged in this estimate (conservative: DM-B fires one SA instead of two).

---

## 8. Hypotheses: confirmed, rejected, open

| # | Hypothesis (from the root-cause report) | Verdict | Evidence |
|---|---|---|---|
| H1 | Bitline-to-bitline coupling erodes the I+ high side and may create a depth limit | **Rejected for the foundry topology; confirmed for unshielded minimum-pitch lines** | §1.2, §2 [M-PEX, M] |
| H2 | The extracted wire C is larger than the 0.18 fF / row model | **Confirmed: 0.218 fF (+21 %)**, lowering absolute depth for both | §1.2 |
| H3 | Kickback asymmetry costs I+ margin; B2 rejects it | **Confirmed** on the real columns (I+ dynamic below pre-sense by up to 33 mV at 64–256 rows, +3 mV at 16; B2 dynamic ≥ pre-sense in every probe) | §3, §2 |
| H4 | I+ 256 rows is not supported at the as-built window | **Confirmed** (fails even at 1.6 ns, SS) | §3 [B] |
| H5 | B2 supports ≥ 4× the rows of I+ at equal window (3.6× continuous) | **Open:** the searches did not converge. Bounds: B2 ≥ 128 within 0.45 ns; I+ 128 needs > 0.90 ns | §3 [B] |
| H6 | A 0.80–0.86 × VDD reference gives 186–230 I+ rows | **Open** (0.80: 256 fails at 1.2 ns; 128 / 192 unresolved) | §4 [B] |
| H7 | The energy advantage survives equal capacity | **Confirmed** for 1 × 256 and 2 × 128 at all duty cycles; for 4 × 64 only above 1.6 % duty at FF | §6 |
| H8 | Idle-bank standby is below the ≈ 450 µW break-even | **Confirmed:** 77–215 µW per bank at FF 125 °C | §5 |
| H9 | Dual-mode sensing recovers the feedback-chain latency with the existing cell | **Confirmed analytically**; not simulated | §7 |
| H10 | Shared periphery reduces banking area | **Confirmed analytically** (to 1.18–1.41×); global wiring not included | §6 |

---

## 9. Remaining uncertainties

1. **Converged row capacity (E3) and the reference study (E2).** Only first probes exist. Finishing them needs about 2–3 h of reduced-circuit simulation at the same settings (`exp22.py e3`, `e2`). The run-time causes are known (§1.5).
2. **B2 under coupling (E1)** was not reached. This matters only for non-shielded layouts.
3. **Split-WL cell layout.** No layout exists. The coupling conclusion holds **only if** the split-WL cell keeps the foundry Metal2 shield topology. A second wordline track (Metal3) is needed per row, and its area factor (×1.1 assumed) is unverified.
4. **Lumped Vref kick model:** +18 mV optimistic on the I+ dynamic margin, −19 mV pessimistic on the Vref kick (§1.5).
5. **Standby:** decoders, control trees and the Vref generator are not included. TT values are below 1 µW and dominated by unmodelled blocks in practice.
6. **Offset statistics:** the 149 mV guard is still deterministic; Monte Carlo was not started, per instruction.
7. **Dual-mode / sharing:** analytical; TG switching and global data lines are not simulated.

**Approval requested only for completing E3 / E2 / E1-B2** with the reduced settings. No architectural modification is proposed yet.
