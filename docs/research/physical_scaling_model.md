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

## 3. Alternatives: model predictions and measurements

| Variant (SS 1.08 V −40 °C), tree delay | 64 | 128 | 256 | 512 [X] | 1024 [X] | Measured [M-red] |
|---|---|---|---|---|---|---|
| G0 existing (G = 16, global / local cbuf 2.4) | 297 | 377 | 542 | 896 | 1695 | 301 / 392 / 569 (64 / 128 / 256) |
| G2 group 8 | 293 | 416 | 672 | 1217 | – | *queued* |
| G2 group 32 | 371 | 428 | 548 | 806 | 1387 | *queued* |
| G2 group 64 | 561 | 596 | 693 | 902 | 1373 | – |
| G1 global driver sized by logical effort (2 stages, final NMOS 3 / 4 / 6 / 9 µm; 4 stages at 1024) | 294 | 346 | 427 | 569 | 721 | `le_g16` *queued* (equal-effort over the whole path; not identical to this global-only variant) |
| G2 + one more level (branch buffer per 4 groups) | 297 | 418 | 515 | 724 | 1195 | `hier3_g16` *queued* |
| G3 local pulse regeneration | – | – | – | – | – | `regen_g16` *queued* (adds a NAND / INV and a delay line per group: expected slower, not faster) |

TT (model): G0 194 / 248 / 362 / 615 ps and G1 192 / 228 / 285 / 397 ps at 64 / 128 / 256 / 512.

**Reading [A]:**
1. Up to 64 columns all variants are within ±5 ps of each other. Distribution optimization cannot remove the intrinsic ≈ 200 ps plus the register's 430 ps. **At 64 columns the lever is the command contract, not the tree.**
2. Beyond 128 columns the **global driver size** is the first lever: G1 halves the width-dependent term at 512 columns with two larger inverters, a trivial area cost. Extra hierarchy (G2+) helps less than G1 at the same width, because it adds a stage.
3. Larger groups (32, 64) are worse up to 256 columns: the local final stage is overloaded.

## 4. Wire sensitivity (estimated physical interconnect)

Model, SS, existing tree:

| Wire R × / C × | 64 | 128 | 256 | 512 |
|---|---|---|---|---|
| 1 / 1 (schematic model) | 297 | 377 | 542 | 896 |
| 3 / 1.5 (coupling, vias) | 317 | 422 | 652 | 1198 |
| 10 / 2.5 (narrow upper-bound wires) | 365 | 540 | 986 | 2265 |

Reduced-circuit checks of rows 2 and 3 are queued.

- The schematic C (0.15 fF/µm) is itself an estimate (±50 %, `characterization/parasitics.json`).
- **At 64 columns even the pessimistic case adds < 70 ps. At 256 columns the wire becomes comparable to the gate term, and repeaters or segmented trunks become necessary.**
- Only extraction can settle which row applies.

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
