# Physical scaling model: control distribution, completion and rows

## Labels and data

| Label | Meaning |
|---|---|
| **[M-red]** | reduced transistor-level circuit (real `dff` clock pins, the array's tree generator; validated against the 16 × 64 array within 1 %) |
| **[M-arr]** | full array |
| **[M-char]** | primitive characterization |
| **[A]** | calibrated analytical model |
| **[X]** | extrapolation beyond the calibrated range |

Data:
- `results/v2.1/ctrl/scal21_*.json`, `model21.json`, `char21_*.json`;
- the row data from the V2 scalability audit (`docs/v2_scalability_audit.md` §2 and §3, single representative column with explicit cells).

## 1. Model

**Per-stage delay:**
- d = tp_k(h): linear interpolation of the **measured** FO-h table (sizes 1 / 2 / 4 / 8 ×, h = 1–16) of the driving inverter;
- plus 0.69 Σ R·C_downstream (Elmore) for the trunk and local wire segments;
- C_in, the `dff` clock pin (3.8 fF) and the RES load are measured (`char21`);
- wire per unit length: the array's schematic model (0.44 Ω/µm, 0.15 fF/µm, 2.4 µm pitch).

**Calibration:**
- one multiplicative factor per corner, fitted on the existing tree at 16–256 columns: κ = 0.816 (SS), 0.826 (TT);
- κ < 1 because the FO-h tables are measured with self-loaded input slews, slower than those inside the tree.

**Fit:**

| Columns | SS measured / model | TT measured / model |
|---|---|---|
| 16 | 229 / 251 ps (+9 %) | 152 / 164 ps (+7 %) |
| 32 | 254 / 259 ps | 168 / 169 ps |
| 64 | 301 / 297 ps | 199 / 194 ps |
| 128 | 392 / 377 ps | 256 / 248 ps |
| 256 | 569 / 542 ps (−5 %) | 369 / 362 ps |

The variant predictions (§3) were recorded **before** their reduced-circuit simulations (queue order), so those simulations test the model.

## 2. Decomposition of the existing tree (SS, analytical from the measured stages)

| Term (computed from the model's measured stage tables, calibrated) | 16 columns | 64 columns | 256 columns | Scaling |
|---|---|---|---|---|
| Global stage 1 (4× → 8×) | 54 | 54 | 54 | constant |
| **Global stage 2** (fixed 2.4 µm driving N / 16 local inputs + trunk C) | 32 | 78 | **310** | ∝ number of groups |
| Local stage 1 (4× → 8×) | 54 | 54 | 54 | constant |
| Local stage 2 (8× driving 16 clock pins + local wire) | 111 | 111 | 111 | constant (per group) |
| Wire Elmore (trunk + local) | 0.3 | 1.0 | 14.6 | ∝ N², small with the schematic wire model |
| **Tree total** (measured 229 / 301 / 569) | 251 | 297 | 543 | |
| Register clk → valid at the RES load (measured) | 430 | 430 | 430 | width-independent |

**Conclusion [A]:**
- Width-dependent delay is **capacitive fan-out on a fixed-size global driver**, not wire propagation.
- Wire RC becomes a first-order term only if the extracted R and C are well above the schematic model (§4).

## 3. Alternatives: model predictions and measurements (SS 1.08 V −40 °C, tree delay to the slowest leaf)

| Variant | 64 columns: model / **measured** | 128 | 256 | Pulse width at 256 (meas.) | Energy per pulse at 256 | Tree gate width at 256 |
|---|---|---|---|---|---|---|
| G0 existing (G = 16, global / local cbuf 2.4) | 297 / **301** | 377 / **392** | 542 / **569** | 426 ps | 1993 fJ | 184 µm |
| **G1 global driver sized by LE** (2 stages, final NMOS 3.1 / 4.5 / 6.4 µm; local unchanged) | 294 / **296** | 346 / **355** | 427 / **449** | **493 ps** | 2099 fJ (+5 %) | 196 µm |
| Equal-effort whole path (LE global + local; 4 global stages at 256) | – / **292** | – / **362** | – / **577** | 373 ps | 2921 fJ (+47 %) | 429 µm |
| G2 group 8 | 293 / **322** | 416 / **455** | 672 / **capture failure** (pulse collapse: 32 local loads on the fixed global driver) | – | – | – |
| G2 group 32 | 371 / **328** | 428 / **397** | 548 / **531** | 456 ps | 1668 fJ | 97 µm (local slew 333 ps) |
| G2+ extra hierarchy level (branch buffer per 4 groups) | 297 / **393** | 418 / **453** | 515 / **568** | 489 ps | 2287 fJ | 227 µm |
| G3 local pulse regeneration (NAND + 5-inverter delay per group) | – / **424** | – / **493** | – / **629** | local pulse ≈ 230 ps | 2417 fJ | 323 µm |

**Readings [M-red, model validated]:**
1. Up to 64 columns all valid variants are within ±10 ps, except the added-stage variants (hierarchy +92 ps, regeneration +123 ps). **At 64 columns the lever is the command contract, not the tree.**
2. **G1 is the only variant that improves wide arrays at low cost:** −37 ps at 128 and −120 ps (−21 %) at 256 columns; +5 % energy, +12 µm gate width. It also restores the pulse width at 256 columns (426 → 493 ps). The model predicted it within +5 %.
3. **Rejected, measured:**
   - equal-effort tapering of the whole path (adds stages, +47 % energy, no gain at 256);
   - an extra hierarchy level;
   - local pulse regeneration (adds a stage);
   - group 8 (fails at 256);
   - group 32: slightly faster at 256 but with a 333 ps local slew, which erodes the minimum-pulse-width margin.
4. **Model accuracy:**
   - existing / G1 / G32 within −12 … +10 % of measurement;
   - it under-predicts the hierarchy variant (+32 % error: the extra stage's input slew is not modelled);
   - it does not capture pulse collapse (G8 at 256).

**TT 1.2 V 27 °C, measured [M-red]** (tree delay to the slowest leaf, ps; 64 / 128 / 256 columns):

| Variant | Model | Measured | Error |
|---|---|---|---|
| G0 existing | 194 / 248 / 362 | **199 / 256 / 369** | +2 … +3 % |
| G1 (`gle_g16`) | 192 / 228 / 285 | **195 / 234 / 297** | +2 … +4 % |
| Equal-effort whole path | – | 192 / 237 / 353 | – |
| Group 8 | – | 209 / 293 / 461 | – |
| Group 32 | – | 220 / 264 / 349 | – |
| Extra hierarchy | – | 257 / 295 / 367 | – |
| Local regeneration | – | 274 / 317 / 402, **capture failure at every width** (≈ 230 ps local pulse, not diagnosed further: already rejected at SS) | – |

The TT ranking matches SS: G1 is the best at 256 columns (−72 ps, −20 %), and nothing beats the existing tree by more than 10 ps at 64 columns. The model's TT error (+2 … +4 %) is smaller than at SS.

## 4. Wire sensitivity (estimated physical interconnect)

Model, SS, existing tree:

| Wire R × / C × | 64 | 128 | 256 | 512 |
|---|---|---|---|---|
| 1 / 1 (schematic model) | 297 | 377 | 542 | 896 |
| 3 / 1.5 (coupling, vias) | 317 | 422 | 652 | 1198 |
| 10 / 2.5 (narrow upper-bound wires) | 365 | 540 | 986 | 2265 |

**Reduced-circuit checks, SS, existing tree [M-red]** (delay; minimum pulse width at the leaves):

| Wire R × / C × | 64 | 128 | 256 |
|---|---|---|---|
| 1 / 1 | 301 ps | 392 ps | 569 ps; width 426 ps |
| 3 / 1.5 (model 317 / 422 / 652) | **324 ps** (+2 %) | **444 ps** (+5 %) | **725 ps; width 249 ps < 290 ps SS minimum → pulse-width failure** |
| 10 / 2.5 (model 365 / 540 / 986) | **379 ps** (+4 %) | **588 ps** (+9 %), width 437 ps | **pulse collapse** (minimum width 0, energy 481 vs 1993 fJ: the far leaves never switch). The 639 ps reported "delay" is from the leaves that did switch; it is **not** a valid point. "captures ok" checks column 0 only and does not see this |

Readings:
- At 64 columns the model holds (+2 / +4 %), and even the pessimistic wire costs only +78 ps. **The 64-column conclusion does not depend on extraction.**
- **At 256 columns the existing tree fails under both wire cases**: pulse width at 1.5× C, pulse collapse at 2.5× C. Monolithic 256 columns with the existing tree is therefore **not robust to plausible extraction**. G1 has not been measured under wire scaling. It is the next 5-minute check (pending, not queued: the reduced-circuit queue is finished).

- The schematic C (0.15 fF/µm) is itself an estimate (±50 %, `characterization/parasitics.json`).
- **At 64 columns even the pessimistic case adds < 70 ps. At 256 columns the wire becomes comparable to the gate term, and repeaters or segmented trunks become necessary.**
- Only extraction can settle which row applies.

### 4.1 Physically bounded wire cases and G1 under wire scaling (SS unless noted) [M-red, endpoint coverage]

**Bounds from the PDK** (`wire21.py`: process spec rev 1.2, layout rules, IHP SRAM GDS pitch 2.81 µm):
- R ×0.4 (0.6 µm trunk) … ×1.9 (min width, max sheet resistance, CD loss);
- C ×0.9 (isolated) … ×3.2 (dense, quiet neighbours) … ×4.6 (dense, Miller 2).

The R × 3 / R × 10 study cases are **outside the physical range** for drawn wires. C is the open quantity.

**G1 is sized once, at SS with the nominal wire** (the pre-layout design), then exposed to the scaled wire. A point counts as valid only if **all** flip-flops capture both pulses and **every** leaf reaches 0.9 VDD with width ≥ 290 ps (SS) / 190 ps (FF).

| Case (R× / C×) | Tree | Columns | Endpoints / leaves valid | Near / mid / far (ps) | Min width | Skew | Energy per pulse |
|---|---|---|---|---|---|---|---|
| 1 / 1 | existing | 256 | 256/256, 16/16 | 533 / 561 / 569 | 426 | 36 | 1993 fJ |
| 1 / 1 | **G1** | 256 | 256/256, 16/16 | 414 / 441 / 449 | 493 | 34 | 2099 fJ |
| 1.9 / 3.19 (worst plausible, quiet) | existing | 128 | 128/128, 8/8 | 537 / 558 / 564 | 446 | 27 | 1226 fJ |
| 1.9 / 3.19 | existing | 256 | **0/256, 0/16: complete collapse** | – | 0 | – | 338 fJ |
| 1.9 / 3.19 | **G1** | 256 | **256/256, 16/16** | 522 / 617 / **644** | **421** | 121 | 2462 fJ |
| 1.9 / 4.59 (Miller worst) | G1 | 128 | 128/128, 8/8 | 497 / 524 / 531 | 468 | 35 | 1405 fJ |
| 1.9 / 4.59 | G1 | 256 | 256/256 captured, but **only 6/16 leaves reach 0.9 VDD: INVALID** | 589 / 719 / 760 | 306 | 170 | 2430 fJ |
| 0.5 / 2.63 (designed 0.6 µm trunk) | G1 | 256 | 256/256, 16/16 | 516 / 536 / 543 | 464 | 27 | 2405 fJ |
| 1 / 1, FF 1.32 V 125 °C | G1 | 256 | 256/256, 16/16 | 197 / 221 / 229 | 509 | 32 | 3421 fJ |
| 1.9 / 3.19, FF | G1 | 256 | 256/256, 16/16 | 223 / 314 / 341 | 496 | 119 | 4198 fJ |

Driver sizing overhead (G1 global chain): final NMOS 3.07 / 4.48 / 6.43 µm at 64 / 128 / 256 columns. Tree gate width: 56 / 103 / 196 µm, against 54 / 97 / 184 µm for the existing tree (+4 … +7 %).

**Readings:**
1. **The existing tree is not usable at 256 columns** under plausible extracted C: the pulse vanishes completely. **At 128 columns it survives** the worst plausible case (564 ps, width 446 ps).
2. **G1 survives 256 columns up to dense quiet routing** (far end 644 ps, width 421 ps). It **fails only at the Miller-worst corner** (neighbours switching against it on both sides). That corner is avoidable by design (shielding or spacing): the 0.6 µm designed trunk gives 543 ps.
3. **Hold and skew at FF.** Skew grows to about 120 ps at 256 columns under the worst wire. The hold-critical paths are intra-column (D from the column's own logic, clocked by its own group leaf), so group-to-group skew does not enter hold [A]. Within a group the model has one leaf node; the physical 45 µm local branch is a small RC [E], to be confirmed by the test structure. FF hold slack measured at 64 columns: 98 ps [M-red].
4. **Endpoint coverage changed one earlier conclusion:** the old "captures ok" flag (column 0 only) could not see the far-end failure.

### 4.2 Economical fixes for 256 columns: segmentation and repeaters, against banking (SS) [M-red]

The instruction was to try distributed repeaters or segmentation before a larger driver. All alternatives have the same local trees and loads; only the global distribution differs.

| Variant (256 columns) | 1 / 1 | 1.9 / 3.19 (worst plausible) | 1.9 / 4.59 (Miller worst) | Devices |
|---|---|---|---|---|
| G1, end-fed | 449 ps, width 493, valid | 644 ps, width 421, valid | **invalid** (10 / 16 leaves below 0.9 VDD) | 68 T, 196 µm |
| **G1, centre-fed** (segmentation: two 128-column half trunks from one central driver) | **429 ps**, width 496, skew 8 | **578 ps**, width 446, skew 27, valid | **666 ps, width 382, valid** | 68 T, 196 µm (identical) |
| Repeaters every 64 columns (existing driver) | – | valid, but far end **1230 ps, skew 840 ps** | valid, far end **1450 ps, skew 1010 ps** | 80 T, 216 µm |
| Banked 4 × 64 (branch buffer per bank, existing global driver) | 568 ps | **invalid** (64 / 256 endpoints; width 168 ps) | – | 84 T, 227 µm |

**Readings:**
- **Centre feed (segmentation) is the economical fix.** Same devices and energy (2104 vs 2099 fJ per pulse), −20 … −66 ps, and it survives the Miller-worst case that defeats end-fed G1. Skew falls 4× (the two halves are symmetric).
- **Repeaters keep the pulse, but their delays add in series:** latency +590 … +780 ps and skew up to 1 ns. **Rejected** as a delay solution.
- **The banked form failed through its spine driver, not through banking.** A 4 × 64 bank set with a G1-sized spine (`hier3gle`) is queued, so the bank comparison is not biased by an undersized root.

### 4.3 Extracted control-wire capacitance (capacitance test structures; `pex_toolchain.md`, `results/v2.1/pex/cap_summary.json`)

**Setup:**
- Structures: Metal3 victim, 50 µm and 100 µm; ground and coupling capacitance separated by labelled conductors.
- Engines: KPEX 0.11.1 with KLayout 0.30.14, the IHP ihp-sg13g2 catalog and nominal stack.
- **Reference:** FasterCap 6.4.0 collocation. Its convergence check on S3: tolerance 5 % → 12.91 fF, tolerance 1 % → 13.10 fF (1.5 %).
- Cross-checks: KPEX 2.5D and Magic 8.3.709 (CC).
- End effect at 50 µm: ≤ 1 % (S3 vs S3 at 100 µm, Galerkin / 2.5D / Magic), so the values below are interior per-length values.

| Structure | FasterCap (ref.) | 2.5D | Magic | Coupling share | C× of the model (incl. 2.81 / 2.4 pitch) |
|---|---|---|---|---|---|
| S1 isolated, min width | 0.067 fF/µm | 0.065 | 0.065 | – | 0.5 |
| S2 over a Metal2 plate | 0.101 | 0.118 | 0.129 | – | 0.8–1.0 |
| **S3 dense** (min space, plates above and below) | **0.258–0.262** (coupling 0.21–0.22 / ground 0.04–0.05) | 0.328 | 0.515 | 0.81–0.85 | **2.0–2.6** (Magic 4.0: outlier) |
| S5 array-like environment (bitline pairs below, row lines above) | 0.260 | 0.299 | 0.486 | 0.84–0.94 | 2.0–2.3 |
| S4 designed trunk, 0.6 µm / 0.6 µm | GMRES did not converge; Galerkin 0.230 | 0.291 | 0.296 | 0.35–0.46 | 1.8–2.3 |

**Engine agreement.**
- **Ground capacitance** agrees across the engines within ≈ 30 %.
- **Same-layer coupling at minimum spacing** is the spread:
  - 2.5D: +22 % vs FasterCap;
  - Magic: ≈ 2× FasterCap. Magic's sidewall model overestimates at 0.21 µm; at 0.6 µm it agrees with 2.5D.
- **Unresolved numerical issues:**
  - FasterCap GMRES failed to converge on S4 and S3 at 100 µm at default settings;
  - the Galerkin scheme converged but disagrees with collocation by +16 % (S3) to +93 % (S2).

  Galerkin values are therefore marked **unverified**. FasterCap collocation agrees with the two other engines on S1 / S2 and is used as the reference.

**Translation into the distributed RC model** (per µm, `scal21` scale factors incl. pitch; R from the drawn geometry, vias excluded):

| Routing | R× | C× quiet neighbours | C× neighbours switching opposite (Miller 2 on the coupling) |
|---|---|---|---|
| Min-width Metal3, dense (array-like) | 1.27 (typical) … 1.9 (worst R) | **2.0 – 2.6** | **3.7 – 4.7** (0.045 + 2 × 0.215 … 0.06 + 2 × 0.268 fF/µm) |
| Designed trunk, 0.6 µm / 0.6 µm | 0.40 … 0.50 | 1.8 – 2.3 | 2.2 – 2.9 (coupling share ≈ 0.4) |

**Consequences for the tree results of §4.1 / §4.2:**
1. The analytical "worst plausible quiet" case used in simulation (C × 3.19) **brackets the extracted dense quiet values (×2.0–2.6) from above**. G1 end-fed and centre-fed pass there.
2. The extracted **Miller case (×3.7–4.7) matches the simulated Miller-worst corner (×4.59)**. There only the **centre-fed G1** stays valid (666 ps, width 382 ps); end-fed G1 fails.
3. **With the designed trunk (0.6 µm), C ≤ ×2.9 even under Miller coupling.** The 4 × 64 fallback condition (C beyond ×3.2 under design spacing) is **not met**, so 2 × 128 centre-fed G1 remains the provisional organization.
4. Remaining: vias and contacts (not in these structures), the real column-unit routing environment, and convergence of the field solver on wide-line geometry (S4).

## 5. Completion and dependency slack versus width

`L` = launch → RES valid (tree + 430 ps register); dependency slack to the earliest RES consumer (writeback drive, measured 1.25 ns after the previous window end on the array).

| Columns | G0: L / dependency slack, SS | G1: L / dependency slack, SS | G0: L / dependency slack, TT |
|---|---|---|---|
| 16 | 681 / +569 | 662 / +588 | 440 / +810 |
| 64 | 727 / +523 | 724 / +526 | 470 / +780 |
| 128 | 807 / +443 | 776 / +474 | 524 / +726 |
| 256 | 972 / +278 | 856 / +394 | 638 / +612 |
| 512 [X] | 1326 / **−76** | 999 / +251 | 891 / +359 |
| 1024 [X] | 2125 / **−875** | 1151 / +99 | 1492 / −242 |

- **Completion against the present harness criterion** (window end + 0.5 ns) is negative at SS for every width ≥ 4 with the 2-level tree. That is a contract issue (`dependency_root_cause.md`).
- **Dependency slack** (functional correctness of legal sequences) stays positive with the existing tree to about 256 columns at SS and, with G1, to about 1024 columns [X]. That assumes the schematic wire model and the present program order (the WB drive is the earliest consumer).
- A tighter schedule (shorter WB) reduces the dependency slack by the same amount.

## 6. Rows: an independent axis (V2 measured data, I-type single-ended column) [M, V2]

| Rows per bitline | t149 SS | Development margin SS / TT | Max disturbance SS / FF |
|---|---|---|---|
| 16 | 0.44 ns | +0.66 / +0.93 ns | 0.108 / 0.198 V |
| 64 | 0.70 ns | +0.40 / +0.77 ns | 0.114 / 0.214 V |
| 128 | 1.04 ns | **+0.06** / +0.57 ns | 0.116 / 0.219 V |
| 256 | 1.74 ns | **−0.64** / +0.16 ns | 0.118 / 0.222 V |

- Bitline capacitance is ±50 % (estimated). Writeability with longer bitlines was not re-measured.
- Wordline: driver-limited and full-swing to 256 columns (far-end 10–90 % 602 ps at SS); disturbance falls with width.
- **B2 rows (differential, measured, `rows21.py`):** same single-column method, same-row access (an ordinary 6T differential read); criterion |BL − BLB| ≥ 149 mV held to the end of the window.

| Rows | t149 differential SS / TT | t149 single-ended SS / TT | SS margin, differential (1.10 ns window) |
|---|---|---|---|
| 64 | 0.38 / 0.23 ns | 0.70 / 0.43 ns | +0.72 ns |
| 128 | 0.49 / 0.29 ns | 1.04 / 0.63 ns | +0.61 ns |
| 256 | **0.70** / 0.41 ns | 1.74 / 1.04 ns | **+0.40 ns** |
| 512 | 1.12 / 0.64 ns | none / 1.86 ns | −0.02 ns |

- Disturbance is identical (≤ 0.119 V SS, ≤ 0.161 V TT).
- **Differential sensing supports ≈ 4× the rows of single-ended sensing in the same development window** (256 against 64 rows with margin).
- Approximation: in this setup each access gate has its own wordline driver. B2's real single wordline carries both gates (stated, not quantified).

**Combined macro.** Row and column limits were measured separately. A combined 128 × 256 macro is **not** established by these results:
- wordline load grows with columns, while bitline development, disturbance and the SA reference distribution (I+) interact with rows;
- supply noise from simultaneous SA and write activity grows with both.

## 7. Largest credible subarray (current evidence)

| Organization | Evidence |
|---|---|
| **16 × 64** | full-array TT; SS completion is a contract issue only |
| 64 × 64 | rows (V2 column data) + columns (reduced circuit): **credible, not simulated as a full array** |
| 64 × 256 | columns need G1 global-driver sizing (analytical; reduced-circuit check queued) and wire-dependent repeaters after extraction |
| 128 rows, I+ | marginal at SS on single-ended sensing (+60 ps against ±50 % bitline C) |
