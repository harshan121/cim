# V2.2 investigation: why I+ has less sensing margin and fewer rows than B2

**Starting point:** checkpoint `v2.1-decision-2026-12-01`, which is unchanged.

**Scope:** root-cause analysis only. Nothing was redesigned, resized, re-referenced or retimed, and **no new simulation was run**.

**How the numbers were produced:**
- Every number comes from stored, committed simulation data, re-processed by one script:
  - [`scripts/v22/rootcause22.py`](../../scripts/v22/rootcause22.py) → [`results/v2.2/rootcause22.json`](../../results/v2.2/rootcause22.json) and `fig/v22_*.svg`.
- The script has a validation gate. Its re-implementation of the single-ended t149 criterion must reproduce the stored V2.1 values (`rows21.json`) exactly, and it does at all 12 TT/SS points.

**Labels:**

| Label | Meaning |
|---|---|
| [M] | measured in a stored transistor-level simulation |
| [A] | analytical, derived from measured data |
| [E] | estimate; the assumption is stated |
| [CF] | counterfactual: a different threshold applied to the *same* measured bitline waveform |
| [Lit-Si] / [Lit-Sim] | literature result from fabricated silicon / from simulation only |

[CF] is valid only because bitline development before SAE does not depend on the DC value of Vref, which drives only SA gates. The coupling a different Vref would cause at SAE is not captured.

**Data sources:**

| Source | Content |
|---|---|
| `results/v2/premc/split_rows.json` | One column of explicit split-WL 6T cells, 16–512 rows, TT / SS / FF. Single-ended dual-operand access with WL = VDD, a worst-case background (every unselected cell leaks the expected-high line) and a 3 ns WL window. |
| `results/v2.1/ctrl/rows21.json` | Same column, same-row differential read. |
| `results/v2.1/evidence/scale_{i21fb,conv21}_16x64_{ss,tt}*` | Complete 16 × 64 arrays of I+ and B2. |
| `characterization/v21_primitive_costs_{ss,tt}64.csv` | Per-command costs. |
| `bench21` | The 42 workloads. |
| `results/sense_amp.json` | V1 StrongARM offset Monte Carlo. |

---

## 0. Answers in brief

1. **Why B2 has 2.5× the margin.** The 2.5× is the product of three factors:

   | Factor | Value | Nature |
   |---|---|---|
   | A single-ended comparison can use at most half of a bitline swing; a differential pair uses all of it | 2.0× | fundamental |
   | I+'s reference (0.70 × VDD) is not centred in the 16-row swing | 1.52× | implementation choice |
   | I+'s longer development gives it slightly more swing | 0.84× (in I+'s favour) | timing |

   At 16 rows neither design is limited by signal development: both bitlines are fully swung by SAE.
   - The 370 mV is a property of where Vref sits, VDD_BL − 0.70 × VDD.
   - The 944 mV is simply the full swing.

   During SA regeneration, I+ also loses another ~140 mV to kickback, because its two SA inputs (a ~10 fF bitline and a decoupled Vref node) have very different impedances. B2 loses nothing at SS, so the effective ratio rises to **4.1×** [M].

2. **Why I+ supports fewer rows.**
   - The first and only failing mechanism up to 512 rows is **development time**: the bitline RC charge needed, C_BL·ΔV_required / I_read.
   - Leakage, disturbance and read stability are far from their limits.
   - The two architectures differ only in ΔV_required, because read current and bitline capacitance are identical:
     - I+ must pull a line from ~1.084 V to below Vref − 149 mV, i.e. **0.48 V** at SS;
     - a differential read needs **0.149 V**.
   - The measured slope of t149 against N is **3.33× steeper** (SS; 3.52× at TT), matching the swing ratio of **3.22×** (3.47× at TT) [M/A].
   - Inside the same 1.10 ns SS window this gives **139 vs 500 rows (3.6×)** when interpolated, or 128 vs 256 rows at powers of two with zero slack. The "4×" (64 vs 256) appears only if I+ must also keep ≥ 100 ps of slack.

3. **The transistor-level mechanisms**, ranked in §8:
   - single-ended referencing to a fixed Vref, giving the large required swing;
   - reference placement at 0.70 × VDD;
   - kickback asymmetry between the bitline and the Vref node;
   - capacitive overshoot of the bitline at small C_BL, which does not cancel single-ended;
   - unmodelled bitline-to-bitline coupling (layout; not yet evidenced).

   **Not responsible:** access-transistor strength, cell ratio, bitline capacitance, precharge level, wordline drive, read disturbance and leakage. All of these are identical in the two designs or measured to be small.

4. **Is it inherent to split-wordline 6T?**
   - **Partly.** The *bitcell* is not the limitation. A split-WL cell read on both wordlines of one row is an ordinary differential read, and re-processing the stored split-cell waveforms reproduces the differential timing exactly [M].
   - What is inherent is *simultaneous dual-operand access on one bitline pair*. Each operand then owns only one line, so it must be sensed single-ended.

5. **Share of the disadvantage from independent single-ended sensing:**
   - about **2×** of the 3.6× row-capacity ratio;
   - **2×** of the 2.5× margin ratio.

   That is roughly 55–60 % of the effect on a logarithmic scale [A/CF].

6. **Share from the current implementation:**
   - **Reference placement:** about 1.3–1.65× in rows [CF] and 1.52× in margin [M].
   - **Single-ended sensing even for single-operand commands, and a single 26-tick development window for all commands:** the entire 0.75 ns single-operand latency penalty, and therefore all of the 7–13 % feedback-chain loss [M].
   - **Kickback asymmetry:** about 140 mV of margin during regeneration [M].

7. **Density, energy and area at equal capacity** (16 kb per 64 columns) [A from M]. "Area" below is the ratio of I+ to B2.

   | I+ option | Bit density vs B2 | Energy | Latency | EDP | Area |
   |---|---|---|---|---|---|
   | 1 × 256, extended development | 0.93× | 0.91 | 0.83 | 0.76 | 1.07× |
   | 2 × 128 | 0.64–0.68× | 0.75 | 0.74 | 0.55 | 1.5–1.6× |
   | 4 × 64 | 0.39–0.44× | 0.68 | 0.74 | 0.50 | 2.3–2.6× |

8. **Does the energy advantage survive equal capacity?**
   - **In active energy, yes**, in every configuration analysed: 9–32 %. It shrinks to 9 % for a single deep bitline.
   - It **disappears only if each idle bank's standby power exceeds about 450 µW (4 × 64) or about 1 mW (2 × 128)**.
   - The only measured bound is an upper bound of ≤ 200 µW for a whole 16 × 64 I+ macro at TT, and it is not a quiescent measurement.
   - Hot-corner leakage of the larger banks is **not measured**.
   - The price of banking is mainly **area (1.5–2.6×)**, not energy.

9. **Literature (§6):**
   - Single-ended SRAM read ports have the same row-scaling problem and solve it with hierarchical, short local bitlines plus local sensing (the conventional 8T practice described by Kulkarni et al. [Lit-Si]).
   - Alternatively, pseudo-differential small-signal sensing against a *tracking* reference reaches 256 bits per bitline (Kulkarni et al., JSSC 2017 [Lit-Si]).
   - D6CIM, which uses exactly a split-WL 6T, uses 16-cell local bitlines with global switches [Lit-Si].
   - Replica / tracking references, sense-amplifier redundancy and kickback-reduction techniques address the remaining terms.

10. **Evidence still needed before choosing a solution (§9):**
    - bitline-to-bitline coupling, the largest unknown for single-ended sensing;
    - a circuit-level (not counterfactual) check of a higher or tracking reference, including kickback onto Vref;
    - the real B2 column rather than the split-cell differential emulation;
    - hot-corner standby power of a bank;
    - SA offset at the slow corner. This is Monte Carlo, so it is deferred.

---

## 1. Verification of the stated disadvantages

| Claim | Verified value | Conditions and definition | Status |
|---|---|---|---|
| B2 has ≈ 2.5× the sense margin | **944 vs 370 mV at SS (2.55×); 1261 vs 413 mV at TT (3.05×)** | 16 × 64 complete arrays, random data (seed 7), SS 1.08 V −40 °C / TT 1.2 V 27 °C. Margin is taken at the SAE 50 % crossing. **The definitions differ:** I+ uses min(\|BL − Vref_local\|, \|BLB − Vref_local\|) and B2 uses \|BL − BLB\| (`macro21.evaluate`). Each is the signal at its own SA input, so the comparison is legitimate as SA overdrive, but it is not a signal-development comparison. | **Confirmed** [M]. The TT ratio is larger than the quoted 2.5×. |
| B2 supports ≈ 4× more rows | At the I+ window (1.10 ns from the WL-driver input, SS): **139 vs 500 rows (3.6×)** interpolated; **128 vs 256** at powers of two with 0 ps slack; **64 vs 256** with ≥ 100 ps slack. TT: 306 vs ≈ 1135 (extrapolated). At B2's own shorter window (0.50 ns, SS): 27 vs 134 rows. | One column, 64-column wordlines; t149 = time to a held 149 mV guard. **"B2" here is a same-row differential read of the split cell**, not the conv21 column (each access gate has its own WL driver). The window is held equal, so B2 would need +4 ticks at 256 rows. | **Qualified** [M/A]. "4×" holds only with the 100 ps slack criterion; the continuous ratio is 3.6–3.7×. |
| B2 is 7–13 % faster on feedback-heavy workloads | chain_long 1.11, parity16 1.13, bitmap_filter8 1.07 (strategy B, SS and TT); 1.09–1.16 under strategy C | Measured per-command costs × model command streams, 42 workloads, 64 columns | **Confirmed** [A from M]. The cause is exact and simple: I+ READ / OPR take 4.00 ns against B2's 3.25 ns, and the **0.75 ns difference equals (26 − 14) development ticks + (28 − 25) SA ticks** [M]. |
| I+ computes after independent operand sensing | Each SA compares one line against Vref; the LUT / carry logic acts on the two SA outputs | `col_i21fb`: XSA1 (BL vs Vref), XSA2 (BLB vs Vref) | Confirmed (netlist) |
| I+ needs extra distributed peripherals | 219 vs 224 transistors per column unit. I+ has 2 SAs + LUT; B2 has 1 SA + OPA register. **I+ needs two wordlines (and drivers) per row** | `transistor_counts.txt` | **Mostly not confirmed** at the column level (nearly equal). It does apply at the row level: 8 vs 4 wordline-driver transistors per row. |
| 17 % energy advantage | I+ / B2 energy geomean **0.830** (SS) / 0.831 (TT) | 16 rows × 64 columns for **both**; equal rows, not equal capacity | Confirmed as stated; the equal-capacity question is answered in §5 |

---

## 2. Signal path from wordline to capture

Both designs use **the same transistors**:

| Element | Shared value |
|---|---|
| Cell | PD 0.30 / PU 0.15 / AX 0.15 µm, L = 0.13 µm |
| Precharge | same precharge and equaliser |
| Sense amplifier | same StrongARM SA (`sense_amp`, input pair 1.0 µm) |
| Bitline model | same: 0.18 fF and 0.53 Ω per row, to ground only |
| Wordline | same level (VDD) and the same driver |

The cell read current and the bitline capacitance are therefore identical. Only *what each SA compares* differs.

| Step | I+ (dual operand) | B2 (one operand per command) | Measured consequence |
|---|---|---|---|
| 1. Precharge release | pchb rises; the PMOS gate–drain overlap couples into both lines | same | Bitline **overshoot** at SAE: +55 mV at SS and +62 mV at TT above VDD at 16 rows, falling to ≈ 0 at 512 rows (coupling charge divided by C_BL) [M]. Common-mode for B2; for I+ it **adds** to the high-side margin and to the swing the low side must develop. |
| 2. WL activation | WL_L of row a and WL_R of row b; each line is discharged by a *different* cell | one WL; one cell discharges BL or BLB | Same current per discharging line. The t149 intercepts are 0.34 ns (SE) and 0.28 ns (diff) at SS, so wordline rise is not the difference [A]. |
| 3. Development | each line must cross Vref − 149 mV (if its bit is 0) or stay above Vref + 149 mV (if 1) | \|BL − BLB\| must reach 149 mV | Required swing **0.48 V vs 0.149 V** at SS (3.2×) [A] |
| 4. Unselected-cell leakage | lowers the expected-high line | lowers whichever line is held | FF 125 °C, worst-case background: 0.11 µA (16 rows) to 0.81 µA (512 rows), against a 53 µA read current (1.5 %). Below resolution at TT / SS [M]. |
| 5. SAE / regeneration | SA input pair: bitline (~10 fF) against the Vref node (distributed, with a 2 × 2 µm NMOS decap) | bitline against bitline (equal C) | The high line is kicked by ~150 mV in **both**. Effect on the SA's differential input: **I+ −130 to −141 mV**, **B2 ≈ 0** at SS (the low line, at 0.19 V, is kicked equally). At TT, B2's low line is already at 0 V, so B2 loses ~160 mV of its 1261 mV [M]. |
| 6. Capture | two decisions → LUT / carry → RES | one decision → OPA, then the second operand | Single-operand commands still use the 26-tick window and single-ended sensing in I+ (READ even turns on *both* WLs of the row, yet senses each line against Vref) |

![Bitline development](fig/v22_bitline_vs_time.svg)

*Figure 1.* SS bitline waveforms from the stored row study [M].
- Solid lines: the discharging line. Dotted lines: the held line.
- To clear the guard band around Vref (grey), a single-ended line must fall ≈ 0.48 V.
- A differential read needs only the drop to the dashed line (149 mV).
- At 256 rows, the I+ discharging line has not crossed Vref − 149 mV within the I+ window.

---

## 3. Root cause of the sensing-margin gap (16 rows, complete arrays)

**Values at SAE, worst over 64 columns and all sense commands** [M]:

| SS 1.08 V −40 °C | I+ | B2 |
|---|---|---|
| Held (high) line at SAE | 1.135–1.162 V (overshoot +55 mV) | 1.145 V |
| Discharged line at SAE | 0.006 V (fully discharged after 1.3 ns) | 0.181–0.201 V (0.70 ns of development) |
| Local Vref at SAE | 0.758–0.771 V (nominal 0.756; +2 to +15 mV) | – |
| High-side margin (BL_high − Vref) | **370 mV** (limiting) | – |
| Low-side margin (Vref − BL_low) | 752 mV | – |
| Differential \|BL − BLB\| | – | **944 mV** |
| SA input lost to kickback within 300 ps | −141 mV | 0 mV |
| Effective margin during regeneration | **229 mV** | **944 mV** (4.1×) |

**Factorisation (exact by construction)** [A from M]. Let S_I+ = 1.13 V be the swing seen by I+ (lowest high line minus highest low line), and S_B2 = 0.944 V.

```
944 / 370 = (S_B2 / S_I+)          x 2                         x (S_I+/2) / 370
          =  0.84                  x 2.00                      x 1.52      = 2.55
             I+ develops longer    single-ended halving        reference not centred
             (timing, helps I+)    (fundamental)               (implementation)
TT:          1.00                  x 2.00                      x 1.53      = 3.05
```

**What this means:**
- **At 16 rows the margin is not limited by signal development.** Both designs fully develop their bitlines before SAE; I+'s 26-tick window is far longer than 16 rows need (t149 = 0.44 ns at SS).
- The 370 mV is fixed by geometry: VDD_BL + overshoot − 0.70 × VDD.
- **The fundamental part is 2×.** A single-ended comparator against one reference has two decision boundaries to protect, the 0 side and the 1 side. With a centred reference each side gets at most half the swing. A differential pair puts the whole swing across the SA.
- **1.52× is a choice.** Vref = 0.70 × VDD was carried over from V2, where it was centred in the decision window of a different representative array (`docs/v2_architecture.md` §4). In the I+ array at 16 rows the centre of [0.006, 1.135] V is ≈ 0.57 V.
  - A centred reference would give ≈ 565 mV per side at SS.
  - But the row-scaling analysis (§4) wants Vref *higher*, not lower. The 16-row margin and the row capacity **pull the reference in opposite directions**, and 0.70 × VDD is optimal for neither.
- **The kickback term is single-ended-specific but not fundamental.** It comes from the impedance mismatch between the two SA inputs, and is the classic comparator kickback problem (Figueiredo & Vital, 2006 [Lit-Sim]). It can be reduced by isolating the input, matching the reference-node impedance to the bitline (a dummy-bitline reference) or neutralisation. In B2 the matched inputs cancel it.
- **Overshoot inflates the I+ high margin at small N.** About 55 of the 370 mV is capacitive overshoot that vanishes as C_BL grows, so the 16-row margin overstates the high-side margin of a deeper array.

![Margin and kickback](fig/v22_margin_decomposition.svg)

*Figure 2.* Worst SA input at SAE, and the minimum within 300 ps after SAE, in the 16 × 64 SS arrays [M].

**SA offset context.** The V1 Monte Carlo of the same StrongARM gives σ = 34 mV (TT, 100 samples, 2 unresolved), so 3σ ≈ 102 mV [M, V1].
- Both 16-row margins exceed it.
- I+'s post-kickback 229 mV has ≈ 1.5× the guard; B2 has ≈ 6×.
- The 149 mV guard is a deterministic stand-in (offset + Vref error), not a statistical result. **I+ alone carries the Vref error terms:** generation tolerance, distribution IR drop, coupling and the shared-node kickback. B2 has none of these.

---

## 4. Root cause of the row-scaling gap

### 4.1 Analytical model, checked against the data

The bitline capacitance is

$$C_{BL}(N) = C_{periph} + N\,c_{row},\qquad c_{row} = c_{wire} + c_{junction}.$$

With a near-constant cell current while V_BL > V_DSAT (velocity-saturated access / pull-down stack):

$$t_{149}(N) \approx t_0 + \frac{\Delta V_{req}\,C_{BL}(N)}{I_{read}},\qquad \Delta V_{req}^{SE} = V_{BL0} - (V_{ref} - g),\quad \Delta V_{req}^{diff} = g.$$

For large N the slope ratio must equal the swing ratio, because I_read and c_row are common to both designs:

| | SS | TT |
|---|---|---|
| Slope, single-ended (N = 128–256 / 128–512) | 5.47 ps per row | 3.20 ps per row |
| Slope, differential | 1.64 ps per row | 0.91 ps per row |
| **Slope ratio** [M] | **3.33** | **3.52** |
| **Required-swing ratio** ΔV_SE / g [A] | **3.22** (0.480 / 0.149 V) | **3.47** (0.517 / 0.149 V) |

**Independent check of c_row / I_read.** The discharge-rate regression (§4.3) gives 10.6 ps/V per row. This agrees with the differential t149 slope (1.64 / 0.149 = 11.0) and the single-ended slope (5.47 / 0.480 = 11.4) [A]. The model is quantitatively consistent: **the row gap is the required-swing gap.**

### 4.2 Same cell, same current: the differential advantage is only *what is compared*

Taking the stored single-ended waveforms and comparing the held line with the discharging line of the *same* access (H − L ≥ 149 mV) reproduces the separately simulated differential t149 **exactly at all 12 points** (SS: 0.30 / 0.33 / 0.38 / 0.49 / 0.70 / 1.12 ns) [M].
- The split-WL cell, its current, its bitline and its disturbance are therefore *not* the cause.
- Read disturbance is also **identical** for single-ended and differential access: 0.108–0.119 V at SS and 0.143–0.161 V at TT, for 16–512 rows [M].

### 4.3 Extracted quantities

| Quantity | Value | Basis |
|---|---|---|
| C_BL at 16 rows (incl. column unit) | **≈ 9.8 fF** | [E] from the B2 LOADA precharge-rail energy (11.05 fJ per column at SS, one line restored from 0.19 V, plus the 0.15 V kickback on the other) |
| C_periph | ≈ 29 row-equivalents ≈ 6.4 fF (SS fit; 38 at TT, 52 at FF) | [E] intercept / slope of 1/rate against N; corner spread shows that the constant-current model is approximate (±30 %) |
| c_row | **≈ 0.22 fF** (0.18 wire model + ≈ 0.04 device) | [E]. The device part is small and uncertain. **Extracted wire C (FasterCap, dense min-pitch) is 0.26 fF/µm × 1.07 µm IHP row pitch ≈ 0.28 fF wire alone, about 1.5× the model** [M-PEX] |
| I_read (average over the first 0.1 V) | **≈ 20 µA SS, 37 µA TT, 53 µA FF** | [E] c_row / slope |
| Total leakage onto the held line, FF 125 °C | 0.11 → 0.81 µA (16 → 512 rows); ≈ 1.6 nA per unselected cell | [M] droop × C_BL [E] |
| I_read / I_leak,total at 512 rows (FF) | ≈ 65 | [A] |
| Worst disturbance, FF / SS, 512 rows | 0.224 / 0.119 V (limit 0.30 V) | [M] |
| WL energy per access | constant in N: 131.8 fJ (SS), 204.6 fJ (FF) | [M] (64-column WL) |

**The extracted wire capacitance raises c_row by about 30–50 % for both architectures.**
- Absolute row limits fall by the same factor.
- The I+ / B2 ratio is unchanged.
- The extracted wire C is **84–85 % coupling to the adjacent lines**, and the schematic model has none. Its consequences are in §4.6.

### 4.4 Plots

![Margin vs rows](fig/v22_margin_vs_rows.svg)

*Figure 3.* Worst SA input at the I+ sensing instant (SS, 1.10 ns), against rows [M].
- The single-ended signal falls below the 149 mV guard between 128 and 256 rows, and turns negative at 256.
- The differential signal reaches the guard only at 512.

![Development time vs rows](fig/v22_tdev_vs_rows.svg)

*Figure 4.* Time to the 149 mV guard [M]. Also shown: the counterfactual single-ended curve with Vref = 0.86 × VDD [CF], the highest reference that keeps the high-side guard at every corner up to 512 rows (§4.5).

![Leakage vs rows](fig/v22_leakage_vs_rows.svg)

*Figure 5.* Leakage onto the held bitline at FF 125 °C with every unselected cell leaking, compared with the cell read current [M/E]. At TT and SS the droop is below the 10 µV resolution of the stored data.

![Read energy vs rows](fig/v22_energy_vs_rows.svg)

*Figure 6.* Bitline energy per two-operand access per column when each architecture develops only the swing it needs [A, model with C_BL from §4.3].
- I+: one expected discharging line, 0.48 V swing.
- B2: two sense commands × one line, 0.149 V swing.
- B2's lower required swing outweighs its two accesses. As built (fixed windows, 16 rows), both develop full swing, and the measured precharge energies are I+ 738 fJ per OP2 against B2 707 + 738 fJ per LOADA + OPB (64 columns, SS).

![Disturbance vs rows](fig/v22_disturb_vs_rows.svg)

*Figure 7.* Worst storage-node disturbance of the accessed cell [M]. Nearly flat in N, identical for single-ended and differential access, and below the 0.30 V limit at FF.

### 4.5 The first mechanism that fails as rows increase

| Mechanism | Margin at 512 rows (worst corner) | Fails first? |
|---|---|---|
| **Development time** (C_BL·ΔV_req / I_read against the window) | fails at **≈ 139 rows** (SS, I+ window); 306 at TT | **Yes. The only failing mechanism ≤ 512 rows** |
| High-side leakage droop | 0.02 V droop (FF) against a 0.23 V high-side allowance at Vref 0.70 | no |
| Read disturbance | 0.224 V against a 0.30 V limit (FF), flat in N | no |
| Overshoot / charge redistribution | vanishes with N (it helps at small N) | no |
| Wordline | 64-column WL, unchanged by N | no (it is a *column*-scaling issue) |

**Is the 4× fundamental? No.** The row gap is set by ΔV_req, and ΔV_req has a fundamental part and a chosen part:

- **Minimum possible single-ended swing:** at least 2g plus droop plus Vref error, i.e. two guards around a reference. The differential minimum is g. That gives a **fundamental factor of about 2** at equal guard.
- **Swing as built:** VDD_BL − 0.70 × VDD + g ≈ 3.2g, because the reference sits 0.33 V below the precharged line rather than one guard below it.

**Counterfactual Vref sweep on the stored waveforms** [CF]:

| Vref (× VDD) | I+ rows at the 1.10 ns SS window | Gain over 0.70 | Gap to differential (500) |
|---|---|---|---|
| 0.70 (as built) | 139 | 1.00× | 3.6× |
| 0.80 | ≈ 186 | 1.34× | 2.7× |
| 0.86 (largest value keeping the high-side guard at all corners up to 512 rows) | 230 | 1.65× | 2.2× |

At TT, Vref 0.87 gives 533 rows against 306.

- The high-side ceiling is 0.92 × VDD at 16 rows and 0.865 × VDD at 512 rows: the held line minus 149 mV, worst over TT, SS and FF over the full 3 ns.
- **Vref 0.86 leaves zero allowance** for Vref generation error, distribution IR drop, kickback onto Vref and line coupling. A realistic value is lower, so the recoverable factor from reference placement is **≈ 1.3–1.65×**.
- The **remaining ≈ 2.2×** is the fundamental single-ended cost plus the high-side ceiling.

### 4.6 A risk the present data cannot quantify: bitline-to-bitline coupling

Extraction shows the bitline wire capacitance is 84–85 % coupling to its neighbours. The schematic models contain none of it. Single-ended and differential sensing respond differently:

- **I+ (single-ended).** When a neighbour (the BLB of the same column, or the adjacent column's line) discharges by ΔV_agg, the held line drops by about k·ΔV_agg, where k = C_c / C_BL. This comes straight out of the high-side margin against a fixed Vref. At 16 rows the aggressor swings ≈ 1.1 V.

  | k (illustrative [E], not measured) | High-side margin left from 370 mV |
  |---|---|
  | 0.15 | ≈ 205 mV |
  | 0.25 | ≈ 95 mV, below the guard |

- **B2 (differential).** The same coupling reduces a ≈ 944 mV differential signal by the same k·ΔV. It keeps a much larger absolute margin and is less exposed.

This is classified as **insufficient evidence**, and is the first proposed experiment (§9).

---

## 5. Architectural consequences at equal usable capacity

**Basis** [A from M]: 256 rows × 64 columns = 16 kb per 64-lane block, at SS.

**Re-priced quantities** (the 42 workloads use the same `bench21` streams and the measured per-command costs):

- **Sense commands:**
  - development extended by ⌈(t149 − window) / 50 ps⌉ ticks;
  - precharge-rail energy scaled by C_BL(N)·ΔV(N, window) / (C_BL(16)·ΔV(16)), with ΔV read from the measured SS waveforms at each architecture's window;
  - predecoder / row-gate energy scaled by log₂N / 4 [E].
- **Writes / writebacks:** write-driver and precharge energy scaled by C_BL(N) / C_BL(16).
- **Local transfers:** unchanged.

**Area** [E, as in `strategy21`]: banks × 64 × (column transistors × 2.5–4.0 µm² + N × (cell + wordline-driver share)).
- Cell area: 3.007 µm² (IHP bitcell 2.81 × 1.07 µm); × 1.1 for the split cell [E].
- Wordline drivers: 4 transistors per wordline; the split cell has 2 wordlines per row.

**Not included** [E, would favour B2]:
- inter-bank routing;
- bank select;
- the larger physical span of the control tree (control distribution is a third of command energy, `physical_organization_study.md`).

**Results** (guard 0 ps; the 100 ps guard variant is in the JSON and changes ratios by ≤ 0.02):

| Configuration | Extra development ticks | C_BL (fF) | Bits per µm² | Area vs B2 | Energy I+/B2 | Latency I+/B2 | EDP I+/B2 | B2 faster on |
|---|---|---|---|---|---|---|---|---|
| B2 1 × 256 (reference) | +4 (window 0.70 ns) | 61.8 | 0.148–0.187 | 1 | – | – | – | – |
| I+ 1 × 256 (deep bitline) | +13 (window 1.75 ns) | 61.8 | 0.138–0.174 | 1.07× | **0.91** | 0.83 | 0.76 | chain_long, chain_short, parity16, bitmap_filter8 |
| I+ 2 × 128 | 0 (t149 1.04 ns, 60 ps slack) | 34.1 | 0.094–0.127 | 1.48–1.58× | **0.75** | 0.74 | 0.55 | chain_long, parity16, bitmap_filter8 |
| I+ 4 × 64 | 0 | 20.2 | 0.057–0.082 | 2.28–2.59× | **0.68** | 0.74 | 0.50 | chain_long, parity16, bitmap_filter8 |
| *Reference: both at 16 rows (as measured)* | – | 9.8 | 0.017–0.026 | ≈ 1 | 0.83 | 0.78 | 0.65 | 3 chains |

**Findings:**

1. **Storage density.** Equal-capacity density is decided by the organization I+ uses:
   - 0.93× (deep bitline);
   - 0.64–0.68× (2 × 128);
   - 0.39–0.44× (4 × 64).

   The previously quoted "B2 ≈ 2.3–2.6× density" is the 4 × 64 case.
2. **Banks and replication.**
   - At equal capacity, I+ needs 2× (2 × 128) or 4× (4 × 64) the column units: SAs, LUT, carry, latches and write path. Each column unit is 219 transistors, ≈ 90 % of the column area at 16 rows.
   - The split cell also doubles the wordline drivers per row.
3. **Active energy survives in every configuration** analysed:
   - It shrinks to **9 %** for one deep bitline, because development must swing 0.48 V on 62 fF.
   - It *grows* for the banked options, because B2's single 256-row bitline pays its own longer bitline while each I+ bank stays short.
4. **Leakage energy is the open term.**
   - With one active bank per command (equal SIMD width), the idle banks add standby energy.
   - The I+ energy advantage disappears only above **≈ 450 µW per idle bank (4 × 64)** or **≈ 1.0 mW (2 × 128)** [A].
   - The only measured value is an *upper bound* of ≤ 200 µW for a whole 16 × 64 I+ macro (quietest 1 ns, TT; `contract_k.json`). It is not quiescent leakage, and the hot corner is not measured. **Insufficient evidence**; see experiment E4.
5. **Useful throughput per unit area** [A]:

   | I+ option | Throughput per area vs B2, one active bank | All banks active |
   |---|---|---|
   | 1 × 256 | ≈ 1.13× | – |
   | 2 × 128 | ≈ 0.88× | ≈ 1.8× |
   | 4 × 64 | ≈ 0.56× | ≈ 2.2× |

   With all banks active, power is also 2× or 4×. **Capacity-bound workloads favour B2; compute-bound workloads with all banks active favour banked I+.**
6. **The feedback-chain penalty persists in every configuration**, and grows with the deep-bitline option (+13 vs +4 ticks). It is caused entirely by the single-operand development window (§1).

---

## 6. Literature: techniques that address these specific problems

**Verification level:**
- **[Ab]:** title, venue and abstract verified, by web search this session or recorded in `docs/research/scalable_cim_literature.md` / `docs/v2_research.md`.
- **[FT]:** full text read (recorded in the repository).
- No result below is quoted beyond its verified level.

| Technique (reference) | Physical problem addressed | How it works | Does I+ have the problem? | Could it address our limitation? | Trade-offs |
|---|---|---|---|---|---|
| **Read-decoupled 8T** (L. Chang et al., "An 8T-SRAM for Variability Tolerance and Low-Voltage Operation in High-Performance Caches", IEEE JSSC 43(4):956–963, 2008, doi:10.1109/JSSC.2007.917509) [Ab, Lit-Si: 32 kb, 65 nm PD-SOI, 5.3 GHz at 1.2 V, 295 MHz at 0.41 V] | 6T read disturb and stability at low voltage | separate read stack (2 transistors) on a single-ended read bitline; the storage node only drives a gate | Read disturb: **no** (flat, ≤ 0.22 V, identical to differential). Single-ended read: **yes, the same one** | Not for margin: it *is* single-ended and so shares I+'s swing problem | +2 transistors per cell; single-ended read bitline needs hierarchy or small-signal schemes (next rows) |
| **Hierarchical / short local bitlines with local sensing** (the conventional high-performance 1R1W 8T practice, as described by Kulkarni et al. below) | Large-signal single-ended read on long bitlines is slow | short local read bitlines and a local large-signal stage, then a global bitline | **Yes.** It is exactly the I+ row limit | Yes, in principle: keeps ΔV_req·C_BL small | Kulkarni et al. state that the frequent local sensing circuits **degrade bit density**, the same trade-off as I+ banking |
| **Pseudo-differential small-signal sensing of a single-ended bitline** (J. P. Kulkarni et al., "5.6 Mb/mm² 1R1W 8T SRAM Arrays Operating Down to 560 mV", IEEE JSSC 52(1):229–239, 2017; ISSCC 2016 paper 17.2) [Ab, Lit-Si, 14 nm] | Single-ended bitline needs large swing → low bits per bitline | an *unselected bitline precharged to VCC* serves as the reference; an asymmetric (upsized read side) SA and charge-shared bitlines; **256 bits per bitline** | **Yes.** The I+ reference is a fixed external voltage, not a tracking line | Yes, theoretically. A dummy-line reference tracks precharge, overshoot and coupling common-mode and matches the SA input impedance, addressing the overshoot and kickback asymmetries (§3). The asymmetric SA sets the effective threshold near the precharge level, which is the direction of the [CF] Vref result | Circuit details beyond the abstract not verified; requires a reference line per SA pair; offset becomes the limit |
| **Replica bitline timing** (Amrutur & Horowitz, "A Replica Technique for Wordline and Sense Control in Low-Power SRAMs", IEEE JSSC 33(8), 1998) [Ab] | Fixed-delay SAE does not track PVT; over-development wastes time and energy | a replica column of cells generates SAE when a known swing has developed | **Yes.** I+ uses one fixed 26-tick window at every corner and for every command type | Partly. It tracks development time; it does not reduce ΔV_req | Replica column area; replica mismatch |
| **Array partitioning / SA mismatch scaling** (Amrutur & Horowitz, "Speed and Power Scaling of SRAM's", IEEE JSSC 35(2):175–185, 2000, doi:10.1109/4.823443) [Ab] | Organization (rows per bitline, banks) against delay, power and area; SA threshold mismatch does not scale | analytical models of delay, power and area | Yes (rows per column unit) | Provides the method used in §5, not a fix | Abstract states that SA offset dominates delay at advanced nodes. For I+, offset plus Vref error is the guard |
| **SA offset by redundancy** (N. Verma & A. P. Chandrakasan, "A 256 kb 65 nm 8T Subthreshold SRAM Employing Sense-Amplifier Redundancy", IEEE JSSC 43(1):141–149, 2008) [Ab, Lit-Si] | SA offset limits single-ended 8T read | redundant SAs, selecting a working one; abstract reports 5× fewer read errors than upsizing | Yes (I+ guard = offset + Vref error) | Could lower the guard g, which shrinks ΔV_req for both architectures | Extra SAs and calibration |
| **Kickback reduction in latched comparators** (P. M. Figueiredo & J. C. Vital, IEEE TCAS-II 53(7):541–545, 2006, doi:10.1109/TCSII.2006.875308) [Ab, Lit-Sim, 0.18 µm HSPICE] | Latch regeneration kicks charge back onto the inputs | input isolation / neutralisation / sizing techniques | **Yes, measured:** −141 mV at the I+ SA input, ≈ 0 for B2 at SS | Yes, for the post-SAE term | Delay / energy of extra devices |
| **Split-wordline 6T with 16-cell local bitlines** (Oh, Lin, Seok, "D6CIM", ESSCIRC 2023; TCAS-I journal version) [FT, Lit-Si 28 nm + Lit-Sim MC of upset margin] | Dual-operand access on a 6T array | WL1 / WL2 for left / right access, alternated per row; **16 cells per local bitline pair, global bitlines through switches**; no precharge, low swing; single-ended NOR readout with HVT/LVT-skewed devices | **Yes. It is our cell topology**, and D6CIM avoids long bitlines entirely | Shows that the split-WL single-ended limit is handled in silicon by **hierarchy**, not by a better SA | Area of local switches and logic per 16 rows; read-upset argued acceptable because local bitlines are short (authors' MC) |
| **Dual-WL single-ended bitline logic** (Jeloka et al., push-rule 6T, IEEE JSSC 51(4), 2016 [Ab, Lit-Si 28 nm]); **bit-serial compute SRAM** (J. Wang et al., IEEE JSSC 55(1):76–86, 2020 [FT, Lit-Si 28 nm]) | Two-row logic on bitlines | two WLs on, wired-AND / NOR on BL / BLB, single-ended sensing | Related (I+ is one cell per line, not two) | Shows that single-ended bitline logic is standard in CIM; these designs keep bitlines short or sensing reference-based | Two-cell contention and disturb (not an I+ problem) |
| **Peripheral sharing / bitline-compute caches** (Compute Caches, HPCA 2017; Neural Cache, ISCA 2018) [Ab] | Compute periphery cost per sub-array | compute in existing cache sub-arrays, peripherals shared across bitlines and sub-arrays | Yes (I+ banking replicates column units) | An architectural lever against the 2–4× replication of §5 | Operand locality constraints; abstract-level only |
| **6T multi-functional in-memory inference** (M. Kang, S. K. Gonugondla, A. Patil, N. R. Shanbhag, IEEE JSSC 53(2):642–655, 2018, doi:10.1109/JSSC.2017.2782087) [Ab, Lit-Si 65 nm] | Analog bitline compute in a standard 6T array | multi-row analog discharge, low-SNR processing pitch-matched to the array | Not directly (analog) | No: a different signal regime | Analog accuracy |

**What the literature says about our questions:**
1. The single-ended long-bitline problem is **well known**. The silicon answers are hierarchy (short local bitlines with local sensing or local switches, as in D6CIM and conventional 8T), or small-signal sensing against a **tracking** reference with an asymmetric SA (Kulkarni et al.).
2. Neither answer relies on a fixed external Vref at 0.70 × VDD.
3. Every hierarchical answer pays in density, which matches our banked-I+ results.

---

## 7. Classification of every identified disadvantage

| # | Disadvantage / mechanism | Category | Unavoidable? | Recoverable by engineering? |
|---|---|---|---|---|
| 1 | Single-ended comparison gets ≤ ½ the swing; ≥ 2 guards around a reference (≈ 2× in margin and rows) | **Fundamental limitation of the sensing method**, as forced by simultaneous dual-operand access on one bitline pair | Yes, for simultaneous dual-operand reads on one pair | Only by changing the access (sequential differential reads, or more lines per column), which is an architectural change |
| 2 | Vref at 0.70 × VDD: off-centre at 16 rows (1.52× margin) and far below the precharge level for deep bitlines (1.3–1.65× rows) | **Circuit implementation / timing configuration** (reference inherited from V2) | No | Yes, partly ([CF]); bounded by the high-side ceiling and real Vref error |
| 3 | Kickback asymmetry between the bitline and the Vref node (−141 mV) | **Circuit implementation** (single-ended SA input impedance mismatch) | No | Yes (kickback reduction, matched / dummy reference) |
| 4 | Bitline overshoot (+55–62 mV at 16 rows) not common-mode for single-ended | **Fundamental to fixed-reference single-ended sensing**; the magnitude is set by circuit sizing | The effect is; the sign helps the high side at 16 rows | Yes, with a tracking reference |
| 5 | Single-operand commands sensed single-ended in a 26-tick window → 0.75 ns longer → B2 7–13 % faster on feedback chains | **Architectural + timing configuration.** The split cell can do a differential read (READ already turns on both WLs) | No | Yes in principle (differential sensing mode for single-operand commands; per-command windows). Cost: an extra or reconfigurable SA |
| 6 | Row capacity: development-time limit at ≈ 139 rows (SS, I+ window) | Consequence of 1 + 2 (≈ 2.2× fundamental, ≈ 1.3–1.65× reference) | Partly | Partly (reference, hierarchy, tracking-reference sensing) |
| 7 | Equal-capacity area: 1.5–2.6× (banked) or +16 % latency (deep) | **Architectural limitation** (column units replicate with banks) | Depends on 6 | Partly (peripheral sharing, hierarchy with local switches) |
| 8 | Two wordlines and drivers per row | **Fundamental to the split-WL bitcell topology** | Yes | No (only layout efficiency) |
| 9 | Split-cell area (× 1.1 assumed) | **Physical layout limitation; insufficient evidence** (no layout) | Unknown | Unknown until the column-unit / cell layout exists |
| 10 | Bitline-to-bitline coupling eroding the single-ended high side | **Physical layout limitation; insufficient experimental evidence** (models lack coupling) | Unknown | Shielding / twisting / tracking reference (if it is significant) |
| 11 | Vref generation / distribution error and noise (only I+ has them) | **Circuit implementation; insufficient evidence** (ideal pin source; measured local offset +2 to +15 mV, −46 mV during SAE) | No | Yes (local replica references) |
| 12 | Hot-corner standby power of replicated banks | **Insufficient experimental evidence** | – | – |
| 13 | SA offset statistics at the slow corner | **Insufficient evidence** (Monte Carlo deferred by instruction) | – | – |
| – | Access-transistor strength, cell ratio, bitline C, precharge level, WL drive, read disturb, leakage | **Not differentiating** (identical or measured small) | – | Access width 0.15 vs foundry 0.30 µm limits *both* designs' absolute row count equally |

---

## 8. Ranked root causes

| Rank | Root cause | Evidence | Severity | Confidence |
|---|---|---|---|---|
| 1 | **Single-ended sensing forced by simultaneous dual-operand access on one bitline pair**: half the swing per comparison, two guards around a reference | Exact factor 2 in the margin factorisation [M/A]. The differential emulation of the same waveforms reproduces the differential timing exactly [M]. ≈ 2.2× of the 3.6× row gap remains at the highest feasible Vref [CF] | **High.** Accounts for ≈ 55–60 % (log scale) of both gaps; unavoidable while two operands share one pair | **High** |
| 2 | **Reference placement at 0.70 × VDD** (inherited from V2, centred for a different array): large required swing for deep bitlines, off-centre at 16 rows | Slope ratio 3.33 = swing ratio 3.22 [M/A]; [CF] sweep 139 → 186–230 rows; 1.52× margin factor [M] | **High** for rows (1.3–1.65×), medium for 16-row margin (1.52×) | **High** for the mechanism; **medium** for the recoverable amount (counterfactual; Vref error and kickback onto Vref not simulated) |
| 3 | **One development window and single-ended sensing for every command, including single-operand ones** | 0.75 ns = 15 ticks exactly; the only cause of the 7–13 % feedback-chain loss [M] | **Medium** (workload-specific latency; grows to +13 ticks with deep bitlines) | **High** |
| 4 | **Kickback asymmetry** between the bitline and the Vref node at the single-ended SA | −130 to −141 mV (SS), −174 mV (TT) at the I+ SA input; ≈ 0 for B2 at SS [M] | **Medium**: post-SAE margin 229 mV (1.5× guard) against 944 mV | **High** (measured); impact on decision correctness bounded by the V2 eval-guard result (≥ 203 mV) |
| 5 | **Bitline-to-bitline coupling** absent from the models, acting against the single-ended high side | PEX: 84–85 % of wire C is coupling [M-PEX]; effect on I+ not simulated | **Potentially high** (illustrative k = 0.25 would erase the guard) | **Low** (insufficient evidence) |
| 6 | **Overshoot / precharge-release coupling** not common-mode for a fixed reference | +55 mV (SS) of the 370 mV at 16 rows; → 0 at 512 rows [M] | Low (it currently *helps* I+ at 16 rows; it overstates the deep-array margin) | High |
| 7 | **Bank replication at equal capacity** (column units × 2–4) | §5: area 1.5–2.6×; active energy still 0.68–0.75 [A from M] | **High for density / area**, low for active energy | Medium (area model is [E] until layout; leakage unmeasured) |
| 8 | **Vref generation / distribution error** (an I+-only guard component) | Local Vref +2 to +15 mV before SAE, −46 mV excursion during OP2 SAE (128 SAs on one net) [M]; ideal pin source | Medium (shrinks the usable Vref range, root cause 2) | Medium |

---

## 9. Evidence needed before selecting a solution: proposed minimal experiments (approval requested; none launched)

All proposals are **reduced, single-column** circuits built from the existing `splitcol.py` generator. They are not full arrays and not Monte Carlo. All are within the 14 GB machine's limits.

| ID | Hypothesis | Experiment | Resources | Information gained |
|---|---|---|---|---|
| **E1** (highest priority) | Line-to-line coupling (k = C_c / C_BL) erodes the I+ high-side margin by ≈ k·ΔV_aggressor, and B2 far less in relative terms | Row study at N = 16, 64, 128, 256. Add coupling capacitors BL↔BLB and BL↔neighbour-line per row from the extracted 0.26 fF/µm × 1.07 µm (84 % coupling split per the S5 structure), plus an aggressor neighbour column. Run I+ (split access) and differential, SS and FF, with aggressors switching against the victim | ≈ 4 N × 4 patterns × 2 modes × 2 corners ≈ 64 single-column runs; < 1 GB each; ≈ 1–2 h at nice 10 | Whether rank 5 is real, and its size; sets the usable Vref range and whether a tracking reference is necessary |
| **E2** | The counterfactual reference gain (139 → 186–230 rows) survives in circuit, including kickback onto a shared Vref and SA decision correctness | Same column with the SAs firing (V2 column unit), Vref ∈ {0.70, 0.80, 0.86} × VDD, N ∈ {128, 256}, TT / SS / FF. **An investigation of the mechanism, not a change of the architecture's reference** | ≈ 36 runs; < 1 GB; ≈ 1 h | Converts [CF] to [M] for root cause 2; measures how far the high-side ceiling really is |
| **E3** | The rows21 "differential" emulation (split cell, two drivers) represents the real B2 column (single WL, conv21 column unit) | conv21 column with explicit sram6t cells, N = 16–256, SS / TT, measuring t149 and disturbance | ≈ 20 runs; < 1 GB | Replaces the B2 side of the row comparison with its own circuit |
| **E4** | Standby power of an idle 64- or 128-row bank at FF 125 °C stays below the break-even (≈ 450 µW / ≈ 1 mW) | One column unit plus N cells held idle (precharged, no clocks), FF / TT, measuring all rails; scale by 64 columns | ≈ 6 runs; minutes | Settles whether the energy advantage survives banking (§5.4) |
| (deferred) | SA offset plus Vref error justify (or not) the 149 mV guard at SS | Mismatch Monte Carlo of the StrongARM with the I+ Vref-node impedance | Monte Carlo: **not requested now** (instruction 6 of the V2.1 decisions) | Replaces the deterministic guard; affects both architectures' required swing |

**Order:**
1. E1 and E3 first. They are cheap and decide whether ranks 1–2 alone describe the gap.
2. E2 next. It decides how much of rank 2 is recoverable.
3. E4 before any banking decision.

---

## 10. Reproduction and status

```bash
python3 scripts/v22/rootcause22.py        # ~1 min; no simulator needed
# outputs: results/v2.2/rootcause22.json, docs/research/fig/v22_*.svg
# optional raster previews: V22_PNG=<dir> python3 scripts/v22/rootcause22.py
```

**Validation gate:** the recomputed single-ended t149 equals `rows21.json` at all TT / SS points. The script exits if it does not.

**Not changed:** architecture, netlists, transistor sizes, references, timing parameters, PDK, V2.1 checkpoint and results.

**Status classes used in this document:**

| Class | Items |
|---|---|
| Measured [M] | margins and waveforms; kickback; slopes; disturbance; leakage droop; command times |
| Analytical [A] | factorisations; swing ratios; equal-capacity re-pricing |
| Estimates [E] | C_BL, c_row, I_read; area model; decoder scaling |
| Counterfactual [CF] | the Vref sweep |
| Unvalidated assumptions | B2 row behaviour via the split-cell differential emulation; the 1.1 split-cell area factor; the absence of bitline coupling; ideal Vref and supplies; the 149 mV deterministic guard |
