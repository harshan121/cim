# V2: path to a future ASIC implementation

None of this is needed to complete V2. It records how the V2 models map onto a future SG13G2 tape-out, and what would have to be done first. There is no layout, no GDSII, LEF or Liberty view, and no extracted parasitics. Nothing here is a fabrication or production claim.

## 1. Partition

| Block | Domain | V2 representation | Becomes |
|---|---|---|---|
| Controller (`rtl/cim_ctrl.sv`) | digital, synthesizable | RTL, lint-clean, verified against Python | standard-cell logic (`sg13g2_stdcell`) |
| Timing adapter | mixed | documented; modelled by the tick → PWL conversion in `scripts/v2/macro_tb.py` | phase clock or programmable delay line + strobe pulse generator (section 3) |
| Macro control decode (fsel → one-hot selects, msrc → column enables) | digital | done in the stimulus converter | a few gates inside the macro boundary |
| Row predecoder, row gates, dual-level wordline drivers | custom digital | transistor level (`spice/periphery/row_select.spice`, `wordline_driver.spice`) | custom pitch-matched row periphery |
| 6T array | custom analog | transistor level (`spice/cells/sram_6t.spice`) | custom bitcell, mirrored tiling |
| Precharge, sense amplifiers, Vref taps | custom analog | transistor level | pitch-matched column periphery |
| Column logic, latches, masked write driver | custom digital | transistor level (`spice/column/column_unit_v2.spice`) | pitch-matched column periphery (one per bitline pair) |
| Behavioral macro (`rtl/cim_macro_beh.sv`) | simulation only | X-propagating model of the pins below | replaced by the custom macro: same pins, no controller change |

## 2. Macro pin list (the controller ↔ macro contract)

These match `cim_macro_beh` port for port. All are digital and registered in the controller.

| Pin | Width | Meaning |
|---|---|---|
| `pre_en` | 1 | bitline precharge (macro drives `pchb` = not `pre_en`) |
| `wl_a_en`, `wl_a_addr` | 1, RW | port A wordline: source row A, or the destination row of a write |
| `wl_b_en`, `wl_b_addr` | 1, RW | port B wordline: source row B (two-row operations only) |
| `wl_wmode` | 1 | wordline level: 1 = VDD (write), 0 = VWL (compute / read) |
| `sae` | 1 | sense-amplifier enable |
| `fsel` | 3 | column function select: AND, NOR, OR, NAND, XOR, XNOR, SUM |
| `ck_res`, `ck_car`, `ck_tag` | 1 each | latch strobes (edge events) |
| `car_clr` | 1 | carry clear (a level, set up before `ck_car`) |
| `we`, `wsrc`, `msrc` | 1, 1, 2 | write enable; data source (RES / external); mask source (ALL / CMD / TAG) |
| `wdata`, `wmask` | COLS each | external write data and command column mask |
| `res_q` | COLS | RES latches, the read-data path |

**Supplies and references are external pins:**
- `VDD`: array and precharge.
- `VDDS`: sense amplifiers.
- `VDDP`: column logic.
- `VDDW`: write drivers.
- `VDDWL`: wordline drivers.
- `VDDC`: shared control.
- `VWL`: underdriven wordline level.
- `VREF`: sense reference.

V2 needs no on-chip regulator, bandgap or calibration. On silicon `VWL` and `VREF` would come from bench supplies, or from a resistor ladder outside the macro. They are separate pins so that both can be trimmed and characterized.

## 3. Timing constraints and the timing adapter

The controller counts phases in clock ticks (`cfg_t_pre`, `cfg_t_dev`, `cfg_t_sa`, `cfg_t_wr`, `cfg_t_gap`). The V2 characterization uses a 50 ps tick, which a synthesized SG13G2 controller cannot run at. There are two implementation options:

1. **Phase clock:** run the controller from a multi-phase clock (for example 4 × 250 ps phases from an external PLL or clock input) and count in phase units.
2. **Self-timed adapter:** run the controller at a moderate clock. Each array micro-cycle then starts a programmable delay line. The delay line generates the precharge release, wordline, SAE and strobe edges, with the delay codes taken from the `cfg_t_*` registers.

Either way, these constraints were derived and verified in V2 (`scripts/v2/macro_tb.py`, `rtl/cim_ctrl_sva.sv`):
- **Development time:** WL rise to SAE needs the characterized development time. The decoder adds about 310 ps from `wl_*_en` to WL 50 %, so `cfg_t_dev` includes it.
- **No overlap:** source and destination wordlines are never active together. The write enable rises only after at least 3 ticks with no wordline.
- **Exclusions:** no wordline, SAE or write enable while precharging; no SAE during a write; at most one wordline during a write.
- **Latch setup:** `fsel` and `car_clr` must settle before a latch strobe. Latch-only cycles therefore have a setup phase of `t_sa` ticks, and SAE stays high for `t_gap` ticks after the strobe for hold. This was found as a real failure: without the setup phase the transistor-level latch captured an unsettled `f`.
- **Strobe pulses:** strobes are edge events. The adapter emits a fixed-width pulse (0.5 ns in V2; 0.3 ns was too short for the carry flip-flop at SS / 1.08 V / 125 °C) at each strobe edge.

## 4. Initialization and readback

- **Power-up memory content is undefined.** The behavioral model holds X, and the SPICE runs start from pseudo-random cell states. Memory is never assumed to reset. Defined content comes only from writes: `BROADCAST` of 0 to every row costs one write cycle per row (`rtl_harness.clear_all`, `kernels.clear`).
- **Peripheral state is reset explicitly.** After `rst`, the controller runs an internal `RESET` through the normal latch path: RES ← 0 and TAG ← 0 through `fsel = AND` with SAE idle, and CAR ← 0 through `car_clr`. This is verified at transistor level, starting from latches that power up at 1.
- **Readback:** `READ r` returns row r on `rsp_data` through the RES latches. A full dump is one `READ` per row.

## 5. Test access (simple, for a first chip)

- The command and response interface is narrow, so a scan chain or SPI-to-command bridge can feed it directly. A BIST engine is not required.
- **Array test:** march patterns made of `BROADCAST` / `WRITE` / `READ` sequences.
- **Compute test:** the same Python programs used for RTL verification, with expected responses taken from `cim.v2.Machine`.
- **Analog observability:** `VWL` and `VREF` are pins, so the Shmoo-style plot of the V2 decision window (functional versus Vref and VWL) can be measured directly on silicon. One replica column with its bitlines routed to test pads would allow bitline-level measurement.
- **Debug:** a sticky `error` output plus a per-response error code. Illegal commands never reach the array; this is checked in RTL.

## 6. Physical-layout plan

1. **Bitcell.** Start from the device sizes used here (PD 0.30/0.13, PU 0.15/0.13, access 0.15/0.13 µm). The IHP foundry SRAM bitcell in the open PDK uses an access width of 0.30 µm. Lay out a mirrored 2 × 2 tile, then check pitch against the IHP SRAM macros.
2. **Column periphery.** Pitch-match the precharge, two StrongARM sense amps, full adder, function select, three flip-flops and masked write driver to the column pitch, or to 2× pitch with interleaving. The column unit has 193 transistors (table below), against 6 for a cell. Its width, not the array, is the main area risk. One option is to share a column unit between 2 or 4 bitline pairs through a column multiplexer, at a throughput cost.
3. **Local bitline segments:** 16 rows, chosen in V2 (BLADE-style segmentation). Taller arrays use several segments, each with its own column unit. There is no global bitline compute path.
4. **Row periphery:** pitch-matched predecoder outputs, row gate and dual-level wordline driver on each side of the array.
5. **Matching:** symmetrical sense-amplifier layout with dummies, a common-centroid input pair, and Vref routed as a shielded line with per-column decap.

## 7. DRC, LVS and parasitic-extraction plan

| Step | Tool (open source, IHP-supported) | What it checks |
|---|---|---|
| DRC | KLayout with the IHP SG13G2 rule decks (`libs.tech/klayout/tech/drc`) | layout rules, including density and antenna |
| LVS | KLayout LVS (or Netgen) against netlists generated from `spice/*.spice` | device and connectivity match, so the simulated netlists are exactly the ones laid out |
| PEX | Magic or OpenRCX (IHP rule files in `libs.tech/librelane/openrcx`) | extracted R and C for bitlines, wordlines, Vref and the SA nodes |
| Post-layout sim | ngspice + PSP models, the same scripts | replace `characterization/parasitics.json` and the virtual-row/column loads with extracted netlists, then rerun `make spice-array`, `make spice-characterize` and `make characterize` |

Every V2 electrical claim that depends on wire parasitics must be redone after PEX. That includes margins, disturbance, energy and the 16-row segment choice.

## 8. Complexity estimate (transistor counts, no area)

Counts come from `scripts/v2/arraygen.py:transistor_count` for the instantiated netlists:

| Block | Transistors |
|---|---|
| 6T cell | 6 |
| Column unit (precharge 3, 2 SAs 30, FA 22, function select 38, latches 60, masked write driver 40) | 193 |
| Row periphery per row (row gate + dual-level driver; 16 rows) | 31 |
| Representative 16 × 4 macro (cells 384, column units 772, rows 496, predecoders + buffers) | 1878 |

For a 256 × 256 bank built from 16-row segments, the transistor ratio of periphery to cells is high: one column unit (193 T) per 16 cells (96 T). This is the main efficiency trade-off of 16-row segmentation, and the reason the layout plan considers sharing column units. The SG13G2 standard-cell library (`sg13g2_stdcell`) can implement the controller. *(Corrected in the circuit audit:)* the controller has since been synthesized with Yosys/abc and the SG13G2 Liberty (`scripts/v2/synth_check.py`): 13 005 / 27 622 / 68 690 µm² of cell area at 16 × 4 / 64 × 64 / 256 × 256. This is RTL synthesis only, without placement or routing. The RTL is lint-clean with Verilator `-Wall` and uses only synthesizable constructs.

## 9. Addendum: selected architecture I (circuit audit)

The partition, pin list and plans above were written for architecture A. They differ for the selected architecture I (see [v2_circuit_audit.md](v2_circuit_audit.md)):

- **Bitcell:** split-wordline 6T (`sram6t_split`), with two wordline tracks per row and no layout yet. The area range is 1.00–1.20 × the foundry tile (analytical).
- **Row periphery:**
  - two row gates (`XRS`, `XRR`) and two `wldrv_dual` drivers per row, plus the `aen·both` gate;
  - 62 T per row at 16 rows, against 31 T for A.
- **Column unit:** `column_unit_v2r`, **213 T**, which adds a 20 T operand conversion to A's 193 T.
- **Pins:**
  - `VWL` is not needed: the compute and read wordline runs at VDD, and the dual-level driver stage is redundant.
  - Two control lines are added: `pair` and `both`, derived by the macro from the command.
- **Timing constraints:** t_dev 26 and t_sa 28 ticks. The 50 ps phase tick still needs the timing adapter; a timing generator has not been designed.
- **Layout risks:**
  - The column unit is about 620 µm² (analytical) against a 1.07–2.81 µm bitline pitch.
  - The control-line buffers are sized for 4 columns ([v2_scalability_audit.md](v2_scalability_audit.md)).
