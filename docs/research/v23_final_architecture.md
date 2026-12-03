# V2.3 final architecture (frozen): A2

**V2.3 freezes A2:** a 64 × 64 compute-in-memory bank in IHP SG13G2.

| element | frozen choice |
|---|---|
| bitcell | split-wordline 6T |
| sensing | two independent single-ended StrongARM sense amplifiers per column (one per port), against Vref = 0.80 VDD |
| datapath | 16-function LUT + carry with native subtract |
| local state | CARRY and TAG as the only persistent column state |
| RESULT | the write-data / read-data register of a staged command (not an operand) |
| row control | W5 |
| timing | the frozen tick schedule |
| commands | every result write is fused into the command that produces it |

This document has five parts:
- the exact implementation (§1–§2): read from the netlist, not from earlier descriptions;
- the diagrams at four levels (§3);
- the instruction set (§4);
- the external interface and its parameterized timing / energy model (§5);
- what is verified and what is not (§6–§7).

V2.3 is the last architectural stage. The 64 × 64 full-array regression, layout and extraction are V2.4 (track A).
The digital system is V3 (track B).

Evidence classes:
- [Sch]: transistor-level schematic simulation, SG13G2 PSP103, estimated parasitics;
- [MC]: 100-sample Monte Carlo;
- [A from M]: analysis of measured data;
- [F]: functional model.

## 1. Frozen decisions

| item | frozen choice | rejected alternatives (evidence) |
|---|---|---|
| bitcell | split-WL 6T `sram6t_split`: wpd 0.30 / wpu 0.15 / wax 0.15 µm, L 0.13. Left access device on `wl<r>` (BL side, node q), right one on `wlr<r>` (BLB side, node qb) | 6T single-WL (B: needs LOADA + OPB, 1.17× energy / 1.48× time on equal tasks); 8T transposable (not needed for operand access) |
| column | **`col_i21`, 197 T** (netlist count): precharge, SA1 (BL vs Vref), SA2 (BLB vs Vref), `lut4`, `carry21`, `rsel21`, RES / CAR / TAG flip-flops, `wpath21` | I+ `col_i21fb` with `amux21` / OPR (219 T); fixed-function column C (no saving with native subtract); transparent latches (unsafe with 0.5 ns strobes) |
| local state | CAR (carry), TAG (write enable); RES only as the write-data register of a staged command and the read-data register | RES feedback (OPR): helps only unreused chained expressions (expr: A1 is 8–9 % faster), costs 22 T per column, the single-port READ energy advantage, and a gate level in the CAR setup path |
| sensing | single-ended, Vref = 0.80 VDD, guard \|μ\| + 3σ + 20 mV (115 / 135 / 154 mV at SS / TT / FF), 0.50 ns development window at 64 rows, WL off before SAE | asymmetric differential pair D1 (no window in any bounded configuration: **negative result**); hybrid differential read H1 (< 4 % gain) |
| row control | **W5**: static predecoded row select, enable gated per 16-row group by the existing top predecoder output, applied at the WL driver (`wldrv_g`) | W0 as built (1.05 ns at 64 rows, swallows 400 ps pulses); W1–W4 |
| timing | frozen tick schedule (`v23_instruction_timing_contract.md` §2): t_dev 10, t_wo 12, t_gw 12, k_local 16, k_sense 8, t_carq 2, t_wsu 2 | t_gw 9 (failed at SS: write WL 0.49 V at the command end); extended verification windows (not used) |
| ISA | §4 (`cim/v23/model.py`, `cim/v23/spec.json`) | V2.1 OPR and WB as separate instructions |

## 2. Exact implementation of A2 (from the netlist)

Sources:
- the column: `spice/v21/column_v21.spice` (`col_i21`);
- the datapath cells: `spice/v21/datapath_v21.spice`;
- the row path: `spice/v21/rows_v21.spice`, `spice/v23/rowctl_v23.spice`;
- the top level: `scripts/v21/macro21.build` with `Cfg(arch='i21', rowctl='W5', fuse=True)`.

The generated hierarchy with every device is in `v23_netlist_schematics.md`.

| function | implementation in the frozen netlist |
|---|---|
| **split-WL 6T cell** | `XC<r>_<c> bl<c>_<r> blb<c>_<r> wl<r>_<c> wlr<r>_<c> q qb vcell 0 sram6t_split`. Pull-down N 0.30, pull-up P 0.15, access N 0.15 µm, L 0.13. A two-operand access raises `wl<a>` and `wlr<b>`: BL carries q(a), BLB carries qb(b). A single-row access raises both WLs of the same row |
| **W5 row control** | per port: 3 × `pdec2` with the enable tied to VDD (static predecode, settled during precharge); per row and port `rowsp3` (NAND4 + INV, enable input tied to `one`) → static select `sa<r>` / `sb<r>`; per 16-row group and port one `nand2w`(top predecoder output, enable trunk tap) + INV 2.4 / 4.8 µm → group enable `aeng<g>` / `beng<g>`; global enable buffers `cbuf` 4.8 / 9.6 µm for `aen` / `ben`; enable trunk RC along the rows |
| **WL drivers** | per row and port `wldrv_g` = `nand2w`(select, group enable) + INV 1.5 / 3.0 µm on the `vwldrv` rail; the WL is a 64-segment RC line (1.3 Ω + 0.36 fF per column + cell gate) |
| **precharge / equalization** | `precharge`: 2 PMOS 0.6 µm (BL, BLB to `vpre`) + 1 PMOS 0.3 µm equalizer, gate `pchb` (active low, from `cbufi`) |
| **operand sense amplifiers** | `XSA1 bl vref sae1` and `XSA2 blb vref sae2`: two `sense_amp` StrongARM latches, 15 T each (input pair 1.0 µm, latch 0.5 µm, reset PMOS 0.3 µm, tail 2.0 µm, output inverters). SA1 → `sa1o` = A, `sa1n` = ¬A. SA2 senses BLB = ¬q(b) → `sa2o` = ¬B, `sa2n` = B. Both rails are 0 while the SAE is low. Independent enables `sae1` / `sae2` |
| **reference** | `Vref` = 0.80·VDD **ideal source** → 200 Ω pin → per column `vref_tap` (20 Ω segment + 2 × 2 µm NMOS gate decap) → `vref<c>`, shared by SA1 and SA2 of the column |
| **Boolean logic** | `lut4` (32 T): F = NAND4(NAND3(t3, A, B), NAND3(t2, A, ¬B), NAND3(t1, ¬A, B), NAND3(t0, ¬A, ¬B)), i.e. F = T[2A + B] for the 4-bit truth table t3..t0 on four control nets; F = 0 when the operand rails are 0 |
| **full adder** | `carry21` (22 T): COUT = NAND3(NAND3(k3, A, B), NAND3(k2, A, ¬B), NAND2(F, CAR)). ADD: k3 = 1, LUT = XOR (P = A ⊕ B). SUB / CMP: k2 = 1, LUT = XNOR (P = A ⊕ ¬B). The sum is R = P ⊕ CAR in `rsel21` |
| **result select** | `rsel21` (18 T): c = arith ? CAR : kk (AOI22), R = F ⊕ c (XNOR). logic: R = F (kk 0) or ¬F (kk 1); arith: R = F ⊕ CAR; local transfer (operand rails 0, F = 0): R = CAR (arith 1) or kk |
| **RESULT** | `XRL` `dff` (18 T, positive-edge master-slave TG flip-flop): RES ← R on `ck_res`. Used as the write data of a fused write (`wpath21` data = RES) and as the read data of READ → out. **Not an operand.** Fused writes use RES; they do not bypass it |
| **CARRY** | `carry_latch21` (24 T): CAR ← NOR→INV(COUT, cset) on `ck_car`; LOCAL CAR ← 1 via `cset`, ← 0 via COUT with zero operands |
| **TAG** | `XTL` `dff` (18 T): TAG ← R on `ck_tag` (OP → TAG, READ → TAG, LOCAL TAG ← 0 / 1 / CAR) |
| **operand selection** | none. A = SA1, B = SA2 hard-wired (`amux21` removed) |
| **feedback paths** | only CAR → carry21 / rsel21 (carry chain) and RES → write path. No RES → operand path |
| **conditional execution / masked writeback** | `wpath21` enable = NOR(web, ¬(mtag·TAG + mtagb·xm<c>)): per-column write enable from the command mask `xm<c>` or from TAG. Sensing and CAR updates are never masked; only array writes are |
| **write path** | `wpath21` (32 T): data = wsrc·ext<c> + wsrcb·RES (AOI22); per line a stacked driver P 2.0 / 2.0 µm + N 1.0 / 1.0 µm on `vddw` (BL ← data, BLB ← ¬data), enabled by `wen` / `wenb` |
| **fused sense → write** | schedule (`macro21.schedule`, `fuse=True`): sense part decode 3, PRE 12, PREOFF 1, WL 10, WL-off 12, SAE 28, CAP (ck_res) 1 + 1, [t_carq 2, ck_car 1], 2. Then, without the SAE-off GAP / RESP / next decode, the write part: PRE 12 (SAE released at its first tick, row address of the destination set), PREOFF 1, WEN 1, WWL 20, WOFF 1, GAP 12, RESP 1. The destination is written from RES |
| **normal SRAM read** | READ a: both WLs of row a (W5: same address on both ports), both SAs, fn = A (or ¬A), R → RES at CAP; response data = RES |
| **normal SRAM write** | WRITE d: wsrc = 1 (data from `ext<c>`), mask from `xm<c>`, both WLs of row d during WWL |

Removed relative to A1 (I+ optimized):
- `amux21`, 22 T per column (operand A = SA1 or RES);
- the `selr` / `selrb` control nets and their 2 × 4 T buffers;
- the OPR command (RES as operand A);
- A1's single-port READ mode (`read_single`: port B only, SA2 only, A = RES via amux21);
- the separate WB command, now the write part of a fused command.

The cell, precharge, SAs, LUT, carry, rsel, the three registers, the write path, W5 and the Vref distribution are
identical to A1.

## 3. Diagrams

### Level 1 — complete CIM bank (64 × 64)

```
                    external command / response interface (§5)  — cmd_valid/ready, rsp_valid/ready
                                          │
        ┌─────────────────────────────────▼──────────────────────────────────┐
        │ controller + timing generator (V3 RTL; NOT simulated: ideal PWL)     │
        │ decodes one command, plays the frozen tick schedule (tick = 50 ps)   │
        └──┬────────────┬──────────────┬─────────────────────────────┬────────┘
   row addr a[5:0]  aen / ben    21 column control nets        ext[63:0], xm[63:0]
   row addr b[5:0]  (cbuf 4.8/9.6) (cbuf / cbufi, flat)         (write data, command mask)
           │            │              │ pchb sae1 sae2 t0..t3 k2 k3 arith arithb kk
           │            │              │ ck_res ck_car cset ck_tag wsrc wsrcb mtag mtagb web
  ┌────────▼─────────┐  │enable trunk  │
  │ predecoders      │  │(RC per row)  │
  │ port A: 3 × pdec2│  │              │
  │ port B: 3 × pdec2│  │              │
  │ (static)         │  │              │
  └──┬─────────┬─────┘  │              │
     │ ya*, yb*│        │              │
  ┌──▼─────────▼────────▼──────────────│─────────────────────────────────────────┐
  │ W5 ROW CONTROL, per 16-row group g and port: eg = INV(NAND2(top predecode, en))│
  │ per row r and port: sel = rowsp3(predecode) ; WL = wldrv_g(sel, eg)            │
  │   wl<r>  (port A, left access devices)   wlr<r> (port B, right access devices)  │
  └──┬───────────────────────────────────────│────────────────────────────────────┘
     │ 2 × 64 split wordlines (RC over 64 columns)
  ┌──▼──────────────────────────────────────────────────────────────────────────┐
  │ 64 × 64 split-WL 6T ARRAY          col 0        col 1    …        col 63       │
  │   row 0  …  row 63                bl0/blb0     bl1/blb1          bl63/blb63    │
  └──┬───────────────────────────────────────────────────────────────────────────┘
     │ 64 bitline pairs (RC over 64 rows)
  ┌──▼───────────────────────────────────────────────────────────────────────────┐
  │ 64 COMPUTATIONAL COLUMNS col_i21 (197 T each): precharge, SA1, SA2, lut4,        │
  │ carry21, rsel21, RES, CAR, TAG, wpath21          ── r<c>/res<c> → read data[63:0]│
  └──▲───────────────────────────────────────────────────────────────────────────┘
     │ vref<c> (per-column tap: 20 Ω + 2×2 µm NMOS decap)
  Vref = 0.80·VDD (external pin, IDEAL source in all simulations) ── 200 Ω pin ── tap chain
```

### Level 2 — one computational column (two representative cells)

```
            vpre ─┬───────────────┐              pchb (active low)
                  │ precharge + EQ │◄─────────────
  BL ─────────────┤               ├───────────────────────────── BLB
   │              └───────────────┘                                │
   │  ┌───────────── row a ───────────────┐                         │
   ├──┤ AXL(wl<a>)   q ◄─► qb   AXR(wlr<a>)├─────────────────────────┤
   │  └───────────────────────────────────┘                         │
   │  ┌───────────── row b ───────────────┐                         │
   ├──┤ AXL(wl<b>)   q ◄─► qb   AXR(wlr<b>)├─────────────────────────┤
   │  └───────────────────────────────────┘                         │
   │                                                                 │
   ▼ inp                    vref<c>                             inp  ▼
 ┌──────────┐ inn ◄──────────────┴──────────────► inn ┌──────────┐
 │ SA1      │ sae1                         sae2      │ SA2      │
 │ StrongARM│                                        │ StrongARM│
 └─┬──────┬─┘                                        └─┬──────┬─┘
   A=sa1o ¬A=sa1n                                ¬B=sa2o  B=sa2n
   │      │      ┌──────────────────────────────────┘      │
   ▼      ▼      ▼                                          ▼
 ┌────────────────────────┐   ┌───────────────────────────────┐
 │ lut4: F = T[2A+B]      │──►│ carry21: COUT = k3·A·B + k2·A·¬B│
 │ (t3..t0)               │ F │          + F·CAR                │
 └──────────┬─────────────┘   └───────────────┬───────────────┘
            │ F                               │ COUT
            ▼                                 ▼
 ┌──────────────────────────┐      ┌──────────────────────┐
 │ rsel21: R = F ⊕ (arith ? │◄─CAR─│ CAR  (carry_latch21) │◄── ck_car, cset
 │          CAR : kk)       │      └──────────────────────┘
 └──────┬───────────────────┘
        │ R (= r<c>)
   ┌────┴──────────────┐
   ▼                   ▼
 ┌─────────┐       ┌─────────┐
 │ RES dff │◄ck_res│ TAG dff │◄ck_tag
 └────┬────┘       └────┬────┘
      │ RES (read data) │ TAG
      ▼                 ▼
 ┌──────────────────────────────────────────────────────────┐
 │ wpath21: data = wsrc ? ext<c> : RES                        │──► BL ← data, BLB ← ¬data
 │          enable = web=0 AND (mtag ? TAG : xm<c>)  (masking) │    (2.0 / 1.0 µm drivers)
 └──────────────────────────────────────────────────────────┘
 Local feedback: CAR → carry21 / rsel21 only. No RES → operand path (amux21 removed).
```

### Level 3 — transistor-level organization (from the frozen netlist)

The complete, generated listing of every subcircuit (devices with drain / gate / source / bulk, W, L) and the
top-level instance lines is `v23_netlist_schematics.md` (`scripts/v23/schem23.py`). The key cells, transcribed from
those netlist lines:

```
sram6t_split (6 T)                          precharge (3 T, PMOS on vpre)
  XPU1  P  d=q   g=qb  s=vdd  0.15/0.13       XP1  P d=bl  g=pchb s=vpre 0.60/0.13
  XPD1  N  d=q   g=qb  s=vss  0.30/0.13       XP2  P d=blb g=pchb s=vpre 0.60/0.13
  XPU2  P  d=qb  g=q   s=vdd  0.15/0.13       XPE  P d=bl  g=pchb s=blb  0.30/0.13
  XPD2  N  d=qb  g=q   s=vss  0.30/0.13
  XAX1  N  d=bl  g=wll s=q    0.15/0.13     sense_amp StrongARM (15 T, used for SA1 and SA2)
  XAX2  N  d=blb g=wlr s=qb   0.15/0.13       XM7 N tail  g=clk  s=vss  2.0      (tail)
                                              XM1 N x     g=inp  s=tail 1.0      XM2 N y g=inn s=tail 1.0
wpath21 driver half (BL side; BLB mirrored)   XM3 N a     g=b    s=x    0.5      XM4 N b g=a   s=y    0.5
  XP1 P d=p1 g=wdb  s=vddw 2.0                XM5 P a     g=b    s=vdd  0.5      XM6 P b g=a   s=vdd  0.5
  XP2 P d=bl g=wenb s=p1   2.0                XR1..XR4 P a,b,x,y g=clk s=vdd 0.3 (reset)
  XN2 N d=bl g=wen  s=n1   1.0                XB1/XB2 inverters a→outp, b→outn (0.3 / 0.6)
  XN1 N d=n1 g=wdb  s=vss  1.0
  (+ AOI22 data select, AOI22 enable select, NOR2(web, enb), INV wen→wenb, INV wdb→wd)

wldrv_g (6 T per row and port)              W5 group enable (per 16 rows and port)
  nand2w: P 1.2 ×2 parallel, N 1.2 ×2 series   nand2w(top predecode y*2_k, enable trunk tap) → INV 2.4 / 4.8 µm
  INV:    P 3.0 / N 1.5 (WL output)
register = dff (18 T): INV(ck), TG(d→m1, ckb), INV, INV, TG(mf→m1, ck), TG(m2→s1, ck), INV→q, INV, TG(sf→s1, ckb)
lut4 = 4 × NAND3 + NAND4 (32 T)   carry21 = 3 × NAND3 + NAND2 (22 T)   rsel21 = AOI22 + XNOR2 (18 T)
carry_latch21 = NOR2 + INV + dff (24 T)   vref_tap = 20 Ω + NMOS gate decap 2 × 2 µm
```

All widths are in µm, L = 0.13 µm unless stated. These are transcriptions of the netlist lines, not conceptual
drawings. The authoritative form is the generated listing.

### Level 4 — timing (measured waveforms of the frozen circuit)

Figures:
- **Source:** cut from the transistor-level verification run of the frozen design at TT
  (`scripts/v23/wave23.py` → `results/v2.3/waves/wave23_tt.npz`; drawn by `scripts/v23/fig23w.py`).
- **Circuit:** 64 rows × 4 columns + 60 virtual WL columns, W5, frozen schedule.
- **Traces:** control nets as seen by the columns (after the buffers), far-end wordlines, bitlines with the local
  Vref, then SA outputs, F, R, RES, CAR, TAG and the destination cells.

| diagram | figure |
|---|---|
| normal SRAM write | ![write](fig/v23_t_write.svg) |
| normal SRAM read (external) | ![read](fig/v23_t_read.svg) |
| OP Boolean + fused write (sense → write) | ![logic](fig/v23_t_op_logic_fused.svg) |
| OP arithmetic + fused write | ![add](fig/v23_t_op_add_fused.svg) |
| carry propagation (two chained adds) | ![carry](fig/v23_t_carry_chain.svg) |
| conditional writeback (READ → row under TAG) | ![cond](fig/v23_t_conditional_wb.svg) |
| local-register transfer (CAR → row) | ![local](fig/v23_t_local_store_car.svg) |

Measured phase timing (TT, from the same waveforms; `results/v2.3/fig23w_tt.json`):

| diagram | window (ns) | WL far end on / off after the enable edge (ps) | enable off → SAE (ps) | WL far end at SAE (mV) | min \|line − Vref\| at SAE (mV) |
|---|---|---|---|---|---|
| write | 2.55 | wl5 276 / 293; wlr5 276 / 293 | – | – | – |
| read | 4.2 | wl17 270 / 292; wlr17 270 / 292 | 646 | wl17 -0.0; wlr17 -0.0; min |line − Vref| 267.5 | 267.5 |
| op_logic_fused | 5.95 | wl0 270 / 292; wlr63 275 / 292; wl10 3720 / 4243 | 646 | wl0 -0.0; wlr63 -0.0; wl10 -0.0; min |line − Vref| 267.0 | 267.0 |
| op_add_fused | 6.05 | wl0 270 / 292; wlr63 273 / 292; wl13 3820 / 4342 | 646 | wl0 -0.0; wlr63 -0.0; wl13 -0.0; min |line − Vref| 267.3 | 267.3 |
| carry_chain | 12.1 | wl0 270 / 292; wlr63 273 / 292; wl5 6320 / 6342; wlr6 6320 / 6342 | 646 | wl0 -0.0; wlr63 -0.0; wl5 -0.0; wlr6 -0.0; min |line − Vref| 267.3 | 267.3 |
| conditional_wb | 5.95 | wl63 274 / 292; wlr63 273 / 292; wl17 3727 / 4243 | 645 | wl63 -0.0; wlr63 -0.0; wl17 -0.0; min |line − Vref| 269.5 | 269.5 |
| local_store_car | 3.25 | wl16 278 / 293; wlr16 281 / 293 | – | – | – |

## 4. Instruction set (frozen)

### 4.1 Encoding

- **Abstract operation identifiers**, as used by `cim/v23/model.py` and the interface (§5):
  - `cmd_op`: NOP 0, WRITE 1, OP 2, READ 3, LOCAL 4, STORE_CAR 5, RESET 6;
  - `cmd_mode` (OP): logic 0, add 1, sub 2, cmp 3, tag 4;
  - `cmd_target` (READ): out 0, tag 1, row 2;
  - `cmd_mask_src`: ALL 0, CMD 1, TAG 2;
  - LOCAL `cmd_ldest`: CAR 0, TAG 1; `cmd_lsrc`: 0, 1, CAR (2).
- **`fn`:** a 4-bit truth table, F(A, B) = fn[2A + B]. Named functions: AND 1000, OR 1110, XOR 0110, XNOR 1001,
  NAND 0111, NOR 0001, ANDN (A·¬B) 0100, ORN 1101, NANDN 1011, A 1100, ¬A 0011, B 1010, ¬B 0101, ZERO, ONE.
- **Operands:** a row is a 64-bit word, one bit per column (lane). Kernels are bit-serial, LSB first.

### 4.2 Instructions

All latencies are in ticks (`spec.json`; 50 ps in SG13G2 at every corner). "Masks" gate memory writes only. Sensing,
CAR and TAG updates happen in every lane.

| instruction | sources | destination / effect | row requirements | registers read | registers modified | conditional | memory side effect | ticks | fused semantics | aliasing | initialization | completion |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **NOP** | – | – | – | – | – | – | – | 4 | – | – | – | response |
| **WRITE d, data, mask** | data[63:0] | M[d] ← data | d < 64 | TAG (if mask = TAG) | – | mask ALL / CMD / TAG | row d (enabled lanes) | 51 | – | – | TAG if mask = TAG | written cells full rail, WL off (< 10 % VDD) at the end |
| **OP a, b, fn, logic, dest = d, mask** | M[a] (port A), M[b] (port B) | M[d] ← F(A, B) | a ≠ b; d any (may equal a or b) | TAG (if mask = TAG) | (RES, internal) | mask on the write | row d | 119 | staged: sensing completes, RES captured, then precharge and write of d in the same command | d = a or b allowed (sensing ends before the write precharge) | – | as WRITE |
| **OP a, b, add / sub, dest = d, mask** | M[a], M[b], CAR | M[d] ← A ⊕ B′ ⊕ CAR; CAR ← maj(A, B′, CAR); B′ = B (add) / ¬B (sub) | a ≠ b | CAR, TAG | CAR (all lanes) | mask on the write only | row d | 121 | as above (+ t_carq) | as above | CAR (LOCAL CAR ← 0 for add, ← 1 for sub at the LSB) | as WRITE; CAR valid |
| **OP a, b, logic / add / sub** (no dest) | M[a], M[b] (CAR) | result discarded; CAR updated (add / sub) | a ≠ b | CAR | CAR | – | none | 84 / 86 | not fused | – | CAR | registers settled (k_sense) |
| **OP a, b, cmp** | M[a], M[b], CAR | CAR ← maj(A, ¬B, CAR) (A ≥ B chain) | a ≠ b | CAR | CAR | – | none | 86 | – | – | LOCAL CAR ← 1 at the LSB | CAR settled |
| **OP a, b, fn, tag** | M[a], M[b] | TAG ← F(A, B) | a ≠ b | – | TAG | – | none | 84 | – | – | – | TAG settled |
| **READ a, inv, out** | M[a] | response data ← M[a] ⊕ inv | – | – | (RES) | – | none | 84 | – | – | – | data in the response |
| **READ a, inv, tag** | M[a] | TAG ← M[a] ⊕ inv | – | – | TAG | – | none | 84 | – | – | – | TAG settled |
| **READ a, inv, row = d, mask** (MOVE) | M[a] | M[d] ← M[a] ⊕ inv | d any (may equal a) | TAG (if mask = TAG) | (RES) | mask | row d | 119 | staged sense → write | d = a allowed | TAG if masked | as WRITE |
| **LOCAL CAR ← 0 / 1** | – | CAR ← const | – | – | CAR | – | none | 31 | – | – | – | CAR settled (k_local) |
| **LOCAL TAG ← 0 / 1 / CAR** | (CAR) | TAG ← const / CAR | – | CAR | TAG | – | none | 31 | – | – | – | TAG settled |
| **STORE_CAR d, mask** | CAR | M[d] ← CAR | – | CAR, TAG | (RES) | mask | row d | 65 | LOCAL RES ← CAR fused with a write (t_wsu 2) | – | CAR | as WRITE |
| **RESET** | – | CAR ← 0, TAG ← 0 | – | – | CAR, TAG | – | none | 62 | = LOCAL CAR ← 0 ; LOCAL TAG ← 0 (the column has no clear net) | – | – | both settled |

Error responses (status, **no state change**):

| status | condition |
|---|---|
| OPCODE | unknown operation |
| ADDR | row ≥ 64 |
| SAME_ROW | OP with a = b (use READ for a single-row access) |
| MASK | malformed mask, or a mask on a command without a write |
| MODE | dest with cmp / tag, unknown mode or fn, bad LOCAL dest / src |
| DATA | model API only: write-data width ≠ 64; cannot occur on the fixed-width bus |

### 4.3 Removed and unsupported, with recovery sequences

| removed / unsupported | why | equivalent with frozen instructions |
|---|---|---|
| OPR f(RES, M[b]) (RES as operand) | `amux21` removed | write the intermediate to a scratch row (fused OP → row t), then OP t, b. expr: 240 vs 221 ticks per bit |
| WB d (separate write of RES) | RES is not architectural after a command | OP … dest = d / READ … row = d / STORE_CAR d |
| single-port READ (A1 `read_single`) | needs amux21 | READ (both ports): same result, more bitline energy (§4 of the PPA report) |
| LOCAL RES ← x | RES is not architectural | STORE_CAR d (CAR → row); a constant row via WRITE |
| LOCAL CAR ← CAR | meaningless | – |
| OP a, a | one row per port | READ a (fn = A or ¬A only); F(A, A) for other fn via READ + LOCAL |
| add-polarity compare (V2.1 `cmp`) | not needed | cmp (A + ¬B + CAR) with swapped operands gives ≤ / ≥ |
| A > B, A ≤ B, A < B | – | A ≥ B = cmp(a, b) with CAR ← 1; A > B = ¬(B ≥ A): cmp(b, a), then use ¬CAR via STORE_CAR + READ NOT → TAG |
| signed compare | – | cmp with the operands swapped at the MSB step (offset-binary); `model.compare_ge(signed=True)` |
| equality | – | XOR rows into a scratch row and reduce, or two compares (≥ both ways) with TAG / CAR |

### 4.4 Model conformance (`scripts/v23/model23_check.py` → `results/v2.3/model23_check.json`)

| check | result |
|---|---|
| model self-test (add, sub, cmp, ANDN, select, max, mul8, in-place accumulate, 5 error cases) | pass |
| the 32 A2 workload streams of the PPA comparison, translated to the frozen ISA and executed on the model | 32 / 32: final memory, CAR and TAG equal the V2.1 functional machine; 0 rejected commands |
| model latency vs the A2 PPA latency | 32 / 32 equal |
| model energy (spec.json) vs the A2 PPA energy | 32 / 32 equal (< 0.1 %) |
| model vs circuit, verify23 program (26 SPICE commands → model instructions) | every architectural command: memory / CAR / TAG equal the golden states that SPICE matched at SS / TT / FF |
| model vs circuit, verify23x program (ISA-coverage supplement) | same; SPICE result in §6 |
| unit tests (`tests/test_v23_model.py`, 8 tests) | pass |

Executable examples, the initial regression suite for the RTL:
- **Sources:** `cim/v23/examples.py` → `cim/v23/regression.json`. Each example records its commands, expected
  results, ticks and energy.

| example | commands | ticks | energy (pJ, 64 lanes) |
|---|---|---|---|
| add8 | 9 | 999 | 166.5 |
| add16 | 17 | 1967 | 332.3 |
| sub8 | 9 | 999 | 186.1 |
| cmpu8 / cmps8 | 9 | 719 | 141.3 |
| cond_add8 (TAG-predicated update) | 10 | 1083 | 183.1 |
| select8 | 18 | 2072 | 336.6 |
| mul8 (8 × 8 → 16) | 104 | 10000 | 1627.4 |
| acc8x16 (8 in-place accumulations) | 136 | 15736 | 2658.4 |

## 5. External interface (frozen)

The interface is independent of the analog implementation. It carries commands and responses, and nothing names a
sense amplifier, a reference, a wordline or a window.

| signal | dir | width | meaning |
|---|---|---|---|
| clk, rst | in | 1, 1 | controller clock; synchronous reset |
| cmd_valid / cmd_ready | in / out | 1 / 1 | command handshake (transfer when both high) |
| cmd_id | in | 8 | tag returned with the response |
| cmd_op | in | 3 | NOP, WRITE, OP, READ, LOCAL, STORE_CAR, RESET |
| cmd_fn | in | 4 | truth table (OP logic / tag) |
| cmd_mode | in | 3 | logic, add, sub, cmp, tag |
| cmd_a, cmd_b | in | 6, 6 | source rows (port A, port B) |
| cmd_dest_en, cmd_d | in | 1, 6 | destination row (OP, READ → row, WRITE, STORE_CAR) |
| cmd_target | in | 2 | READ: out / tag / row |
| cmd_inv | in | 1 | READ polarity |
| cmd_ldest, cmd_lsrc | in | 1, 2 | LOCAL: CAR / TAG; 0 / 1 / CAR |
| cmd_data | in | 64 | write data |
| cmd_mask_src, cmd_mask | in | 2, 64 | ALL / CMD / TAG; command mask |
| rsp_valid / rsp_ready | out / in | 1 / 1 | response handshake |
| rsp_id, rsp_status, rsp_data | out | 8, 3, 64 | tag; OK / OPCODE / ADDR / SAME_ROW / MASK / MODE; READ → out data (0 otherwise) |
| busy | out | 1 | a command is in flight |

Rules:
- **Acceptance:** `cmd_ready` is high only when no command is in flight and no response is waiting. A command is
  accepted on `cmd_valid && cmd_ready`, and its fields are sampled then.
- **No overlap:** exactly one command is in flight. Commands execute in acceptance order, and each produces exactly
  one response.
- **Backpressure:** a response holds until `rsp_ready`. While it is held, `cmd_ready` stays low. There is no queue
  in the macro; a controller may add one outside.
- **Completion:** the response is issued after the command's last tick (§4.2 latency). At that point every effect
  is complete and stable: memory written to full rail, WL off, registers settled. This is the strict end-of-window
  criterion verified at transistor level.
- **Consistency:** strictly sequential. A command sees all effects of every earlier command, with no forwarding
  hazards (fused staging is internal to one command).
- **Local-state persistence:** CAR and TAG persist across commands until changed by OP (add / sub / cmp / tag),
  READ → tag, LOCAL, RESET or rst. RES is not architectural.
- **Reset:** `rst` puts the controller in idle and then executes RESET (CAR, TAG ← 0; 62 ticks) before raising
  `cmd_ready`. Memory is not cleared and is undefined after power-up.
- **Aliasing:** OP a ≠ b is required (SAME_ROW otherwise). The destination may equal a source (OP, MOVE): the sense
  part completes before the write precharge. A TAG-masked write uses TAG as it was at the start of the command; none
  of the write-producing commands changes TAG.
- **Fused-operation restrictions:**
  - only OP (logic / add / sub) and READ → row carry a destination;
  - cmp and tag modes cannot have one;
  - the write part cannot be issued alone (no WB instruction).
- **Errors:** an error response changes no state and takes the NOP latency.

Parameterized timing and energy model (`cim/v23/spec.json`, loaded by `cim.v23.model.load_spec()`):

| field | meaning |
|---|---|
| `tick_ps` | implementation parameter: 50 ps in SG13G2, the same at SS / TT / FF |
| `latency_ticks` | per latency class (§4.2) |
| `energy_pJ` | per energy key (instruction × mode × masked): 64 × 64 bank at TT [A from M], schematic level, one data pattern per class |
| provenance | `source`, `not_measured_on_A2` (OP → tag priced as the OP logic sense part, LOCAL TAG ← 0 / 1 as LOCAL CAR ← 0 / 1, RESET = 2 × LOCAL CAR ← 0) |

Assumptions for the system RTL:
- The RTL should depend on ticks, not on a clock frequency. A different `tick_ps` or energy table, for example
  after V2.4 extraction, replaces the file and changes nothing else.
- Energies are TT values. SS / FF energies are not characterized.

## 6. Verification status

| item | status | evidence |
|---|---|---|
| frozen design: 64 rows × 4 columns + 60 virtual WL columns, 26-command program (every command class, fused pairs back to back, operands at rows 0 / 63, masked / TAG-masked writes, in-place) | **PASS SS / TT / FF**: 0 strict failures, 0 harness mismatches; margin 205 / 267 / 282 mV vs G 115 / 135 / 154 mV | `verify23_i21_*.json`, `v23_instruction_timing_contract.md` §3 [Sch] |
| ISA coverage supplement (OP → TAG, READ NOT → TAG, LOCAL TAG ← 1 / 0 / CAR, TAG-masked fused add, TAG- and command-masked STORE_CAR, masked fused logic, inverted MOVE, OP without destination, in-place add, external reads) | **PASS SS / TT / FF**: 0 strict failures, 0 harness mismatches; margin 200 / 267 / 281 mV vs G 115 / 135 / 154 mV | `verify23x_i21_*.json` [Sch] |
| reproducibility: verify23 re-run with waveforms kept | identical outcome at SS / TT / FF: 0 strict failures, margin 205.3 / 267.0 / 281.5 mV (stored 205.3 / 267.0 / 281.5), disturb 0.121 / 0.154 / 0.214 V | `wave23_*.json` [Sch] |
| W5 row control at 64 rows | t_on / t_off 509 / 531 ps (SS), 250 ps pulses pass, 0.4 ps skew | `v23_wordline_control_optimization.md` [Sch] |
| LOCAL / sense completion with the 64-column control tree (k 16 / 8) | 0 failures at SS / FF on 16 × 64 arrays | `contract21_i21fb_{ss,ff}_l16_s8.json` [Sch] |
| SA offset | σ 30.7 / 37.2 / 43.9 mV (100 samples per corner); no yield claim | `sa23_mc.json` [MC] |
| functional model, ISA kernels, regression examples | pass; 160 / 160 workload results correct | §4.4 [F] |
| standby (idle) power of the simulated circuit | **not measured in V2.3.** The 0.3 ns idle tail of the verification runs is still dominated by settling currents (it gives SS > FF, which leakage cannot), so it is not a standby figure. Reference: V2.2 E4 measured the 64 × 64 I+ bank standby at FF 125 °C as 77 µW. A proper standby measurement is a V2.4 item | `wave23_*.json` [Sch] |
| 64 × 64 full array, layout, extracted parasitics | **not done (V2.4)** | §7 |

## 7. Limitations (carried to V2.4 / V3)

- **No complete 64 × 64 transistor-level run.**
  - The 64-row loading is verified on 64 × 4 + 60 virtual WL columns.
  - The 64-column control tree items (RES ← CAR completion, CAR-in-ADD setup) come from the 16 × 64 arrays.
  - `t_carq = 2` is confirmed on the reduced circuit only.
  - The reduced-circuit pass is **not** a full-array verification.
- **No layout, no extraction.** Wire values are estimates (`parasitics.json`, ±50 % on C). The Metal2 shields
  between bitline pairs are a layout requirement (V2.2 E1).
- **Vref generator idealized.** The 20 mV Vref-error allowance in G is assumed, not measured.
- **Controller / timing generator not simulated.** Its energy is excluded.
- **Guard from 100-sample MC** (σ ±7 %). No manufacturing-yield claim.
- **Energies are TT, schematic level, data dependent.** PPA ratios are the meaningful quantity.
- **Not updated:** the V2 RTL controller (`rtl/cim_ctrl.sv`) does not yet implement the V2.3 ISA. That is V3
  track B.
