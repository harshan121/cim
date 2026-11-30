# Physical implementation roadmap: schematic I+ / B2 to a manufacturable SG13G2 macro

**Status:** there is no layout, no extracted parasitics and no statistical analysis. Everything below is a plan or an estimate, labelled [A] (analytical), [M] (measured at schematic level) or [P] (PDK / literature fact with source).

It extends `docs/v2_asic_path.md`, which covers V2 tools, DRC / LVS / PEX flow and controller synthesis, and does not repeat it.

## 1. The dominant physical question: periphery versus array

| Item | I+ | B2 | Source |
|---|---|---|---|
| Column unit | 219 T, 147 µm gate width | 224 T, 149 µm gate width | [M] `results/v2.1/transistor_counts.txt` |
| Cell | split-WL 6T: two wordline tracks per row, area 1.00–1.20 × the foundry 6T tile | foundry-style 6T | [A] `docs/v2_asic_path.md` |
| Rows per column unit (sensing-limited) | 64 with margin, 128 marginal (+60 ps at SS) at the present t_dev | not measured beyond 16; differential, about 2× signal | [M] V2 row study; [A] |

**Periphery-to-array area.** The V2 analytical estimate of the column-unit area is about 620 µm², roughly 2.5–4 µm² per transistor including routing [A]. At 16 rows × about 2.9 µm² per cell, the cells are about 46 µm² per column. **Periphery is about 90 % of the macro area at 16 rows** for both architectures. At 128 rows it would be about 60 %.

**Consequence:**
- Storage density, and therefore SRAM bit density and operations per area, is decided first by rows per column unit, and only second by I+ versus B2.
- Single-ended I+ sensing limits rows. Differential B2 sensing is expected to allow more rows at the same development time [A]. **This is a structural density advantage for B2** that does not appear in the 16-row comparisons.

**Pitch matching.** About 620 µm² at a 2.4 µm column pitch is a strip about 260 µm long, against a cell column of 19 µm for 16 rows. Options:
- fold the column unit over 2–4 pitches (interleave two arrays, as in Wang et al. JSSC 2020: logic shared between left and right arrays [P]);
- share one unit between bitline pairs through a column multiplexer, at a throughput cost.

## 2. Requirements by step

| Step | Requirement | Present state | Expected effect on conclusions |
|---|---|---|---|
| Transistor sizing | minimum-pitch-compatible devices. The column periphery uses up to 2–4.8 µm devices (control buffers, write drivers 2 µm) | schematic only | larger devices than pitch allows mean folded layout and longer local wires |
| Custom bitcell | split-WL 6T (I+) is not a foundry cell: two poly or metal wordline tracks per row, pitch increase. B2 can use the foundry push-rule 6T (open-PDK SRAM macros exist [P: `libs.ref/sg13g2_sram`]) | none | I+ pays a cell-area and characterization cost that B2 does not |
| Column periphery layout | pitch-matched StrongARM SAs (two per column in I+, one in B2), latches, LUT, carry, write driver | none | the main area-risk item (§1) |
| Wordline / bitline routing | WL in Metal1 + poly strap; BL in Metal2 (assumed) | estimated R / C ±50 % | V2 row margin at 128 rows (+60 ps) is inside that uncertainty |
| Control routing | trunk + local nets per 16 columns; Metal3 / Metal4 trunk | lumped / segmented RC, wire < 1 % of the delay [M-red] | **wire RC could become relevant** if coupling and via R are 3–10× the assumed values (`physical_scaling_model.md` sensitivity) |
| Power distribution | separate rails per block in simulation (ideal) | **no IR drop / ground bounce modelled** | peak control current about 2 mA at 64 columns, 7 mA at 256 (SS) [M-red]; SA and write-driver currents add; needs a grid and decap |
| DRC / LVS | KLayout decks of the open PDK | – | – |
| PEX | Magic / OpenRCX | – | replaces `characterization/parasitics.json` |
| Post-layout simulation | the same harness, extracted netlists | – | all timing margins re-measured |
| PVT | deterministic 45-point matrix exists (16 × 4); 64-column array: TT + SS only | partial | the FF hold check of the 64-column tree is pending |
| Local mismatch / Monte Carlo | not started (by instruction) | – | single-ended sense margin (I+) and SA offset are the first targets |
| Supply-noise sensitivity | not modelled | – | the SA reference (Vref) of I+ is supply-coupled: a first-order risk that B2's differential sensing does not have |
| Yield | not addressed | – | needs Monte Carlo on cell, SA and timing paths |

## 3. Conclusions that may change after extraction

1. **Control-distribution delay.** Schematic wire RC is < 2 ps. Extracted coupling capacitance between parallel control lines, plus vias, could multiply the wire C by 2–3 and the R by 3–10. The model predicts the 64-column SS tree delay rising from 297 ps to 317–365 ps under those factors [A]. That is small at 64 columns but large at 256 (542 → 652–986 ps).
2. **Row-count limits.** The bitline capacitance is ±50 %. The 128-row margin of +60 ps for I+ could become negative.
3. **Read disturbance.** It depends on wordline edge rate and cell β-ratio after layout (0.15–0.22 V measured at schematic level).
4. **Energy.** Wire capacitance on bitlines, wordlines and control is a large part of per-command energy. The I+ versus B2 energy ratios may shift by tens of percent.
5. **The register clk → Q (430 ps at SS)** is dominated by the 10 fF RES load. Wiring that load across a folded column layout adds capacitance, so this delay grows.

## 4. Recommended first layout experiment

**One column slice of each architecture, 16 rows, laid out, DRC / LVS clean, extracted.** Contents:
- I+: 16 split-WL cells + `col_i21fb`;
- B2: 16 foundry-style 6T + `col_conv21`.

**Purpose:**
- the real column-unit area and pitch (the dominant density question, §1);
- the extracted RES-net capacitance (clk → Q) and the local control-net capacitance (tree delay);
- extracted bitline capacitance (row limit) and the cell area of the split-WL 6T against the foundry 6T.

**Why first:**
- every architectural conclusion that remains open (density, rows per unit, register delay, I+ versus B2 area) depends on these numbers;
- a full macro layout would be wasted if the column unit cannot be pitch-matched;
- cost: one custom cell plus about 220 transistors of periphery per architecture.

**Not before:** the timing contract (`next_experiment_plan.md`) is fixed at schematic level, so the laid-out column implements the final schedule.
