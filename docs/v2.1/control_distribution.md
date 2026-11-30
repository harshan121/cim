# V2.1 control distribution

## 1. The problem (V2 audit)

The validated macro drives every shared control net (SAE, precharge, latch strobes, selects, write controls) from one 2-stage buffer whose final inverter is 0.6 / 1.2 µm. That is sized for the 4 simulated columns. With estimated loads of 16 columns the macro failed at SS. At 64–128 columns SAE never reached VDD.

## 2. Measured pin loads (`scripts/v21/pincap21.py` → `results/v2.1/pincap21.json`)

**Method.** One column unit is instantiated alone. Every control pin is driven by its own ideal source in its own time slot, and the charge per edge gives C = |Q| / VDD (rising and falling separately).

**TT values, maximum of the two edges, fF per column:**

| Pin | I_ref | I_lut / I+ | B2 |
|---|---|---|---|
| SAE (one line) | **12.5** (2 SAs) | 6.3 each for sae1 / sae2 | 6.3 |
| pchb | 2.1 | 2.1 | 2.1 |
| ck_res / ck_car / ck_tag | 5.1 / 4.1 / 5.1 | 4.1 each | 4.1 each (+ ck_opa 4.1) |
| function selects | 2.2–2.5 each (7 lines) | 1.8 each (4 table lines + k2 / k3) | 1.8–1.9 |
| arith / arithb / K | – | 2.4 / 2.4 / 3.5 | the same |
| selr / selrb | – | 5.9 / 4.7 (I+) | 4.5 / 5.8 |
| write controls | 1.5–3.6 | 2.2–2.4 each | the same |
| **sum over all pins** | **56.5** | 60.4 / 71.1 | 68.8 |

The audit's estimate (gate width × 1.3 fF/µm) gave 8.7 fF for SAE and 3.9 fF for the strobes. **The measured loads are 30–45 % higher**, so the audit's failure finding was, if anything, optimistic.

## 3. Hierarchical tree screening (`scripts/v21/tree21.py` → `results/v2.1/tree21.json`)

**Tree:** global driver (cbuf, final 2.4 / 4.8 µm) → distributed RC trunk (0.44 Ω/µm, 0.15 fF/µm, 2.4 µm column pitch) → one local buffer per group of G columns → local net (distributed RC, the measured pin load per column). **Lumped column loads: screening only.**

**SS 1.08 V −40 °C, 64 columns** (selected configuration in bold):

| Configuration | SAE (6.3 fF/col): delay / 20–80 slew | ck (4.1 fF/col): delay / slew | Group skew | Energy per SAE pulse |
|---|---|---|---|---|
| flat, 0.6 µm (validated buffer) | does **not** reach VDD (peak 0.67 V) | peak 0.88 V | 13 ps | 291 fJ |
| flat, 2.4 µm | 477 / 569 ps | 354 / 396 ps | 13 ps | 496 fJ |
| G = 8, local 1.2 µm | 354 / 151 ps | 324 / 109 ps | 2 ps | 683 fJ |
| **G = 16, local 2.4 µm** | **343 / 152 ps** | **312 / 110 ps** | **2 ps** | **679 fJ** |
| G = 16, local 1.2 µm | 421 / 287 ps | 361 / 202 ps | 1 ps | 598 fJ |

**Selected: G = 16, local buffers 2.4 / 4.8 µm, global driver 2.4 / 4.8 µm.**
- The 20–80 % slew (152 ps SAE, 110 ps strobe) is **better than the validated 4-column macro** (SAE 325 ps, ck_res 99 ps at SS).
- The skew is ≤ 3 ps.
- The tree delay (about 340 ps) shifts SAE and the strobes together relative to the wordline enable. That lengthens the effective development window and leaves the strobe-to-data relation unchanged.
- **Energy:** about 10.6 fJ per column per SAE pulse and about 8.3 fJ per column per strobe pulse, at the 64-column load.

**Not modelled in the tree screening:** simultaneous-switching supply noise and IR drop (ideal supplies), and coupling between control lines.

## 4. Verification in instantiated arrays

The selected tree is used in every instantiated array of 16 × 16 and wider (`scripts/v21/scale21.py`). Results: `scalability.md`. Lumped-load screening is **not** used as proof that a full array works; only the instantiated runs are.
