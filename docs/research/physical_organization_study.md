# Preferred physical organization: 1 × 64, 1 × 128, 1 × 256, 2 × 128, 4 × 64

**Basis:**
- Control timing: `scal21` reduced circuits at SS 1.08 V −40 °C [M-red], with **endpoint coverage**: every flip-flop must capture both pulses, and every leaf must reach 0.9 VDD with a width ≥ 290 ps.
- Wire cases bounded by the PDK (`wire21.py`):
  - schematic model (R × 1, C × 1);
  - worst plausible, dense quiet routing (R × 1.9, C × 3.19);
  - Miller worst (R × 1.9, C × 4.59).
- Area and the other structural items come from `org21.py` [E], with assumptions stated there.

All organizations execute one command stream (SIMD, lockstep). Banks share the controller; they are not independent processors.

## 1. Control timing and integrity (SS)

| Organization | Lanes | Tree delay, schematic | Worst plausible | Miller worst | Pulse width min (worst plausible) | k_local for own-window completion (schematic / worst) | Tree devices (T / gate µm) |
|---|---|---|---|---|---|---|---|
| 1 × 64 (existing tree) | 64 | 301 ps [M] | 386 ps [M] | 437 ps (`rep4` at 64 = existing) [M] | 502 ps | 16 / 17 | 20 / 54 |
| 1 × 128, G1 | 128 | 355 ps [M] | 467 ps [M] | 531 ps [M] | 487 ps | 17 / 19 | 36 / 103 |
| 1 × 256, G1 end-fed | 256 | 449 ps [M] | 644 ps [M] | **invalid** [M] | 421 ps | 18 / 22 | 68 / 196 |
| **2 × 128, G1 centre-fed** (one central root, two 128-column halves) | 256 | **429 ps** [M] | **578 ps** [M] | **666 ps, valid** [M] | 446 ps | 18 / 21 | 68 / 196 |
| 4 × 64, G1 spine + branch buffer per bank | 256 | 535 ps [M] | 767 ps [M] | not run | 459 ps | 20 / 25 | 84 / 239 |
| (1 × 256, existing tree) | 256 | 569 ps [M] | **0 / 256 endpoints** [M] | – | 0 | – | 68 / 184 |
| (4 × 64, existing spine driver) | 256 | 568 ps [M] | **invalid** (64 / 256) [M] | – | 168 ps | – | 84 / 227 |

k_local is derived [A] as ⌈(tree + 431 ps clk → valid − 80 ps + 100 ps guard) / 50 ps⌉, where 431 ps is the array-measured clk → valid.

## 2. Structure, energy, area (64 rows, I+) [E unless marked]

| Organization | Control energy per net pulse (per lane) | Row periphery | Control trees (25 nets) | Global routing | Total area (2.5 … 4.0 µm² / T) | Cells / total | Implementation complexity |
|---|---|---|---|---|---|---|---|
| 1 × 64 | 540 fJ (8.4) [M] | 1 driver / row, 64-column load | 2.7k µm² | – | 54–75k µm² | 0.18–0.25 | lowest; validated at the transistor level |
| 1 × 128 | 1072 fJ (8.4) [M] | 1 driver / row, 2× load | 5.2k | – | 107–149k | 0.18–0.25 | low: G1 driver resize |
| 1 × 256 | 2099 fJ (8.2) [M] | 1 driver / row, 4× load, longest WL | 9.8k | – | 213–297k | 0.18–0.25 | low, but **not robust to coupling** |
| 2 × 128 | 2104 fJ (8.2) [M] | central decoder, 2 drivers / row (2× load each) | 9.8k | centre feed, no extra spine (the trunk is the tree) | 213–297k | 0.18–0.25 | low; the organization of the IHP SRAM macro (central row decoder, 128 columns per side) [PDK-ref] |
| 4 × 64 | 2337 fJ (9.1) [M] | 4 drivers / row (1× load each) | 11.9k | spine ≈ 3.7k µm² | 219–303k | 0.18–0.25 | medium: extra buffer level, four driver strips |

- **Area differences between the 256-lane options are within about 3 %** [E]: the column units dominate, at ≈ 90 % of the area.
- **Peripheral duplication** (row drivers per row, tree roots) costs ≈ 1 % per extra bank at 64 rows.
- **SIMD throughput** is set by the lane count (256 vs 128 vs 64). The per-command latency differs only through k_local, under the own-window contract (strategy B). Under strategy C the tree delay is hidden; no stall occurs while dependency slack > guard [A].

## 3. Wordline (the axis the control study does not cover)

Measured so far, 64 columns [M, `wl21`]: `inv2` 3.0 driver, far rise at SS 224 ps.

The wider-wordline runs at 128 / 256 columns are queued (`wl21_wide.json`):
- 2 × 128 needs a 128-column wordline;
- 1 × 256 needs a 256-column wordline;
- 4 × 64 keeps the validated 64-column wordline.

If 128-column wordlines need only a driver resize to keep the 64-column rise time, 2 × 128 keeps the validated sense timing. Otherwise `t_dev` must grow for 2 × 128 and 1 × 256, but not for 4 × 64. **Result [M, `wl21_wide.json`: split-wordline cells, distributed WL RC, 16-row bitline load]** (far-end 50 % rise / 10–90 % rise at SS 1.08 V −40 °C; disturbance at the far cells):

| WL columns | inv2 1.5 | inv2 3.0 (array driver) | inv2 4.5 | Disturbance (inv2 3.0 / 4.5) |
|---|---|---|---|---|
| 64 (validated) | 224 / 272 ps | **224 / 165 ps** | 175 / 116 ps | 0.082 / 0.090 V |
| 128 | 334 / 569 | 282 / 297 | **215 / 201 ps** | 0.066 / 0.075 V |
| 256 | 557 / 1095 | 400 / 608 | 297 / 424 ps | 0.047 / 0.056 V |

FF (hold / disturbance corner): 128 columns with inv2 4.5 gives 119 ps rise and 0.132 V disturbance, against 0.144 V for the validated 64-column point.

- **128-column wordline (2 × 128): condition (i) met.** A 1.5× driver (inv2 4.5) gives a far rise of 215 ps, at or below the validated 64-column timing (224 ps). The validated `t_dev` therefore holds, and disturbance stays below the validated level. Cost [E]: driver energy 121 vs 65 fJ per WL pulse.
- **256-column wordline (1 × 256): needs more.** Even inv2 4.5 is +73 ps (rise) and +259 ps (10–90 %) slower than validated. It needs a ≈ 2–3× driver or a longer `t_dev` (≥ 2 ticks at SS). One more argument against the monolithic 256 form.

## 4. Recommendation

**Preferred: 2 × 128, centre-fed G1 (256 lanes).** [M-red timing; E area]

- **Fastest** of the 256-lane options: 429 ps schematic, 578 ps worst plausible.
- **The only 256-lane form valid at all three wire corners, including the Miller worst**: 666 ps, width 382 ps.
- Same devices and energy as end-fed G1; area within 1–3 % of the alternatives.
- Matches the organization IHP chose for its own SG13G2 SRAM macros.

**Not chosen:**
- **4 × 64:**
  - robust (width 459 ps at the worst plausible case);
  - but +100 … +190 ps tree delay, +11 % control energy per pulse, +22 % tree gate width, and a third driver strip per row;
  - its advantage (the validated 64-column wordline) only matters if the 128-column wordline result (§3) is poor.
- **1 × 256:** fails at the Miller-worst corner; requires shielding or spacing discipline.
- **1 × 64 / 1 × 128:** the most robust, but ¼ / ½ of the SIMD throughput at the same area per lane. They remain the right choice for a first silicon test vehicle (1 × 64 is the only fully transistor-validated array).

**Conditions:**
- **(i)** the 128-column wordline result (§3): **met** (inv2 4.5: 215 ps ≤ 224 ps validated);
- **(ii)** the CTS-256 test structure confirming C ≤ ×3.2 with design spacing (`layout_test_structure_plan.md`).

If (ii) fails, 4 × 64 becomes the preferred form.
