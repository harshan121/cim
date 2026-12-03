# V2.3 audit of the existing computational column (I+ and B2), recovered from the source files

**Status, 2026-12-02.**

**Sources.** The tables and schematics below are recovered from the netlists that the V2.1 full arrays and the V2.2 reduced columns actually simulate:
- `spice/**/*.spice`;
- the generator `scripts/v21/macro21.py` (`build`, `control_tree`, `schedule`);
- the V2.2 fixture `scripts/v22/col22.py`.

They are not taken from earlier architecture descriptions.

**Device data.** Every device count, W and L comes from `scripts/v23/audit23.py`. It flattens the actual subcircuits, so parameter overrides and conditional expressions are evaluated; the output is `results/v2.3/audit_devices.json`. Its counts reproduce the V2.1 record `results/v2.1/transistor_counts.txt` exactly (I+ 219 T, B2 224 T).

**Devices and conventions:**
- every device is IHP SG13G2 thin-oxide LV: `sg13_lv_nmos` / `sg13_lv_pmos` (1.2 V);
- L = 0.13 µm unless stated;
- the global parameter `mmg` (0 / 1) enables the PDK per-device mismatch model (`mm_ok`) on every transistor except the Vref decoupling capacitor;
- all widths are in µm.

## 1. Provenance of every block

| Block | Subcircuit (file) | Origin |
|---|---|---|
| 6T cell | `sram6t` (`cells/sram_6t.spice`) | standard 6T topology, our sizing |
| Split-WL 6T cell | `sram6t_split` (same file) | **internal**. Same six devices as `sram6t`; the left access device gates on `wll`, the right on `wlr`. Adapted from the split-WL concept of D6CIM (R9 in [v2_research.md](../v2_research.md)), precharged rather than static |
| StrongARM SA | `sense_amp` (`periphery/sense_amp.spice`) | **published topology** (StrongARM latch, Razavi RZ), our V1 sizing |
| Skewed StrongARM (V2 study) | `sense_amp_skew_n` / `_p` (`periphery/sense_amp_skew.spice`) | **paper-inspired**: the X-SRAM / AD-SA concept, our sizing. Studied as an isolated amplifier in V2, never integrated in a column |
| Precharge / equalize | `precharge` | standard |
| WL driver | `wldrv2` (`v21/datapath_v21.spice`) | internal: 4 T, two inverters |
| Row gates | `rowsel{1,2,3}e` (I+, two ports), `rowsp{1,2,3}` (B2) | internal |
| Predecoders | `pdec1`, `pdec2` (`periphery/row_select.spice`) | standard |
| Operand mux | `amux21` | internal |
| Programmable LUT | `lut4` | internal: 16-function two-input truth table |
| Carry | `carry21` | internal: native operand inversion |
| Result select | `rsel21` | internal |
| Flip-flops | `dff` (`compute/column_latches.spice`) | standard: transmission-gate master–slave |
| Write path | `wpath21` (`v21/column_v21.spice`) | internal: lean masked write, 32 T |
| Control buffers | `cbuf`, `cbufi` (`periphery/ctrl_buffer.spice`) | standard: inverter chains |
| Vref distribution | `vref_tap` (`periphery/vref_dist.spice`) | internal: an R-segment plus a 2 × 2 µm NMOS-gate decap per column. **The Vref generator is not modelled** (ideal pin source) |

## 2. Bitcells

```
            wll (I+: left WL)  / wl (B2)                 wlr (I+: right WL) / wl (B2)
                 |                                              |
   BL ----[AX1 n 0.15/0.13]---- q          qb ----[AX2 n 0.15/0.13]---- BLB
                                |  \      /  |
                     PU1 p 0.15 |   \    /   | PU2 p 0.15      (cross-coupled inverters:
                     PD1 n 0.30 |    \  /    | PD2 n 0.30       q = INV(qb), qb = INV(q))
                               vss          vss
```

**Sizing:** PD 0.30 / PU 0.15 / AX 0.15 µm, L 0.13 µm (`Cfg.wpd / wpu / wax`), so the cell ratio is PD/AX = 2. The `sram6t_split` and `sram6t` devices are identical; only the access gates' wordlines differ.

**Read behaviour (precharged lines):**
- BL discharges through AX1 / PD1 when **q = 0**;
- BLB discharges through AX2 / PD2 when **qb = 0, i.e. q = 1**.

**I+ OP2(a, b)** (`schedule`: `aen = ben = 1`, `both = 0`):
- row a drives only `wll[a]`, so it reads q(a) onto BL;
- row b drives only `wlr[b]`, so it reads q(b) onto BLB.

Each line therefore sees exactly **one** cell. There is no two-cell fight and no mixed-pair contention.

**I+ READ (`read_single = True`) and OPR:** right port only (`ben = 1`, `both = 0`). BLB carries q(b); BL stays precharged.

**B2:** single-row access on both lines (conventional 6T read). A two-operand op is LOADA + OPB, two accesses.

## 3. Bitline, wordline and Vref parasitics (as built)

Values from `characterization/parasitics.json` (used by `macro21.build`):

| Item | I+ | B2 |
|---|---|---|
| BL / BLB, per row | R 0.53 Ω, C 0.18 fF (schematic model) | same |
| BL / BLB, V2.2 foundry extraction (E1) | Cg 0.2131 fF + Cc,in 0.0037 fF (BL–BLB) + Cc,out 0.0012 fF (to the neighbour column) per row | same |
| WL, per column | R 1.3 Ω, wire C 0.36 fF, gate C 0.39 / 2 fF (one access gate per WL) | R 1.3 Ω, wire C 0.36 fF, gate C 0.39 fF (two access gates) |
| Vref | pin 200 Ω → 64 chained `vref_tap`: 20 Ω + an NMOS gate decap of 2 × 2 µm (≈ 4 µm² of gate) per column | none |

## 4. Precharge and equalization

```
       pchb (active low)
   vpre --[XP1 p 0.6]-- BL      vpre --[XP2 p 0.6]-- BLB      BL --[XPE p 0.3]-- BLB (equalize)
```

- One `precharge` per column: 3 T, ΣW = 1.5 µm.
- No internal-node precharge or equalization exists in the SA beyond its own reset PMOS (§5).
- The precharge is released one tick before the WL rises (`PREOFF`).

## 5. Existing sense amplifier: StrongARM `sense_amp` (S0), 15 T

```
                 vdd            vdd           vdd           vdd
                  |              |             |             |
          clk -o[XR1 p .3]   [XM5 p .5]o-b  a-o[XM6 p .5]  [XR2 p .3]o- clk
                  |              |             |             |
                  +------ a -----+             +----- b -----+          a --[INV .3/.6]-- outp
                         |                            |                 b --[INV .3/.6]-- outn
                  b -[XM3 n .5]                  [XM4 n .5]- a
                         |                            |
          clk -o[XR3 p .3]-- x                  y --[XR4 p .3]o- clk
                         |                            |
                inp -[XM1 n 1.0]               [XM2 n 1.0]- inn
                         |                            |
                         +----------- tail -----------+
                                       |
                              clk -[XM7 n 2.0]
                                       |
                                      vss
```

**Parameters:** `win = 1.0`, `lin = 0.13`, `wl = 0.5`, `llat = 0.13`, `wr = 0.3`, `wt = 2·win`. Totals: ΣW = 9.0 µm, ΣWL = 1.17 µm².

**Reset** (clk = 0): a, b, x and y are pulled to VDD, so outp = outn = 0 (both rails low). **Evaluate** (clk = 1): outp = (inp > inn).

**Column use:**

| Column | SA wiring |
|---|---|
| I+ | SA1: inp = BL, inn = Vref (operand A). SA2: inp = BLB, inn = Vref (sa2o = ~B, sa2n = B) |
| B2 | one SA: inp = BL, inn = BLB (do = q, dn = ~q) |

**Measured in earlier stages:**
- input-referred offset σ = **34.0 mV** (`results/sense_amp.json`: V1 Monte Carlo, TT 1.2 V, 100 samples, 98 resolved within ±90 mV, mean 2.2 mV, max |x| 85.5 mV). 3σ = 102 mV is the SA part of the V2.2 149 mV guard. The brief's "24.7 mV" does not appear in any result file and is not used here;
- kickback onto a 20 fF line: 75 mV (same file);
- hysteresis 0 mV (V2 `sa_study`);
- input gate load per SA input, from the 1.0 / 0.13 µm NMOS: about 1.3 fF;
- kickback on the inputs, measured in V2.2 at 16 rows SS:
  - I+ SA2 input −96 mV, Vref node −68 mV;
  - B2 −34 mV.

**Gating.**
- There is no clock gating of the regeneration (Chen's "gated regeneration" is absent).
- There is no input isolation: the bitlines connect directly to the input gates, so kickback goes onto the bitlines.
- With clk low the StrongARM draws no static current. The "disabled-state short-circuit" that Chen gates arises in their R-SA's extra branches; our circuit has none.

## 6. Column units

**I+ `col_i21fb`, 219 T, ΣW 151.5 µm:**

```
 BL ─┬─[precharge]─┬─ BLB
     │             │
   SA1(BL,Vref)  SA2(BLB,Vref)            sa1o/sa1n ─┐
     │             │                                 ├─ amux21 (selr: A = SA1 or RES) ─ at/af
     │             └─ sa2o/sa2n (B dual-rail) ───────┼────────────────────────────────── bt/bf
     │                                                │
     └────────────── lut4(at,af,bt,bf; t0..t3) ─ f ──┼─ rsel21(f, CAR, arith, kk) ─ r ─┬─ dff(ck_res) ─ RES
                     carry21(at,af,bt,bf;k2,k3,f,CAR) ─ cout ─ carry_latch21(cset, ck_car) ─ CAR
                                                                                       └─ dff(ck_tag) ─ TAG
     wpath21(RES, ext, wsrc, TAG, xm, mtag, web) ── drives BL / BLB (masked write / writeback)
```

**B2 `col_conv21`, 224 T:** the same datapath with:
- one SA (BL vs BLB);
- the OPA register (dff + inv);
- an operand mux selecting OPA or RES.

Per-block counts (`audit23.py`), T / ΣW µm:

| Block | I+ | B2 |
|---|---|---|
| precharge | 3 / 1.5 | 3 / 1.5 |
| sense amplifiers | 2 × 15 / 18.0 | 15 / 9.0 |
| OPA register + inverter | – | 20 / 9.0 |
| operand mux `amux21` | 22 / 17.1 | 22 / 17.1 |
| LUT `lut4` | 32 / 25.2 | 32 / 25.2 |
| carry `carry21` | 22 / 15.9 | 22 / 15.9 |
| result select `rsel21` | 18 / 14.4 | 18 / 14.4 |
| RES / TAG dff | 2 × 18 / 16.2 | 2 × 18 / 16.2 |
| CAR latch | 24 / 12.0 | 24 / 12.0 |
| write path `wpath21` | 32 / 31.2 | 32 / 31.2 |
| **total** | **219 / 151.5** | **224 / 151.5** |
| + Vref tap (I+ only) | 1 decap, 2 × 2 µm: **ΣWL 4.0 µm²**, larger than both SAs together (2.34 µm²) | – |

**Logic equations** (`datapath_v21.spice`; rails both 0 while the SA is in reset):

| Block | Equation |
|---|---|
| `lut4` (32 T) | F = NAND4(NAND3(t3,at,bt), NAND3(t2,at,bf), NAND3(t1,af,bt), NAND3(t0,af,bf)); F = T[2A+B], all 16 functions |
| `carry21` (22 T) | COUT = NAND3(NAND3(k3,at,bt), NAND3(k2,at,bf), NAND2(F,CAR)). ADD: k3 = 1, F = XOR. SUB: k2 = 1 (A·¬B), F = XNOR |
| `rsel21` (18 T) | R = F ⊕ (arith ? CAR : K), built as AOI22 + XNOR2 |
| `amux21` (22 T) | at = selr ? RES : sat ; af = selr ? ¬RES : saf |
| `carry_latch21` | CAR_d = COUT + cset |
| `wpath21` (32 T) | wdb = ¬(wsrc·ext + wsrcb·RES); enb = ¬(mtag·TAG + mtagb·xm); wen = NOR(web, enb). Drivers: P 2.0 / N 1.0 stacked, BL ← data, BLB ← ¬data |

**Requirement placed on any new sensing.** The LUT and the carry need **both operands individually**, as dual rail (A, ¬A, B, ¬B), for every function. A two-amplifier AND / NOR scheme supplies only the symmetric minterms:
- m3 = A·B;
- m0 = ¬A·¬B;
- m1 + m2 = A ⊕ B.

It cannot separate m1 (¬A·B) from m2 (A·¬B). Functions that need that separation are:
- the asymmetric two-operand functions ANDN, A, B, NOT A, NOT B, NANDN (and their complements);
- **SUB / CMPSUB**, because their carry needs k2 = A·¬B.

These must take a second access (§8 of the results report).

## 7. Wordline path and row selection

| Item | I+ | B2 |
|---|---|---|
| Ports | A, B (two predecoders each) | A |
| Row gate, left WL | XRS: rs = NANDk(A lines, aen) ∥ NANDk(B lines, 0) | XRS: rowsp |
| Row gate, right WL | XRR: rsr = NANDk(A lines, aenb) ∥ NANDk(B lines, ben), with aenb = aen·both (nand2 + inv) | – |
| WL driver | `wldrv2`: two inverters, 1st 0.3 / 0.6, 2nd wn 1.5 / wp 3.0 | same |
| WL-driver delay (V2.2, input → output 50 %), SS / TT / FF | 216 / 141 / 110 ps | 236 / 155 / 120 ps |

**Measured left / right WL skew of an OP2** (16 × 64 SS full array, Phase A): **5–17 ps** (right later). The XRR path has the extra `aenb` gating.

## 8. Control distribution

`control_tree`, hierarchical as built:
1. global `cbuf` / `cbufi` (wn 2.4 µm, wp 2×);
2. an RC trunk at 0.44 Ω/µm and 0.15 fF/µm, with a 2.4 µm column pitch;
3. one local buffer per **group of 16 columns** (wn 2.4 µm);
4. a local net.

Nets:
- I+: pchb, arith, arithb, kk, ck_res, ck_car, cset, ck_tag, wsrc, wsrcb, mtag, mtagb, web, sae1, sae2, selr, selrb, t0–t3, k2, k3;
- B2: sae (one SA) and ck_opa instead of sae1 / sae2.

The measured switched control-pin capacitances per column unit are in `results/v2.1/pincap21.json` (e.g. iref `sae` 12.5 fF TT).

## 9. Command timing as built (50 ps tick)

From `macro21.schedule`. Ticks:

| Phase | I+ sense command (OP2 / OPR / READ) | B2 OPB / READ | B2 LOADA |
|---|---|---|---|
| decode / operand setup | 3 | 3 | 3 |
| precharge `t_pre` | 12 | 12 | 12 |
| precharge off | 1 | 1 | 1 |
| WL on `t_dev` | 26 | 14 | 14 |
| SAE high, WL off `t_sa` | 28 | 25 | 16 (`t_sa_load`) |
| RES / TAG / OPA capture strobe | 1 + 1 | 1 + 1 | 1 + 1 |
| CAR strobe | 1 | 1 | 1 |
| release | 2 + 4 | 2 + 4 | 2 + 4 |
| response | 1 | 1 | 1 |
| **total** | **80 = 4.0 ns** | **64 = 3.2 ns** | **56 = 2.8 ns** |

- The measured window (WL-driver output 50 % → SAE 50 %) is I+ 1.03 / 1.14 / 1.19 ns and B2 0.45 / 0.55 / 0.515 ns (SS / TT / FF).
- **Writes:** 3 + 12 + 1 + 1 + 20 + 1 + 4 + 1 = 43 ticks = 2.15 ns.
- **Local transfers:** 3 + `t_lset` + 2 ticks.

**Known baseline defect (V2.1).** `LOCAL RES ← CAR` completes about 640 ps after the window-end check with `t_lset = 10` (16 × 64 SS, I+ and B2 alike). It is the single mismatch of every V2.1 scale run, and of the 32 × 64 runs if reproduced. It is fixed by the control contract (k 16 / 8: [timing_closure_validation.md](timing_closure_validation.md)), which lengthens local transfers.

**Critical paths** (V2.1 timing closure):
1. SAE → SA resolution → `lut4` / `carry21` → `rsel21` → dff D, against `ck_res`: setup slack 128 ps (I+) and 218 ps (B2) at 16 × 64 SS. The CAR path in ADD has 38 ps at group 3 under the contract.
2. Local transfer RES ← CAR through `rsel21`: the completion defect above.

**Consequence for V2.3.**
- The 4.0 ns I+ period contains 1.3 ns of WL (`t_dev`) and 1.4 ns of SA / logic (`t_sa`).
- Shortening the development window alone can save at most 1.3 ns minus the new window. To reach a 2.5–3 ns period, `t_sa` and `t_pre` must also shrink. See the timing breakdown in [v23_reconfigurable_sa_results.md](v23_reconfigurable_sa_results.md).

## 10. The V2.2 reduced column (fixture) and how it differs from the full array

`scripts/v22/col22.py`:
- one real column: the `col_i21fb` / `col_conv21` text copied verbatim, with a series offset source at each SA input;
- N explicit cells on distributed lines with the E1 coupling;
- a `wldrv2` driving a 63-column lumped WL, with the victim at the far end;
- worst-case background cells (they leak the expected-high line);
- for I+, the full 64-tap Vref chain, with the 63 neighbour SA pairs lumped into 8 groups.

**Measured agreement with the full arrays** (16 × 64 SS):

| Quantity | Fixture | Full array |
|---|---|---|
| I+ pre-sense margin | 387 mV | 370 mV |
| B2 pre-sense margin | 938 mV | 944 mV |
| disturb, I+ / B2 | 0.109 / 0.106 V | 0.107 / 0.105 V |

The fixture is the **Phase D integration vehicle**: a sense-amplifier candidate replaces SA1 / SA2 (or SA) inside the copied column text, and nothing else changes.
