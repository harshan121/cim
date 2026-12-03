# V2.3 peripheral complexity breakdown (final, from the generated netlists)

**Result:**
- **Frozen A2 column unit:** 197 T (96 NMOS / 101 PMOS), ΣW 134.4 µm, ΣW·L 17.47 µm².
- **A2 at 64 × 64:** 15 014 peripheral transistors; 39 654 MOS in total including the 24 576 bitcell devices and
  64 Vref decaps.
- **Relative peripheral counts:**
  - A1 (optimized I+) has 1.094×;
  - B1 (optimized conventional) has 1.038×;
  - the as-built A0 has 1.160×.

These are device counts and gate-area proxies. **They are not layout area**: no layout exists.

Method:
- **Script:** `scripts/v23/count23.py` → `results/v2.3/count23.json`.
- **Netlist:** `macro21.build` generates the netlist body for each option, with exactly the configuration of
  `scripts/v23/ppa23.py` OPTS. This is the same function that produced the simulated netlists.
- **Flattening:** the netlist is flattened through the SPICE library that `macro21.job` includes.
- **Classification:** every MOS device is classified by its instance path.
- **Two configurations per option:**
  - the simulated one: 64 rows × 4 columns + 60 virtual WL columns. The virtual columns carry no devices.
  - the complete 64 × 64 macro: generated, not simulated.
- **Devices:** all SG13G2 LV, L = 0.13 µm, except the Vref decap (2 × 2 µm).
- **Previous count:** the 197 T of the earlier V2.3 documents was derived as 219 − 22. It is now counted from the
  netlist and confirmed.

## 1. Breakdown per component (64 × 64)

Per-column entries are transistors per column, per-row entries are per row, and shared entries are bank totals.

| component | scope | A0 | A1 | **A2** | B0 | B1 |
|---|---|---|---|---|---|---|
| bitcells (64 × 6T; split-WL 6T in A, 6T in B) | per column | 384 | 384 | **384** | 384 | 384 |
| precharge + equalize (`precharge`) | per column | 3 | 3 | **3** | 3 | 3 |
| sense amplifiers (`sense_amp` StrongARM, 15 T each) | per column | 30 | 30 | **30** | 15 | 15 |
| Boolean logic (`lut4`, 16-function table) | per column | 32 | 32 | **32** | 32 | 32 |
| arithmetic (`carry21`, native subtract) | per column | 22 | 22 | **22** | 22 | 22 |
| RESULT register (`dff`) | per column | 18 | 18 | **18** | 18 | 18 |
| CARRY register (`carry_latch21` = NOR + INV + dff) | per column | 24 | 24 | **24** | 24 | 24 |
| TAG register (`dff`) | per column | 18 | 18 | **18** | 18 | 18 |
| operand storage (OPA `dff` + inverter) | per column | – | – | **–** | 20 | 20 |
| operand mux / feedback (`amux21`) | per column | 22 | 22 | **–** | 22 | 22 |
| result select (`rsel21`) | per column | 18 | 18 | **18** | 18 | 18 |
| write drivers (`wpath21` BL / BLB drivers + data inverter) | per column | 10 | 10 | **10** | 10 | 10 |
| local write control (`wpath21` data select, enable select, NOR, inverter) | per column | 22 | 22 | **22** | 22 | 22 |
| reference (`vref_tap` NMOS decap, 2 × 2 µm) | per column | 1 | 1 | **1** | – | – |
| row gates (W0: `rowsel3e` × 2 ports; W5: `rowsp3` × 2 ports) | per row | 40 | 20 | **20** | 10 | 10 |
| WL drivers (W0: `wldrv2`; W5: `wldrv_g`) | per row | 8 | 12 | **12** | 4 | 6 |
| predecoders (`pdec2` × 3 per port) | shared | 216 | 216 | **216** | 108 | 108 |
| W5 group enables (`nand2w` + scaled INV per 16 rows and port) | shared | – | 48 | **48** | – | 24 |
| enable buffers (`aen` / `ben` / `both` + `aenb` gate) | shared | 18 | 8 | **8** | 4 | 4 |
| control distribution (`cbuf` / `cbufi`, one per control net) | shared | 94 | 94 | **86** | 94 | 94 |

## 2. Totals (64 × 64)

| | A0 | A1 | **A2** | B0 | B1 |
|---|---|---|---|---|---|
| column unit T / column | 219 | 219 | **197** | 224 | 224 |
| column unit NMOS / PMOS | 107 / 112 | 107 / 112 | **96 / 101** | 110 / 114 | 110 / 114 |
| column unit ΣW (µm) | 151.5 | 151.5 | **134.4** | 151.5 | 151.5 |
| column unit ΣW·L (µm², gate-area proxy) | 19.70 | 19.70 | **17.47** | 19.70 | 19.70 |
| row path T / row | 48 | 32 | **32** | 14 | 16 |
| shared T | 328 | 366 | **358** | 206 | 230 |
| **peripheral T** (all but bitcells and Vref decaps) | 17 416 | 16 430 | **15 014** | 15 438 | 15 590 |
| peripheral T vs A2 | 1.160 | 1.094 | **1.000** | 1.028 | 1.038 |
| bitcell T | 24 576 | 24 576 | 24 576 | 24 576 | 24 576 |
| Vref decap MOS | 64 | 64 | **64** | 0 | 0 |
| **total MOS** | 42 056 | 41 070 | **39 654** | 40 014 | 40 166 |
| total NMOS / PMOS | 24 996 / 17 060 | 24 503 / 16 567 | **23 795 / 15 859** | 23 975 / 16 039 | 24 051 / 16 115 |
| total ΣW (µm) | 17 803 | 17 309 | **16 209** | 15 613 | 15 927 |
| total ΣW·L (µm²) | 2 554 | 2 489 | **2 346** | 2 030 | 2 071 |
| R / C model elements (wire RC, Vref routing) | 16 385 / 16 407 | 16 513 / 16 535 | **16 513 / 16 533** | 12 288 / 12 311 | 12 352 / 12 375 |

Gate-area proxy ΣW·L per component (64 × 64, µm²):

| component | A0 | A1 | **A2** | B0 | B1 |
|---|---|---|---|---|---|
| bitcells | 639.0 | 639.0 | **639.0** | 639.0 | 639.0 |
| sense amplifiers | 149.8 | 149.8 | **149.8** | 74.9 | 74.9 |
| Boolean logic | 209.7 | 209.7 | **209.7** | 209.7 | 209.7 |
| arithmetic | 132.3 | 132.3 | **132.3** | 132.3 | 132.3 |
| RESULT / CARRY / TAG | 234.6 | 234.6 | **234.6** | 234.6 | 234.6 |
| operand storage | – | – | **–** | 74.9 | 74.9 |
| operand mux / feedback | 142.3 | 142.3 | **–** | 142.3 | 142.3 |
| result select | 119.8 | 119.8 | **119.8** | 119.8 | 119.8 |
| write drivers + local write control | 259.6 | 259.6 | **259.6** | 259.6 | 259.6 |
| **Vref decaps** | 256.0 | 256.0 | **256.0** | – | – |
| precharge | 12.5 | 12.5 | **12.5** | 12.5 | 12.5 |
| row gates + WL drivers | 369.5 | 289.6 | **289.6** | 112.3 | 144.8 |
| predecoders, group enables, buffers | 28.9 | 44.5 | **43.8** | 17.9 | 26.2 |

Reconciliation with earlier figures:
- The row path reproduces the `rowctl23` counts exactly. The A0 / B0 / B1 row paths are 3306 / 1008 / 1160 T.
- For A2 the row path is 2320 + 8 enable-buffer T. The earlier "14 932" was 197 × 64 + 2324: it left out the
  86-device control distribution and differed by 4 T in the row path. **15 014 is the netlist count.**

## 3. What was removed relative to A1, and what remains

Removed:
- **`amux21` (22 T per column).** It selected operand A = SA1 output or RES. Only OPR (RES feedback) and A1's
  single-wordline READ used it.
- **The two control nets `selr` / `selrb`.** They removed 2 × 4 T of control buffers (94 → 86) and their wiring
  across 64 columns.
- **The `OPR` command** and A1's `read_single` mode, which executed READ as OPR with A = RES, B = row on port B,
  and SA2 only.

Nothing else changed: same cell, precharge, SAs, LUT, carry, rsel, registers, write path and W5 row path.

What remains:
- **RESULT** (`XRL`, 18 T) stays in A2. It is the write-data register of every staged command: `wpath21` takes its
  data from `res` (`wsrcb` path), so a fused sense → write uses RES and does not bypass it.
- RES is also the response-data register of an external READ: `r` → RES at CAP, and `res` is the read port.
- RES is not an operand.
- TAG's D input is `r`, the same result-select output, captured with `ck_tag`.

## 4. Device-size notes

- Logic gates use 0.3–1.2 µm devices.
- The write drivers are the largest per-column devices: 2.0 µm PMOS / 1.0 µm NMOS.
- The SA tail is 2.0 µm and the SA input pair 1.0 µm.
- The WL driver output stage (`wldrv_g`) is 3.0 / 1.5 µm per row and port.
- These are the V1 / V2 characterized sizes, unchanged in V2.3.
- The Vref decap (one 2 × 2 µm NMOS gate capacitor per column, about 4 µm² each) has a larger gate-area proxy than
  all 128 sense amplifiers. Its size is an estimate from `parasitics.json`: it was not optimized and is a V2.4
  layout item.

## 5. Preliminary pitch implications (no layout; estimates only)

- **Assumed cell pitch:** 2.4 µm column pitch and 1.2 µm row pitch (`parasitics.json`, about 2.9 µm² per 6T cell).
  The split-WL cell needs a second wordline track per row, so its real pitch is unknown.
- **Periphery vs array:** the A2 column unit has ΣW·L 17.5 µm², 1.75× the gate area of the 64-cell column it
  serves (10.0 µm²). It has 197 devices, including two 15 T SAs, three 18 T flip-flops and 2 µm write drivers, to
  fit across a 2.4 µm pitch.
- **Likely outcome:** a tall single-column strip, several tens of µm, or pitch-doubled placement (two column units
  interleaved over 2 × 2.4 µm). Which one, and the resulting macro aspect ratio, is a V2.4 layout result.
- **No layout figure is quoted.**
- **Comparison with B1:** A2 has fewer peripheral devices than B1 (−3.7 %) but a larger ΣW·L (+13 %), because of the
  second SA and the Vref decaps. Its bitcell also carries an extra WL track. The device-count advantage over B can
  therefore reverse in layout area (issue register #25).

## 6. Circuits that remain idealized or unimplemented

| item | status in the simulated netlist |
|---|---|
| Vref generator | **ideal voltage source** (`Vref vref 0 0.80·VDD`) behind a 200 Ω pin resistance; the distribution (20 Ω / column + decap) is modelled; generator energy, error and PSRR are not |
| controller / timing generator | **not simulated**; ideal PWL control stimulus (20 ps edges) at the input of the first control buffer; its energy is excluded |
| address / data I/O, response registers outside the column | not present (RES is the per-column read register) |
| wires | estimated RC (`parasitics.json`, ±50 % on C); no extraction |
| power distribution | ideal per-block supplies (used to split the energy by block) |
