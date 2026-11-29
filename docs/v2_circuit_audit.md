# V2 circuit audit: architecture I as built

This audit reviews the validated selected design (branch `cim-v2-arch-i`, commit `f072842`) as built in the netlists, the RTL and the Python model. It does not change the design.

Measured energy is in [v2_energy_area_audit.md](v2_energy_area_audit.md). The comparison against conventional SRAM and ALUs is in [v2_conventional_comparison.md](v2_conventional_comparison.md).

**Evidence labels used in all audit documents:**

| Label | Meaning |
|---|---|
| **TL-measured** | transistor-level ngspice, SG13G2 PSP models, estimated wire parasitics (no extraction) |
| **RTL synthesis** | Yosys / abc with the SG13G2 Liberty; cell area only, no placement or routing |
| **Library data** | PDK Liberty, LEF/GDS or datasheet values |
| **Analytical** | analytical estimate |
| **Extrapolation** | scaling of measured data beyond what was simulated |
| **Hypothesis** | unverified hypothesis |

## 1. Verification of the reported baseline

| Reported value | Verified | Source / note |
|---|---|---|
| Split-wordline 6T, BL / BLB independent sensing | yes | `sram6t_split`: left access device on `wll` (BL, node q), right on `wlr` (BLB, node qb), same six devices and sizes as `sram6t` |
| Full-VDD wordline | yes | `vwl = VDD`. The dual-level driver `wldrv_dual` is kept, but both of its pull-ups now go to VDD. |
| Vref = 0.70 × VDD | yes | external pin → 200 Ω → 20 Ω per column tap with a 2 × 2 µm NMOS decap |
| t_dev 26 ticks, t_sa 28 ticks | yes | `PREMC_TDEV=26`, `PREMC_TSA=28`, tick 50 ps (`Opts.tick`) |
| Two-row operation 4.0 ns | yes | 80 ticks: IDLE/DEC 3 + PRE 12 + PREOFF 1 + WL 26 + SAE 28 + CAP 1 + REL 4 + GAP 4 + RESP 1 (corrected in V2.1, verified against the RTL trace `results/v2.1/regression/controller_tick_breakdown.txt`). The measured command window is 4.00 ns. |
| TT command energy about 1.283 pJ | yes, **with a qualification** | 1283.4 fJ is the first two-row command (`LOGIC AND`) of the characterization program, all rails, on the **16 × 4 macro whose wordlines carry 64 columns of load** (4 explicit + 60 virtual). It is not a per-column or per-array figure (§4). |
| Minimum result-latch setup slack 202 ps | yes | `validate_prim9_I3.json` (+202.2 ps, SS 1.08 V −40 °C, kernel program); 45-PVT worst sequence +208.9 ps |
| Maximum storage disturbance 204 mV | yes | `validate_perturb_I3.json`, VWL +30 mV at FF 1.32 V 125 °C; nominal 45-PVT maximum 0.196 V |
| Bitline scalability 128 rows | **only partly** | A single representative column (`splitcol.py rows`) meets the 149 mV split within the t_dev budget up to 128 rows at TT/SS/FF. That time is measured from the wordline-driver **input**, while t_dev also contains the row-decoder delay (measured in [v2_scalability_audit.md](v2_scalability_audit.md)). The macro generator cannot build more than 64 rows: row gates exist for at most 3 predecode groups. |
| Fully simulated width: four columns | yes, **with a correction** | 4 column units are instantiated. The wordline load is always 64 columns (lumped virtual columns). Control lines (SAE, strobes, selects, precharge) are loaded with only the 4 explicit columns. |
| All deterministic tests pass | yes | Re-run in this audit: Python 63/63, RTL 10/10. The instrumented energy runs reproduce the validated energies exactly, with 0 mismatches. |

## 2. Block diagram (one subarray, as simulated)

```
 controller (rtl/cim_ctrl.sv, synthesized, NOT in the SPICE energy)   timing adapter (ideal, 50 ps tick)
        │ valid/ready command port                                     │
        ▼                                                              ▼
 ┌─────────────┐ pchb sae ck_res ck_car ck_tag clr sel_{and..sum} we wsrc mtag wmode pair both aen ben
 │ control-line│──────────────────────────────────────────────────────────────────────────────┐
 │ buffers     │ (cbuf / cbufi: 2-3 inverter stages, final 0.6/1.2 um, sized for 4 columns)      │
 └─────────────┘                                                                                │
 address A, B ─► 2-bit predecoders (pdec2) ─► per row: XRS (port A [+ B]) ─► wldrv_dual ─► wl<r>   (left)
                                                       XRR (A·both, B)   ─► wldrv_dual ─► wlr<r>  (right)
 ┌──────────────────────────── array: R rows x C columns of sram6t_split ────────────────────────┐
 │  cell(r,c): q ── AX1(wl<r>) ── BL<c>        qb ── AX2(wlr<r>) ── BLB<c>                         │
 └───────────────────────────────────────────────────────────────────────────────────────────────┘
 per column c (column_unit_v2r, 213 T):
   BL ─┬─ precharge/equalize (3 PMOS, rail Vdd) ─┬─ BLB
       ├─ SA1: StrongARM(BL vs Vref) → sa1o      │
       │                       SA2: StrongARM(BLB vs Vref) → sa2o
       └─ write driver (2 tri-state inverters)───┘
   operand conversion (pair):  s_and = sa1o · ¬(pair · sa2o)      s_nor = sa2o · ¬(pair · sa1o)
   full adder:  x = NOR(s_and, s_nor) ; sum = x ⊕ CAR ; cout = s_and + x·CAR
   function select: 7:1 TG mux {s_and, s_nor, ¬s_nor, ¬s_and, x, ¬x, sum} → buffer → f
   RES ← f (ck_res)   TAG ← f (ck_tag)   CAR ← cout·¬clr (ck_car)
   masked write: data = wsrc ? ext : RES ; enable = we · (mtag ? TAG : xm)
```

## 3. Component review

The columns of each table below:
- **T:** transistor count, from `scripts/v2/count_devices.py`.
- **Sizing:** W/L in µm; L = 0.13 µm unless noted.
- **Area:** analytical, foundry-density based (§8 of [v2_energy_area_audit.md](v2_energy_area_audit.md)).
- **Energy:** the measured per-component value for one `ADD_BIT` at TT, on the 16 × 4 macro (4 columns), from `characterization/audit_energy_breakdown.csv`.

### 3.1 Split-wordline bitcell (`sram6t_split`)

| Item | Value |
|---|---|
| Topology | 6T: cross-coupled inverters (PU 0.15, PD 0.30) + two NMOS access devices (0.15), each on its own wordline |
| T / area | 6 T. Foundry tile 3.50 µm² incl. taps; split cell **1.00–1.20 × tile (analytical, no layout)**. |
| Hold | normal 6T, VDD |
| Read | `READ`, single-row `LOGIC`, `MOVE`, and the source of `TAG_SET` with one row: **both** wordlines of the row (port A drives `wl` and, through `aen·both`, `wlr`), so it is a conventional differential read with BL = q, BLB = qb |
| Two-operand access | `wl<a>` (left device of row a) and `wlr<b>` (right device of row b): BL follows a, BLB follows ¬b. One cell per bitline, so there is no cell-to-cell contention. |
| Write | both wordlines of the destination row at VDD, while the write drivers force BL/BLB |
| Limitations | Single-sided access is read-disturb-limited, since the access node is fed from a precharged bitline: 0.138 V at TT, 0.19 V at FF 125 °C (4 columns, `splitwl_scale.json`). The cell has no layout. The second wordline track and its coupling to the cell nodes are unverified. |

### 3.2 Wordline driver (`wldrv_dual`, two per row)

| Item | Value |
|---|---|
| Topology | input inverter, 2 NAND2 (mode select), two PMOS pull-ups (VDD and VWL; for I both = VDD), one NMOS pull-down |
| T / sizing | 15 T; final PMOS 3.0 µm, NMOS 1.5 µm |
| Signals | `rs<r>` / `rsr<r>` (row gate) → `wl<r>` / `wlr<r>`; `wmode` |
| Timing | 50 % at the far end: 123 ps (4 columns) → 185 ps (64) → 242 ps (128) → 360 ps (256) at SS 1.08 V −40 °C (`splitwl_scale.json`) |
| Energy | 276 fJ per ADD (two lines, 64-column load), 21 % of the 16 × 4 command |
| Limitations | Two drivers per row; for I the dual-level stage is redundant (VWL = VDD), and an opportunity is noted in [v2_bottleneck_analysis.md](v2_bottleneck_analysis.md) |

### 3.3 Row selection

| Item | Value |
|---|---|
| Topology | static 2-bit predecoders (`pdec2`: 2 inv + 4 NAND3 + 4 inv, 36 T) per port and group; per row two gates, `XRS` (A-port lines·aen, or B lines·ben) and `XRR` (A-port lines·aen·both, or B lines·ben), each `rowselNe` (16 T at 16 rows) |
| T | 144 T of predecoders (16 rows, two ports); 2 × 16 T of row gates per row |
| Timing | Predecode is static: only the enables `aen` / `ben` / `aen·both` are on the timing path. The decoder delay is part of t_dev (measured in [v2_scalability_audit.md](v2_scalability_audit.md)). |
| Energy | 178 fJ per ADD (14 %) |
| Limitations | `rowsel4e` (> 64 rows) does not exist; the dual-port A/B gating doubles the row gates against a conventional decoder |

### 3.4 Bitline precharge (`precharge`)

| Item | Value |
|---|---|
| Topology | two 0.6 µm PMOS to VDD + 0.3 µm equalizer, active-low `pchb` |
| T / area | 3 T, about 10 µm² |
| Timing | PRE 12 ticks (600 ps) |
| Energy | 45 fJ per ADD for 4 columns (11 fJ / column). It pays back the previous command's bitline swing (development or write). |
| Limitations | The bitline overshoots VDD by 20–92 mV at SAE (precharge-off and wordline coupling), which inflates the reported high-side guard ([v2_pre_mc_report.md](v2_pre_mc_report.md), margin audit) |

### 3.5 Reference (`vref_tap`)

| Item | Value |
|---|---|
| Topology | external Vref pin (ideal source: **no on-chip generator**) through 200 Ω, then 20 Ω per column, with a 2 × 2 µm NMOS-gate decap at every tap |
| Energy | 8 fJ per command (kickback recharge of the decaps); generator energy not included |
| Limitations | A real generator (resistor ladder or LDO) and its static current are not modelled. Reference noise is not modelled. |

### 3.6 Sense amplifiers (2 × `sense_amp`)

| Item | Value |
|---|---|
| Topology | StrongARM latch: NMOS input pair 1.0 µm, tail 2.0 µm, cross-coupled 0.5 µm, four 0.3 µm reset PMOS, two output inverters |
| T | 15 T each, 30 per column |
| Signals | SA1: BL vs Vref → `sa1o`; SA2: BLB vs Vref → `sa2o`. Outputs are (0, 0) during reset and rise monotonically after SAE. |
| Timing | resolution 361–400 ps at SS 1.08 V −40 °C on the worst path |
| Energy | 93 fJ per ADD (23 fJ / column) |
| Limitations | Single-ended sensing against a shared reference: offset plus reference error must stay below the 149 mV deterministic guard, which is not statistically verified (no Monte Carlo). An unresolved SA (low common mode) reads as 0, a failure mode found in run 1. |

### 3.7 Operand polarity conversion (I only)

| Item | Value |
|---|---|
| Topology | `s_and = sa1o·NAND(pair, sa2o)` and `s_nor = sa2o·NAND(pair, sa1o)`: 4 NAND2 (0.6 / 0.6) + 2 inverters (r: 0.6 / 1.2) |
| T | 20 T |
| Function | `pair` = 1 (two rows): s_and = A·B, s_nor = ¬A·¬B. `pair` = 0 (one row or no row): s_and = SA1, s_nor = SA2, which preserves the V2 virtual operands (0, 0) and (1, 1). |
| Energy | 42 fJ per ADD (10.6 fJ / column), and **110 fJ on a single-row READ**, where the conversion has no function to perform |
| Limitations | It sits on the critical path (SA → s_and → x). This is the timing problem fixed by the r resizing. |

### 3.8 Boolean logic and full adder (`full_adder_r`, `funcsel`)

| Item | Value |
|---|---|
| Full adder topology | x = NOR(s_and, s_nor) (NMOS 0.9 µm, PMOS 1.2 µm) = A ⊕ B; sum = XOR2(x, CAR) (NOR2 + AOI21); cout = ¬AOI21(x, CAR, s_and) |
| Function select | 3 inverters (¬s_and, ¬s_nor, ¬x) + 7 select inverters + 7 transmission gates into one node + 2-inverter buffer |
| T | FA 22 T; function select 38 T |
| Energy (ADD) | FA 101 fJ, function select 60 fJ (4 columns) |
| Observation | **The full adder evaluates on every sense command** (AND, OR, READ, CARRY_GET) because x, sum and cout are combinational functions of s_and / s_nor / CAR: 148 fJ of full-adder switching on a READ (4 columns). This is unnecessary switching (§5 of [v2_bottleneck_analysis.md](v2_bottleneck_analysis.md)). |

### 3.9 RES, CAR and TAG latches

| Item | Value |
|---|---|
| Topology | static master-slave transmission-gate D flip-flops (`dff`, 18 T); CAR adds an inverter + NOR2 (carry clear) |
| T | 60 T per column |
| Timing (45 PVT, `latch_timing.json`) | setup ≤ 172 ps (rising data) / 87 ps (falling); hold ≤ −11 ps; strobes 0.5 ns wide; clock slew ≤ 154 ps |
| Energy | 100 fJ per ADD (25 fJ / column) |
| Function | RES ← f, TAG ← f, CAR ← cout·¬clr |

### 3.10 Masked writeback (`write_driver_masked`)

| Item | Value |
|---|---|
| Topology | data mux2 (ext / RES), enable mux2 (xm / TAG), NAND2 + inverter (`wen = we·en`), two tri-state inverters (1.0 / 2.0 µm) per bitline pair |
| T | 40 T (26 T of control at the logic rail, 14 T of drivers at Vddw) |
| Timing | WWL 20 ticks (1.0 ns); the WRITEBACK command takes 2.10–2.15 ns |
| Energy | writeback circuitry 123 fJ per WRITEBACK (4 columns); the whole WRITEBACK command is 1227 fJ (16 × 4) |
| Masking | Masked-off columns are half-selected: the drivers are tri-stated and the bitlines float at the precharge level. Retention is checked in every run. |

### 3.11 Control lines and timing generation

| Item | Value |
|---|---|
| Topology | 19 buffered control lines (`cbuf` 2-stage, final inverter 0.6 / 1.2 µm; `cbufi` 3-stage for `pchb`), plus `aen` / `ben` (1.2 / 2.4 µm) and the `aen·both` gate |
| Timing generation | **ideal:** the RTL controller emits per-tick pin states; a PWL adapter stretches strobes to 0.5 ns. The 50 ps tick needs a phase clock or delay-line generator that **has not been designed**. |
| Energy | 387 fJ per ADD (29 %), the **largest single item** on the 16 × 4 macro. The buffers drive only 4 columns of load (§3 of [v2_scalability_audit.md](v2_scalability_audit.md)). |
| Controller | synthesized cell area 13 005 µm² (16 × 4) / 27 622 µm² (64 × 64) (RTL synthesis). Its energy is **not** in any measurement. |

### 3.12 Controller and instruction execution

- **Command protocol:** one command at a time (valid/ready). Each command is expanded into micro-cycles: sense, write or latch. The next command is accepted only after the response. There is **no pipelining or overlap** between commands.
- **Micro-cycle per command:**
  - **sense:** READ, LOGIC, ADD_BIT, CARRY_GET, CARRY_SET 1, TAG_SET CARRY / LOGIC;
  - **write:** WRITE, BROADCAST, WRITEBACK;
  - **latch:** CARRY_SET 0, TAG_SET ZERO / ONE, RESET;
  - **sense then write:** MOVE.
- **Timing (measured):**

| Micro-cycle | Ticks | Time |
|---|---|---|
| Sense | 80 | 4.0 ns |
| Write | 42–44 | 2.1–2.2 ns |
| Latch | 32 | 1.6 ns |
| MOVE | – | 6.0 ns |

**Command timing diagram (two-row sense, ticks of 50 ps):**

```
tick  0  3          15 16                  42                    70 71  75   79 80
pchb  ‾‾‾\__________/‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾   (precharge active low)
wl_a/wlr_b ________________/‾‾‾‾ 26 ticks ‾‾‾‾‾\___________________________________   (+ decoder delay)
sae   __________________________________________/‾‾‾‾‾‾‾ 28 + 1 + 4 ticks ‾‾‾‾\_____
ck_res/ck_tag _________________________________________________________/‾\_________   (tick 70; 0.5 ns pulse)
ck_car ___________________________________________________________/‾\_______   (tick 72, mid-REL; ADD_BIT)
      IDLE/DEC   PRE    PREOFF   WL (t_dev)        SAE (t_sa)         CAP REL   GAP+RESP
```

*(Corrected in V2.1 against the RTL trace: REL and GAP are t_gap = 4 ticks each, with 3 ticks of accept/decode before PRE and 1 tick of response.)*

**Write micro-cycle:** IDLE/DEC 3 → PRE 12 → PREOFF 1 → WEN 1 → WWL 20 (both wordlines of the destination at VDD) → WOFF 1 → GAP 4 + RESP 1 = 43 ticks (2.15 ns) *(corrected in V2.1; previously given as GAP 6)*.

## 4. What executes where

| Operation | In the cell and bitlines | In the column periphery |
|---|---|---|
| READ, single-row LOGIC | conventional differential read (q on BL, qb on BLB) | SA, conversion (pass-through), function select, RES |
| Two-row LOGIC, ADD_BIT | **two independent single-ended reads**: row a on BL, row b on BLB, at the same time. **No logic happens on the bitlines.** | AND / NOR in the operand conversion; XOR, SUM, COUT in the full adder; selection; RES / CAR |
| CARRY_GET, CARRY_SET 1, TAG_SET CARRY | nothing (precharged bitlines, no wordline) | the SAs give the virtual (1, 1); the full adder passes CAR |
| WRITE, WRITEBACK, BROADCAST | conventional write (both access devices) | write drivers, masking |

**Classification.** In architecture A, AND and NOR are formed on the bitlines: two cells share a bitline (wired AND / NOR). That is bitline computing.

In architecture I, each bitline carries exactly one cell. **No computation happens in the array**; the array provides two independent operands in one access. All logic and arithmetic is per-column digital logic placed at the sense amplifiers.

Architecture I is therefore best classified as **tightly coupled (pitch-matched) near-memory digital processing with simultaneous dual-row operand access**. It is a digital-CIM-style column datapath, bit-serial, one 1-bit ALU per column. It is **not** bitline computing.

The inherent array-level feature is that one 6T subarray delivers two different rows to the same column datapath in one access, through the two access devices. A conventional single-port 6T array needs two accesses, or two banks, for that ([v2_conventional_comparison.md](v2_conventional_comparison.md) §4).

## 5. Electrical limitations found in the review

| # | Limitation | Evidence | Kind |
|---|---|---|---|
| 1 | Control-line buffers are sized for 4 columns; SAE / strobe slew at 64–128 columns is not validated | buffers 0.6 / 1.2 µm; [v2_scalability_audit.md](v2_scalability_audit.md) | circuit (needs redesign, not done) |
| 2 | Timing generation is ideal (50 ps phase tick) | `cim_ctrl.sv` header; adapter | architectural / implementation |
| 3 | Vref and supply generation are ideal | testbench | implementation |
| 4 | The macro generator is limited to ≤ 64 rows | `arraygen.py` (rowsel ≤ 3 groups) | tooling |
| 5 | Pitch-matching: 213 T (≈ 620 µm²) of column logic per bitline pair against a 2.81 µm (or 1.07 µm) cell pitch gives a 220–580 µm tall column unit | analytical | layout risk |
| 6 | Wasted switching: the conversion, full adder and function select toggle on every sense command | [v2_energy_area_audit.md](v2_energy_area_audit.md) | circuit |
| 7 | Single-ended sensing margin is deterministic only | no Monte Carlo | statistical |
| 8 | Two drivers and two row gates per row; the dual-level stage is redundant at VWL = VDD | netlist | circuit / area |
