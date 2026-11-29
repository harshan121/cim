# V2 architecture: a programmable SRAM compute-in-memory substrate on IHP SG13G2

V2 turns the V0 functional bank and the V1 transistor-level column into one reusable module. It exists at three levels that share one instruction set:
- a Python golden model (`cim/v2`);
- a synthesizable controller with a behavioral macro (`rtl/`);
- a parameterized transistor-level macro (`spice/`, `scripts/v2`).

> **Status (circuit audit, branch `cim-v2-circuit-audit`).** This document describes the original V2 macro, which is architecture A: two-row bitline computing with an underdriven wordline. It is kept as the historical baseline. The **selected** physical architecture is **I**: split-wordline 6T, full-VDD wordline, operand-converting column unit `column_unit_v2r`, t_dev 26, t_sa 28 ticks. I is documented in [v2_design_decisions.md](v2_design_decisions.md), [v2_circuit_audit.md](v2_circuit_audit.md) and [v2_audit_summary.md](v2_audit_summary.md).
>
> Values in this document that are superseded:
> - §4: the "selected stabilization technique" (A's policy is now the fallback);
> - §7: the characterized timing t_dev 14 / t_sa 14 (A was validated at t_dev 40 / t_sa 26; I at t_dev 26 / t_sa 28);
> - §10: the cost-model energies (16 × 4 macro with a 64-column wordline; see [v2_energy_area_audit.md](v2_energy_area_audit.md) for the component split and per-column normalization).

Measured numbers are generated into [results/v2/V2_REPORT.md](../results/v2/V2_REPORT.md). This document explains the mechanisms and decisions. Every circuit statement is schematic-level ngspice with SG13G2 PSP models and **estimated** wire parasitics. Nothing here has been extracted from a layout or measured on silicon.

## 1. Architecture

```
            command/response (valid/ready)
                       │
          ┌────────────▼────────────┐   timing cfg (ticks)
          │  cim_ctrl  (synthesizable) │◄────────────────
          └────────────┬────────────┘
   macro pins: pre_en, wl_a/b (en, addr), wl_wmode, sae, fsel, ck_res/car/tag, car_clr,
               we, wsrc, msrc, wdata, wmask   ◄── res_q (read data)
          ┌────────────▼────────────────────────────────────────────────┐
          │ macro:  predecode → row gates (A/B ports) → dual-level WL drivers │
          │         rows × cols 6T array, distributed BL/WL RC                │
          │         per column: precharge, 2 StrongARM SAs (BL vs Vref → s_and,│
          │         BLB vs Vref → s_nor), full adder, function select,        │
          │         RES / CAR / TAG latches, masked write driver               │
          │ external supplies: VDD, VWL (compute wordline), VREF, + rails     │
          └───────────────────────────────────────────────────────────────┘
```

The architectural principles are those of V0 and V1:
- dense 6T storage, with single-row read and write;
- two-row bitline computation, with AND sensed on BL and NOR on BLB independently;
- a small per-column Boolean unit with a one-bit full adder and RES, CAR and TAG state;
- local writeback, conditional through a mask;
- vertical bit planes;
- SIMD across columns, bit-serial across precision.

V2 adds no multi-bit datapath, ALU, multiplier, FPU or ADC.

## 2. SRAM bitcell operation

The bitcell is the V1 cell, retained: pull-down 0.30/0.13 µm, pull-up 0.15/0.13 µm, access 0.15/0.13 µm (cell ratio 2).
- **Hold, read and write** behave as in V1 (`make spice-cell`).
- **Writes:** the write wordline is driven to the full VDD level by the dual-level driver. The write driver overpowers the cell in about 0.1 ns on the 16-row array.
- **Reads and computation:** the wordline is driven to the external VWL.

For reference, the open-PDK IHP foundry SRAM cell (`libs.ref/sg13g2_sram` CDL) uses a 0.30 µm access device. The V1/V2 cell's narrower access device gives a higher cell ratio, which suits two-row computation, where read stability is the binding constraint.

## 3. Two-row computation

1. Both bitlines are precharged to VDD and released.
2. Two wordlines rise together. BL stays high only if both cells hold 1 (wired AND). BLB stays high only if both hold 0 (wired NOR).
3. In the mixed 01/10 case one cell discharges the line while the other cell's access device feeds its "1" node from the falling bitline. This is the *disturbance* path. On a light bitline it is write-like.

V2 found this to be the binding constraint. On a physically instantiated 16-row bitline, much lighter than V1's lumped 20 fF, a full 1.2 V compute wordline **flips cells** at nominal conditions (`results/v2/alt_compare.json`, `char_v2.json` stage A). V1's 20 fF column showed 0.455 V of disturbance at the same wordline level, but no flips.

Data that is not addressed (unselected rows, masked-off columns) is compared bit by bit after every command in every transistor-level run, starting from a pseudo-random power-up state.

## 4. Selected stabilization technique

**Simultaneous two-row activation with an underdriven compute wordline.**
- **Underdrive level:** VWL is an external supply. The dual-level wordline driver selects VWL for compute and reads, and VDD for writes.
- **Development window:** wordline rise to SAE is set by the controller's `t_dev`. The about 0.31 ns decoder latency is included in `t_dev`.

| Technique | Result on the same 16 × 4 macro | Decision |
|---|---|---|
| Underdriven simultaneous (baseline) | functional with margin from about 1.0 V; disturbance grows quickly with VWL | **selected**: no extra phase, no extra devices |
| Consecutive short wordlines (A then B) | lower disturbance at the same VWL, but only with about 2× development time for comparable margin; with half windows the margin collapses | rejected: slower for the same robustness, one more control phase |
| Short-pulse bitline boosting | not evaluated | the baseline meets the V2 margin and disturbance requirements |
| BLADE-style local bitline segmentation | evaluated as a scaling strategy (section 11, `D_position_pattern_scaling`) | 16-row local bitline segments, each with its own column unit |

The operating point is picked by a stated rule (`scripts/v2/char_v2.py`):
1. Screen VWL × t_dev at tt 27 °C.
2. Score each point by min(half the bitline separation − SA guard, 0.30 V − disturbance).
3. Take the best three through a worst-case PVT screen and keep the first that is robust.
4. Set Vref at the centre of the measured decision window.

## 5. Sensing and wordline circuitry

**Wordline path.**
- 2-bit static predecoders feed per-row gates with two ports, A and B, where the port enables enter only at the last stage.
- Each row has a dual-level driver (`wldrv_dual`). Its two PMOS pull-ups (VDD and VWL) have bodies tied to VDD, and the final stage is 3/1.5 µm.
- The wordline itself is distributed RC plus the gate load of 60 virtual columns, so a row is electrically 64 columns.

**Sensing.**
- Two StrongARM sense amplifiers per column, with Vref fed from the external pin through 200 Ω and a 20 Ω-per-column tap, each tap with a 2 × 2 µm NMOS decap.
- **The V1 "sense-amplifier issue" had two parts.**
  - *The reference placement.* V1's Vref = VDD − 0.15 V sat 150 mV below the top of its measured decision window (0.53–1.20 V) but 520 mV above the bottom. The 185 mV "clearance" was measured at the SAE instant. It included 37 mV of precharge-release and wordline coupling, and it ignored a 79 mV kickback that landed only on the floating bitline, because Vref was an ideal source.
  - *The offset measurement.* The V1 staircase could not separate offset from decision history.
- **The V2 fix:**
  - offset is measured with history control (conditioning decisions, swept from both sides);
  - the sizing is chosen by a rule;
  - Vref is centred in the transistor-level decision window of the representative array;
  - kickback and coupling are inside the measurement, because Vref is now a distributed node.
- **Resolution rule.** A sense decision counts as correct only if the two complementary SA outputs are resolved at the capture strobe. V2 found that an unresolved StrongARM, at low input common mode, leaves both outputs low. That reads as a 0, which is "correct" by accident whenever the expected answer is 0.

## 6. Instruction semantics (`cim/v2/isa.py`)

| Layer | Instructions |
|---|---|
| Physical primitives (one array cycle) | `READ a`, `WRITE d,data,mask`, `LOGIC fn,a[,b]` (AND OR NOR NAND XOR XNOR; NOT COPY), `ADD_BIT a,b`, `CARRY_SET 0/1`, `CARRY_GET`, `TAG_SET ZERO/ONE/CARRY/fn(a[,b])`, `WRITEBACK d,mask`, `RESET`, `NOP` |
| Derived (expanded by the controller) | `MOVE a,d[,mask]` = LOGIC COPY a; WRITEBACK d; and `BROADCAST d,bit[,mask]` = WRITE with replicated data (one shared data line) |
| Software kernels (`cim/v2/kernels.py`) | add/sub (unsigned, two's complement, overflow), compare (signed and unsigned, <, ≤, >, ≥), equality, logical/arithmetic shifts (addressing views or MOVE), multiply (unsigned and signed, exact or truncated), select, masked accumulate, vertical popcount and parity, GF(2) add/mul/dot/mat-vec, carry-less and GF(2ⁿ) multiply, dot product |
| External / shared data movement | `READ` responses and `WRITE` data through the port; `SharedAccumulator` (host-side popcount + shift-add); `lane_shift` (READ, rotate in the host, WRITE) for log-step cross-lane trees |

**Masks.** `mask` is `None` (all columns), a command column mask, or `"TAG"`. **Masks gate memory writes only.** RES, CAR and TAG update in every column whatever TAG holds. A masked-off column whose destination wordline is active is half-selected: its write driver is tri-stated and its bitlines float at the precharge level. Its preservation is verified in every transistor-level run, under PVT and in Monte Carlo. Disabling the driver is not simply assumed to be enough.

**No new datapath for carry, tag and constants.** These come from two sense-amplifier states:
- **SAE not fired:** outputs (0, 0). AND gives 0 and OR gives 1, which provides TAG_SET ZERO/ONE and the RESET of RES/TAG.
- **SAE fired with no wordline on precharged bitlines:** outputs (1, 1). Then x = 0, sum = CAR and cout = 1, which provides CARRY_GET (RES ← CAR), CARRY_SET 1 and TAG_SET CARRY.
- **CARRY_SET 0** uses the carry-clear gate.

TAG and RES both load the function-select output `f`. The V2 column is therefore the V1 column with a simpler tag input, plus one mux for the mask source.

**RESET** clears RES, CAR and TAG only. Memory is cleared only by real writes (one `BROADCAST` per row).

## 7. Controller timing (`rtl/cim_ctrl.sv`)

| Micro-cycle | Phases (controller ticks) |
|---|---|
| Sense | PRE(t_pre) → PREOFF(1) → WL(t_dev) → SAE(t_sa) → CAP(1, RES/TAG strobes) → REL(t_gap, SAE held; CAR strobe in mid-REL) → GAP(t_gap) |
| Write | PRE(t_pre) → PREOFF(1) → WEN(1) → WWL(t_wr, VDD level) → WOFF(1) → GAP(t_gap) |
| Latch | LSET(t_sa, select / clear inputs settle) → LATCH(1, strobes) |

A command passes through IDLE (accept) → DEC → micro-cycles → RESP (handshake). `MOVE` runs a sense micro-cycle then a write micro-cycle. Illegal commands are answered with an error code without any array activity: unknown opcode, row out of range, the same row twice, or an invalid mask source.

Characterized timing: a 50 ps tick with t_pre 12, t_dev 14, t_sa 14, t_wr 20, t_gap 4. That gives commands of about 2.7 ns (sense), 2.2 ns (write) and 0.9 ns (latch), against V1's fixed 3 ns.

**Timing adapter.** The tick is a phase-clock unit, not a synthesized clock. Section 3 of [v2_asic_path.md](v2_asic_path.md) covers the implementation options and the constraints. Two of those constraints came from transistor-level failures during V2 bring-up:
- a latch-only strobe needs a setup phase after `fsel` / `car_clr` change;
- the decoder latency must be part of `t_dev`;
- `t_sa` must cover SA resolution **plus** the full-adder / function-select path to the RES/TAG flip-flops. With t_sa = 14 (700 ps) the 16×4 array failed ADD_BIT at TT (f settled at the strobe edge); at SS / 1.08 V the path is ~1.1 ns. t_sa = 26 (1.3 ns) leaves ≥ 150 ps of measured slack (`latch_setup_slack_ps`) at SS / 1.08 V / −40 and 125 °C;
- CAR is strobed in mid-REL, after RES/TAG, so a capture never races the CAR → sum → f path (RES/TAG ← sum depends on CAR);
- the latch strobe must be wide enough for the transmission-gate flip-flops: at SS / 1.08 V / 125 °C a 0.3 ns pulse failed to write the carry flip-flop (slave not settled before the clock fell); the adapter uses 0.5 ns.

## 8. Data representation

- One lane per column. Row `base + k` holds bit k, LSB first.
- Fields are row lists, so sign/zero extension and logical shifts can be pure addressing.
- **Unsigned** numbers have w bits. **Signed** numbers are w-bit two's complement.
- **add/sub** truncate to the output width. CAR holds the unsigned carry (or no-borrow).
- **Signed overflow** is available as `add_signed(..., ovf=row)`.
- **Multiplication** is exact with wa + wb output bits; narrower outputs keep the low bits.
- **Comparisons** leave the predicate in CAR, then in a row and in TAG.
- **Constants:** three reserved rows (Z0, Z1, ONE), initialized with BROADCAST.
- **Cross-lane reductions** go through the port. They are counted as data transfers and reduction operations, and their energy is not characterized.

## 9. Simulation hierarchy

| | Python (`cim/v2/machine.py`) | RTL (`rtl/`) | SPICE (`scripts/v2/macro_tb.py`) |
|---|---|---|---|
| Timing | cycle classes | controller ticks | continuous; stimulus from the RTL trace |
| Storage | bit vectors | behavioral (X at power-up) | 6T cells (pseudo-random power-up) |
| Checks | input validation | SVA-style assertions + macro timing-contract checker | every cell, RES/CAR/TAG after every command; SA resolution; margins; disturbance |
| Scale | any rows × cols × banks (32²…256² tested) | 2×1 … 64×64 tested | 2×1, 8×1, 16×1, 16×4 (+32×1, 64×1 extended), virtual rows/columns for load |

How the levels are tied together:
- `make compare-models` runs the same programs at all three levels.
- The SPICE stimulus is the controller's own output. The timing adapter only stretches strobe edges into 0.5 ns pulses and decodes `fsel`/`msrc` to one-hot lines.
- The Python model starts from the SPICE power-up content, so it checks unaddressed rows too.

**How the behavioral macro is replaced.** `cim_macro_beh` has exactly the macro pin list. A custom macro built from the `spice/` blocks keeps the same pins, so the controller is unchanged. The SPICE testbench already drives the transistor-level macro from those pins.

## 10. Cost model (`cim/v2/cost.py`, `characterization/sg13g2_v2.json`)

**Energy per hardware cycle class** (compute2, compute1, sense0, latch, write, write_masked) is the full supply energy of every rail over the command window on the 16 × 4 macro. It is split three ways:
- **per column:** the precharge/array, sense-amp, column-logic and write-driver rails;
- **wordline:** the VWL and VDDWL rails, for one 64-column row;
- **shared control:** the control buffers, decoder and Vref.

**Applying it to a program:** the model multiplies the Python cycle-class counts by these energies. It scales the wordline term linearly with columns and keeps the shared control term per bank, rather than blindly multiplying per-column values. It adds leakage (measured standby power per cell and per column unit, times run time).

**Provenance and replacement.** Each term carries a provenance label: measured, scaled, or not characterized. I/O, the shared accumulator and host-side moves are reported as counts. The table can be swapped for post-layout or silicon data in the same format. `make characterize` checks the estimate against a directly simulated kernel program.

## 11. Verification methodology

**Python** (`make test`):
- exhaustive 1-bit Boolean and full-adder checks;
- exhaustive 1/2/4-bit arithmetic, signed and unsigned;
- randomized 8/16/32-bit arithmetic;
- every kernel at 1–32 bits;
- 6,000 random V0 instructions translated to V2 with identical state;
- carry isolation, masks, invalid commands, boundaries, 32²…256² banks and multiple banks, stress runs.

**RTL** (`make test-rtl`):
- Verilator `-Wall` lint of the controller;
- random differential programs (all primitives, derived operations, mask sources, illegal commands) on five geometries;
- Icarus 4-state runs, which catch X and therefore any read of uninitialized memory;
- backpressure from 0 to 90 %, and timing configurations including zero values;
- kernels replayed from Python, plus stress runs;
- negative tests showing that the checkers fire.

**SPICE** (`make spice-array`, `make spice-characterize`):
- RTL-driven regression programs on every mandatory array;
- staged characterization: nominal, then the VWL × t_dev screen, decision window, representative PVT plus targeted worst cases, row position, data pattern, bitline loading, and Monte Carlo of the selected critical circuit;
- **failure categories kept separate:** sensing (wrong or unresolved), destructive, write and latch;
- no run is dropped, and every sample is in the JSON.

## 12. Future ASIC implementation path

See [v2_asic_path.md](v2_asic_path.md). It covers the analog/digital partition, the macro pin list, timing constraints and the timing adapter, initialization and readback, test access, the layout plan, and the DRC/LVS/PEX plan. It also gives transistor counts and the controller's Yosys synthesis to SG13G2 standard cells (Liberty cell area only).

## 13. Known limitations

- **Schematic only.** Bitline, wordline and Vref parasitics are estimates (`characterization/parasitics.json`, ±50 % on wire capacitance). Margins, disturbance and energy must be redone after extraction.
- **Instantiated sizes.** Representative arrays are 16 × 4, with 32 × 1 and 64 × 1 at the extended level. Taller columns use virtual rows: one wide off device per bitline, modelling the load and worst-case leakage of the non-instantiated cells. That is conservative for leakage but does not model their individual coupling. Wordline width beyond 4 columns is a lumped gate and wire load.
- **Supplies and timing are ideal.** VWL, VREF and supplies are ideal sources at the pins. Vref noise, supply droop and IR drop are not modelled. Control waveforms come from an ideal timing adapter: 20 ps edges, strobe pulses 0.5 ns wide.
- **Statistics.** Monte Carlo uses the PDK local mismatch models only, with global process represented by corners. A few hundred samples bound failure rates only to the percent level. There is no yield claim.
- **Disturbance budget.** The 16-row choice and the VWL window are tied to the estimated bitline capacitance. A heavier extracted bitline reduces disturbance but also signal per unit time. A lighter one increases disturbance.
- **Data movement.** Cross-lane reductions and data movement go through the external port. Their energy is not characterized.
- **Synthesis.** The controller is synthesized, but not placed, routed or timed. The 50 ps tick needs the timing adapter.
