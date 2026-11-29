# V2 energy and area audit (architecture I, with A for reference)

All energies are at TT 1.2 V 27 °C unless stated. Evidence labels are defined in [v2_circuit_audit.md](v2_circuit_audit.md). No Monte Carlo was run.

Reproduce with:

```
python3 scripts/v2/audit/energy_split.py     # instrumented runs (A, I; char, primitives, kernel; TT + FF char)
python3 scripts/v2/audit/audit_energy.py     # -> characterization/audit_energy_breakdown.csv, audit_primitive_energy_tt.csv
python3 scripts/v2/audit/audit_primitives.py # -> characterization/audit_primitive_costs.csv
python3 scripts/v2/audit/audit_area.py       # -> characterization/audit_area_breakdown.csv
```

## 1. How energy is measured, and what it includes

**Integration.** `simlib.energy` integrates −V·I of each ideal supply source with the trapezoidal rule. The interval is each command window `[start, end + 1] × 50 ps` from the RTL trace (`macro_tb.command_windows`).

The windows are contiguous, so a program's energy is the sum of its commands. Every rail is integrated once, so there is no double counting.

The **sign convention** is correct. Small negative values (Vref, Vddw) are charge returned to an ideal source by coupling. They are real in the simulation and below 1 % of the total.

**Attribution: a precharge pays for the previous command.** The bitline swing produced by a development or a write is restored in the *next* command's PRE phase. A command's precharge energy therefore depends on its predecessor. Program totals are exact; individual commands carry a history term.

**Included:**
- every transistor of the macro (cells, precharge, SAs, column logic, latches, write drivers, row gates, wordline drivers, predecoders, control-line buffers, Vref taps);
- leakage during each command window.

**Not included:**
- the controller logic, synthesized but not simulated (13 005 µm² at 16 × 4);
- the timing generator (an ideal phase-tick adapter);
- Vref and supply generation (ideal pins);
- I/O and data movement outside the macro;
- the drive energy of the ideal stimulus sources into the first control-buffer stage.

**Verification of the instrumented split.** Every block was given its own ideal VDD source; devices and sizes are unchanged (`spice/audit/column_unit_audit.spice`). The summed energy of all 8 instrumented runs equals the validated results to within 0.0002 %:

| Run | Instrumented (fJ) | Validated (fJ) |
|---|---|---|
| I characterization program | 10 951.9 | 10 951.9 |
| I primitives program | 57 726.7 | 57 726.6 |
| A primitives program | 45 004.9 | 45 004.9 |

All runs have 0 mismatches.

**Standby (idle tail, 4 ns after the last command):**
- I: 0.70–0.79 µW at TT and 9.7 µW at FF 1.32 V 125 °C, for the whole 16 × 4 macro.
- A: 0.64–0.73 µW at TT and 5.8 µW at FF 125 °C.

At TT, leakage is negligible against about 300 µW of active power (1.2 pJ per 4 ns command).

## 2. Component breakdown of one command (16 × 4 macro, 64-column wordline)

From `characterization/audit_primitive_energy_tt.csv`; fJ per command, mean over all occurrences in the three TT programs.

| Component (rail) | READ I | READ A | AND (2-row) I | AND A | ADD_BIT I | ADD_BIT A | WRITEBACK I | WRITEBACK A |
|---|---|---|---|---|---|---|---|---|
| Bitcells (Vdd) | 0.0 | 0.0 | 0.6 | 94.6 | 0.3 | 89.5 | 10.4 | 7.3 |
| Bitline precharge (Vpre) | 56.7 | 57.7 | 56.8 | 57.3 | 45.5 | 46.0 | 53.4 | 57.4 |
| Wordline drivers + line (Vwl + Vddwl) | 180.9 | 68.8 | 350.1 | 189.9 | 276.3 | 165.1 | 147.6 | 104.5 |
| Row decode (predecoders + row gates) | 179.2 | 62.9 | 238.1 | 172.5 | 178.3 | 130.6 | 196.7 | 92.0 |
| Sense amplifiers (Vdds) | 144.5 | 180.7 | 81.8 | 87.2 | 92.7 | 86.5 | 71.8 | 70.7 |
| Reference (Vref) | 1.2 | 1.2 | 9.6 | 9.6 | 8.0 | 8.1 | −8.7 | −8.7 |
| Operand conversion | 109.5 | – | 44.0 | – | 42.4 | – | 42.3 | – |
| Full adder (x, sum, cout) | 148.4 | 141.4 | 31.8 | 31.3 | 100.8 | 98.8 | 94.5 | 87.6 |
| Function select | 51.4 | 51.3 | 16.2 | 16.2 | 60.0 | 59.8 | 39.1 | 39.2 |
| RES / CAR / TAG flip-flops | 110.4 | 110.2 | 22.4 | 22.4 | 100.2 | 99.7 | 106.5 | 105.2 |
| Writeback (mux + drivers) | 22.9 | 22.8 | 63.2 | 66.2 | 28.9 | 32.2 | 123.1 | 110.2 |
| Control-line buffers (Vcbuf) | 226.2 | 222.4 | 338.5 | 303.6 | 387.3 | 352.3 | 350.0 | 258.5 |
| **Total** | **1231.1** | **919.3** | **1252.7** | **1050.6** | **1320.5** | **1168.3** | **1226.5** | **923.9** |
| Latency (ns) | 4.0 | 4.6 | 4.0 | 4.6 | 4.0 | 4.6 | 2.1 | 2.1 |

Per-command energies are **data- and history-dependent**: for example, AND 1252.7 fJ against XOR 1063.0 fJ in different program positions. The tables report means; `audit_energy_breakdown.csv` has every command.

**Program-level shares (I, TT, three programs):**

| Share of total energy | |
|---|---|
| Control-line buffers | 23–26 % |
| Wordlines | 16–20 % |
| Row decode | 14–17 % |
| Sense amps | 7–10 % |
| Full adder | 7–10 % |
| Latches | 7–9 % |
| Operand conversion | 5–7 % |
| Writeback | 4–6 % |
| Precharge | 4 % |
| Function select | 3–4 % |
| Bitcells | < 0.5 % |

**52–61 % of the 16 × 4 macro's energy is fixed per-command overhead**, not column-dependent.

## 3. Energy per operation and per active column

**Column-dependent part.** This is: cells, precharge, SAs, conversion, full adder, function select, latches and writeback.
- It is measured per column (÷ 4).
- It **scales with all physical columns**, active or not. Masks gate memory writes only, so every column senses and computes on every command.

**Shared part:**
- **Wordline:** measured for a 64-column row; scaled with the measured split-WL curve (`splitwl_scale.json`: 35 / 46 / 60 / 89 / 147 / 262 fJ per line at 4 / 16 / 32 / 64 / 128 / 256 columns).
- **Decoder:** constant.
- **Control-line buffers:** their self-load is measured. The added load of C − 4 columns is an **analytical estimate** of 43 fJ per extra column per sense command, from gate widths × 1.3 fF/µm plus wire. The width study could not measure it, because the existing buffers fail beyond 4 columns ([v2_scalability_audit.md](v2_scalability_audit.md)).

Selected operations, from `characterization/audit_primitive_costs.csv`. "64 col." is the extrapolation to a 64-column array; "fJ / lane" is the 64-column value divided by 64.

| Operation | Native? | Latency | 16 × 4 macro | Column part / col. | 64 col. | fJ / lane |
|---|---|---|---|---|---|---|
| Ordinary read (READ) | native | 4.0 ns | 1231 fJ | 161 fJ | 13.5 pJ | 210 |
| Ordinary write (WRITE) | native | 2.2 ns | 1079 fJ | 71 fJ | 6.9 pJ | 108 |
| Two-operand sensing + Boolean (AND, measured mean) | native | 4.0 ns | 1253 fJ | 79 fJ | 8.6 pJ | 134 |
| Boolean XOR | native | 4.0 ns | 1063 fJ | 133 fJ | 11.6 pJ | 181 |
| Full addition (ADD_BIT) | native | 4.0 ns | 1321 fJ | 118 fJ | 11.0 pJ | 171 |
| Local latch update (CARRY_SET 0 / TAG_SET ZERO) | native | 1.6 ns | 394–407 fJ | 15–65 fJ | 3.9–5.9 pJ | 60–92 |
| Masked writeback (WRITEBACK, TAG) | native | 2.1 ns | 1141 fJ | 112 fJ | 9.4 pJ | 147 |
| Complete add of one bit with writeback | sequence | 6.1 ns | 2547 fJ | – | 21.9 pJ | **341** |
| Subtract one bit (NOT, WB, ADD, WB) | sequence | 12.2 ns | 5065 fJ | – | 46.1 pJ | 721 |
| 3-input AND (a·b·c) | sequence | 10.1 ns | 3732 fJ | – | 28.1 pJ | 439 |

In a 64-column array, about 74 % of the add-with-writeback energy is column-dependent, 22 % is the control lines (19 % estimated added load + 3 % buffer self-energy), and only about 3.6 % is the wordline and decode, which is amortized.

## 4. Why architecture I uses more energy than architecture A

**On the measured 16 × 4 macro,** I is 13–34 % higher per command: ADD_BIT +152 fJ, READ +312 fJ, WRITEBACK +303 fJ. The component split shows exactly where:

| Δ (I − A), ADD_BIT | fJ | Cause |
|---|---|---|
| Wordlines | +111 | two full-VDD lines (left of row a, right of row b) instead of one line at 0.75 × VDD; energy ∝ V² and per-line drive overhead |
| Row decode | +48 | two row gates per row (`XRS`, `XRR`) and the `aen·both` gate |
| Operand conversion | +42 | 20 T per column that A does not have |
| Control buffers | +35 | the `pair` / `both` lines and the second row-gate enable |
| Bitcells | **−89** | A's two-row access draws contention current through the cells of the mixed case (the disturbance path). I has none, since only one cell connects to each bitline. |
| Other | +5 | |

For single-row READ, WRITE and WRITEBACK the gap is larger (+110 to +310 fJ). I drives **both** wordlines of the row (two drivers, two row gates), and its operand conversion still switches. A drives one 0.75 × VDD wordline.

**Per column, the architectures are almost equal:**

| Column-dependent part, per column | I | A |
|---|---|---|
| ADD_BIT | 117.7 fJ | 128.1 fJ |
| WRITEBACK | 135.3 fJ | 119.4 fJ |
| READ | 160.9 fJ | 141.1 fJ |

The extra energy of I is mostly **per-command overhead** of the row periphery (two wordlines, two row gates). At 64 columns the difference shrinks to about 4 % on the kernels (`audit_kernel_comparison.csv`: 8-bit add 2.82 pJ against 2.72 pJ per element). The earlier conclusion "I uses 16–19 % more energy" is valid **only for the 4-column macro**.

## 5. Largest contributors and unnecessary switching

**Largest contributors in a 64-column array** (add with writeback, per bit-plane, extrapolated):

| Component | Share |
|---|---|
| Column logic (latches 15 %, full adder 14 %, function select 7 %, operand conversion 6 %) | 43 % |
| Control-line load (estimated) | 19 % |
| Sense amps | 12 % |
| Write drivers and mux | 11 % |
| Precharge | 7 % |
| Wordline + decode | 3.6 % |
| Bitcells | 0.8 % |

**The array itself (cells, precharge, wordline) is under 10 %: the energy is in the digital column datapath.**

**Unnecessary switching visible in the measurements** (not removed, per the audit rules):
1. **The full adder and function select evaluate on every sense**, whatever the selected function: 148 + 51 fJ on a READ, for 4 columns. They are combinational on s_and / s_nor / CAR.
2. **The operand conversion switches on single-row commands, where it is a pass-through:** 110 fJ on READ, 42 fJ on WRITEBACK.
3. **The SAs reset outputs to (0, 0) after every sense,** so s_and / s_nor and the whole column logic toggle twice per command, including during write commands. On WRITEBACK: full adder 95 fJ, latches 107 fJ and SAs 72 fJ, with no sensing needed.
4. **Master latches of the RES / CAR / TAG flip-flops track f** while their clocks are low: about 100 fJ per command even when only one latch is strobed.
5. **Both wordlines and both row gates of a row fire on single-row access** in I.
6. **The dual-level wordline driver stage is redundant** at VWL = VDD; this costs area rather than energy.

## 6. Area audit

### 6.1 Method

| Component | Area source |
|---|---|
| Bitcells | foundry BITKIT 16 × 2 tile incl. taps: 3.50 µm² per cell (GDS). Split-WL cell 1.00–1.20 × (analytical; no layout). The project cell (PD 0.30, PU 0.15, AX 0.15) is smaller than the foundry cell (AX 0.30); using the foundry tile is conservative. |
| Column logic and SAs | transistors × 2.87 µm²/T (foundry COLCTRL2: GDS bbox / CDL devices) |
| Precharge and write drivers | × 3.27 µm²/T (foundry BLDRV) |
| Wordline drivers | × 5.72 µm²/T (foundry ROWDEC8) |
| Row gates and predecoders | SG13G2 standard-cell NAND / inverter areas (Liberty) |
| Vref taps | 5 µm² per column (decap 4 µm² + routing; analytical) |
| Controller | synthesized cell area, log-interpolated in array size (RTL synthesis) |
| Routing | +20 % on all peripheral logic (analytical assumption) |

**Correction to the earlier model** (`characterization/v2_area_energy.csv`, `scripts/v2/area_energy.py`): it applied the ROWDEC8 density (5.72 µm²/T, which includes large drivers) to the small NAND row gates. That overstated the row periphery. It also omitted routing.

**Cross-check of the column logic with SG13G2 standard-cell equivalents:** 448 µm² per column, against 618 µm² at foundry density (no routing), for conversion, full adder, function select, latches and write logic. The foundry-density figure is about 1.4× the standard-cell equivalent, so it is the conservative one.

### 6.2 Column unit r (213 T per column, foundry density, no routing)

| Block | T | µm² |
|---|---|---|
| Precharge | 3 | 9.8 |
| Sense amplifiers (2) | 30 | 86.1 |
| Operand conversion | 20 | 57.4 |
| Full adder | 22 | 63.1 |
| Function select | 38 | 109.1 |
| RES / CAR / TAG latches | 60 | 172.2 |
| Write control (muxes, enable) | 26 | 74.6 |
| Write drivers | 14 | 45.8 |
| **Total** | **213** | **618** |

**Row periphery per row (I):** 2 × (row gate + `wldrv_dual`) = 62 T at 16 rows. A has 31 T.

### 6.3 Configurations (`characterization/audit_area_breakdown.csv`)

"Electrical status" refers to [v2_scalability_audit.md](v2_scalability_audit.md). Every configuration other than 16 × 4 is **not electrically validated**.

| Config | I total (µm²) | µm² / bit | Array efficiency | Column logic | Row periphery | Controller | A total (µm²) | Electrical status |
|---|---|---|---|---|---|---|---|---|
| 16 × 4 | 23 735 | 371 | 0.9 % | 12 % | 18 % | 66 % | 21 276 | validated (macro) |
| 32 × 32 | 64 320 | 62.8 | 5.6 % | 37 % | 14 % | 42 % | 57 658 | not validated |
| 64 × 64 | 113 726 | 27.8 | 12.6 % | 42 % | 16 % | 29 % | 100 450 | not validated |
| 128 × 64 | 161 440 | 19.7 | 17.8 % | 29 % | 24 % | 28 % | 137 673 | not validated; > 64 rows needs a new row-gate design |
| 128 × 128 | 250 226 | 15.3 | 22.9 % | 38 % | 15 % | 23 % | 222 051 | not validated |
| 128 × 256 | 415 477 | 12.7 | 27.6 % | 46 % | 9 % | 17 % | 378 485 | not validated |

The I totals assume a 1.0× split-WL cell; the 1.2× case adds 2–6 %. Shares are in the CSV.

**The existing 128 × 64 estimate** in `v2_scalability.csv` was 146 325 µm² (I, low cell estimate). This audit gives 161 440 µm². The +10 % is the routing allowance, net of the row-gate correction.

**Densities against foundry data:**

| Design | µm² / bit |
|---|---|
| Foundry single-port 256 × 64 macro (incl. its periphery and BIST) | 5.69 |
| Foundry 1024 × 64 | 4.03 |
| I at 128 × 64 | 19.7 (**3.5× worse** than the 256 × 64 macro) |
| I at 128 × 256 | 12.7 (2.2× worse) |

**Compute-logic density:** 64 one-bit ALU lanes in about 47 000 µm² (column logic incl. routing) at 128 × 64. That is 1.4 lanes per 1000 µm², or one 1-bit full-adder lane per 735 µm².

**Pitch matching (analytical; layout risk).** One column unit is about 620 µm² per bitline pair. At the foundry cell width of 2.81 µm (or 1.07 µm in the other orientation), the column unit is **220–580 µm tall**. That is 13–35× the height of a 16-row cell array, and 1.7–4.5× even at 128 rows. Without layout it is unknown whether 213 T fit at bitline pitch, or need 2–4 column pitches with interleaving (which reduces the lanes per row). **This is the main unresolved area risk.**
