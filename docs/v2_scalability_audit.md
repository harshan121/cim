# V2 physical scalability audit (architecture I)

All results are deterministic. Evidence labels are defined in [v2_circuit_audit.md](v2_circuit_audit.md). The table is `characterization/audit_scalability.csv`.

Reproduce with:

```
python3 scripts/v2/splitcol.py rows             # rows (pre-existing run, results/v2/premc/split_rows.json)
python3 scripts/v2/audit/splitwl_scale.py       # wordline width, 4-256 explicit split cells
python3 scripts/v2/audit/width_macro.py         # 16 x 4 macro with C-column wordline and control-line load
python3 scripts/v2/audit/audit_scalability.py   # -> characterization/audit_scalability.csv
```

## 1. What was simulated and what was extrapolated

| Claim (before the audit) | What was actually simulated | Status after the audit |
|---|---|---|
| Full macro 16 × 4 | 16 rows × 4 explicit columns; each wordline loaded with 60 more **lumped** columns (64 total); control lines loaded with 4 columns | validated, 45 PVT |
| "Bitline scalability 128 rows" | one **representative column** (no column logic firing), 16–512 explicit cells, TT / SS / FF, both source placements; t149 measured from the wordline-driver **input** | 128 rows meets at SS with **60 ps** margin, once the real development window is used (§2) |
| "Wordline not simulated beyond 4 columns" (pre-MC report) | **Incorrect statement.** The macro always had a 64-column lumped wordline. | Corrected. Explicit split-WL rows of 4–256 cells now simulated (§3). |
| Widths 64–256 columns | nothing beyond lumped wordline load | the control lines are the limit (§4) |
| More than 64 rows in a macro | impossible: the generator has row gates for ≤ 3 predecode groups | untested |

## 2. Rows per bitline, with the measured development window

**The development window.** `t_dev` = 26 ticks = 1.30 ns runs from the controller's wordline-enable tick to SAE. The measured window from the wordline 50 % point to SAE 50 % (`width_macro.json`, 16 × 4 macro, 64-column wordline) is:
- SS 1.08 V −40 °C: **0.92 ns**;
- TT: **1.08 ns**.

The enable buffer, row gate and driver take about 0.38 ns at SS. The SAE buffer delay (208 ps at SS) is partly added back.

The row screen measures t149 from the **driver input**, so the matching window adds the driver delay (183 ps at SS, measured): **1.10 ns at SS and 1.20 ns at TT**.

| Rows | t149 SS (ns) | Window SS | Margin SS | t149 TT (ns) | Margin TT | Max disturbance SS / FF | Upsets |
|---|---|---|---|---|---|---|---|
| 16 | 0.44 | 1.10 | +0.66 | 0.27 | +0.93 | 0.108 / 0.198 V | 0 |
| 32 | 0.53 | 1.10 | +0.57 | 0.32 | +0.88 | 0.111 / 0.206 V | 0 |
| 64 | 0.70 | 1.10 | +0.40 | 0.43 | +0.77 | 0.114 / 0.214 V | 0 |
| 128 | 1.04 | 1.10 | **+0.06** | 0.63 | +0.57 | 0.116 / 0.219 V | 0 |
| 256 | 1.74 | 1.10 | **−0.64** | 1.04 | +0.16 | 0.118 / 0.222 V | 0 |
| 512 | none in 3 ns | 1.10 | fails | 1.86 | −0.66 | 0.119 / 0.224 V | 0 |

At FF the bitline develops faster (t149 of 0.21–1.45 ns), but the FF window was not measured.

**Conclusions:**
- **64 rows** is supported with margin at the selected timing.
- **128 rows** is marginal: 60 ps at SS, on a single representative column with estimated bitline capacitance (±50 %).
- **256 rows** would need about t_dev ≥ 39 ticks, i.e. 0.64 ns more, and a new row-gate design.

The earlier "meets t_dev 26 up to 128 rows" compared t149 with the nominal 1.30 ns and was **optimistic by about 0.2 ns**.

## 3. Split-wordline width: one driver, explicit cells (`splitwl_scale.json`)

One `wldrv_dual` (3.0 / 1.5 µm) drives the left wordline of C explicit `sram6t_split` cells. The line is distributed RC per `parasitics.json`. Every cell has its own precharged 16-row bitline.

| Columns | t50 near / far, SS −40 °C | Rise 10–90 % (far, SS) | Far level | Energy per pulse (TT) | Far-end disturbance TT / FF |
|---|---|---|---|---|---|
| 4 | 123 / 123 ps | 51 ps | 1.08 V | 35 fJ | 0.138 / 0.189 V |
| 16 | 138 / 138 | 72 | 1.08 | 46 | 0.131 / 0.179 |
| 32 | 154 / 155 | 100 | 1.08 | 60 | 0.122 / 0.166 |
| 64 | 183 / 185 | 160 | 1.08 | 89 | 0.105 / 0.145 |
| 128 | 237 / 242 | 295 | 1.08 | 147 | 0.083 / 0.116 |
| 256 | 336 / 360 | 602 | 1.077 | 262 | 0.059 / 0.084 |

**Readings:**
- The full-VDD split wordline is **driver-limited, not RC-limited**: near and far differ by less than 25 ps even at 256 columns.
- It settles to the full level at every width.
- Disturbance **falls** with width, because the edge is slower.

By contrast, A's 0.75 × VDD wordline reaches only 0.455 V at the far end of 256 columns at SS (`scale_wl_r0.75.json`).

**Effect inside the macro.** Widening only the wordline to 128 / 256 columns, with 4-column control load, changes the RES setup slack from +208.9 to +208.7 / +207.5 ps. The low guard goes from 753 to 752 / 736 mV. It **passes**, for the columns at the driver end.

Far-end columns see up to +237 ps of extra wordline delay at 256 columns, which comes out of the development window of §2. **Wordline width is not the limiting factor up to 256 columns.**

## 4. Control-line loading: the real width limit (`width_macro.json`)

The validated macro's 19 shared control lines are driven by buffers whose final inverter is 0.6 / 1.2 µm (`cbuf`). Those lines are SAE, precharge, the RES / CAR / TAG strobes, the function selects, the write controls and `pair`.

In the macro they drive only the 4 explicit column units. This study adds the gate load that each further column unit puts on each line. The load is an **estimate**: gate width per line × 1.3 fF/µm (the measured access-gate load), plus 0.36 fF of wire per column. The circuit and the buffers are unchanged.

| Control load | Wordline load | Corner | Result | SAE buffer delay | SAE slew 20–80 % | RES setup slack |
|---|---|---|---|---|---|---|
| 4 col (validated) | 64 col | SS 1.08 V −40 °C | pass, 0 mismatches | 208 ps | 325 ps | +208.9 ps |
| 4 col | 64 col | TT | pass | 156 ps | 237 ps | +696.8 ps |
| **16 col** | 16 col | SS −40 °C | **FAIL**: 30 mismatches, first causal error `capture_timing` in `ADD_BIT` (setup −156 ps); guards and disturbance invalid after the failure | 615 ps | 890 ps | −159.5 ps |
| **64 col** | 64 col | SS −40 °C | **FAIL**: 85 mismatches, SAE peaks at **0.5 V** (never reaches VDD in the window) | – | – | – |
| **128 col** | 128 col | SS −40 °C | **FAIL**: 113 mismatches, SAE peak 0.4 V | – | – | – |
| **128 col** | 128 col | TT | **FAIL**: 85 mismatches, SAE peak 0.5 V | – | – | – |

The loads added per extra column are in `ctl_cap_added_fF` of `width_macro.json`; for SAE it is 8.7 fF per column.

**Conclusion.** With its existing control-line buffers, the selected macro is **electrically validated only at its simulated 4-column width**. Even 16 columns fails at SS.

This is a **circuit-level sizing limitation**, not an architectural one. The SAE, strobe and select drivers (or a repeater tree) must be sized for the real fanout, about 0.52 pF on SAE at 64 columns. Doing so is a circuit change, outside this audit. The energy of those larger buffers is the "control-line load" term of the energy extrapolation (an estimated 43 fJ per column per sense command). Because the runs fail, **the energy slope could not be measured**.

## 5. Largest reasonably supported configuration

| Dimension | Supported by evidence | Limit and reason |
|---|---|---|
| Rows | 64 with margin; 128 marginal (+60 ps at SS) | development window; generator ≤ 64 rows |
| Wordline columns | 256 (driver-limited, settles, low disturbance) | – |
| Control-line columns | **4** (as built) | buffers sized for 4 columns; 16 fails |
| **Validated macro** | **16 × 4** (45 PVT, all programs) | – |
| **Plausible after buffer redesign (hypothesis, not simulated)** | **64 × 64 to 128 × 64** | rows: development window. Columns: wordline OK to 256, but SAE / strobe timing must be re-validated with real buffers and clock skew. |

## 6. Limitations that need physical layout

1. **Bitline and wordline capacitance.** Both are ±50 % estimates. The 128-row margin (60 ps) is smaller than that uncertainty.
2. **Control-line and strobe skew across a wide row.** Clock-tree / repeater design, and its RC and skew, are needed before RES / CAR / TAG setup and hold at 64+ columns can be stated.
3. **Pitch-matched column unit** (213 T, about 620 µm²). Its height, and whether 2–4 column interleaving is needed, set the real lanes per row ([v2_energy_area_audit.md](v2_energy_area_audit.md) §6).
4. **Split-WL cell layout.** The second wordline track, its coupling to q / qb, and the cell area are unknown.
5. **Supply and ground IR drop** under 64–128 simultaneous SA firings, and the Vref distribution with real decaps. Both are ideal in all simulations.
