# V1: transistor-level CIM column on IHP SG13G2

V1 asks whether conventional 6T SRAM cells on a shared BL/BLB pair can support simultaneous two-row activation, nondestructive AND/NOR computation and local result writeback.

V1 answers yes, in a characterized operating region, at schematic level. Every number below comes from ngspice 47 with the SG13G2 PSP 103.6 models (`sg13_lv_nmos` / `sg13_lv_pmos`, 1.2 V thin-oxide devices). The generated record is [results/REPORT.md](../results/REPORT.md), and the raw numbers are in `results/*.json`. Nothing here is from layout. There are no parasitic extraction results and no silicon.

## Circuit

```
            precharge (PMOS pair + equaliser, pchb)              rail Vdd
                 │ BL                   │ BLB        + C_BL (lumped wire / unselected-cell load)
 WLk ─[wldrv]── 6T cell row k (n rows)  │                        WL final stage on rail Vwl (underdrive)
                 │                      │
     StrongARM SA: BL  vs Vref → s_and  StrongARM SA: BLB vs Vref → s_nor      rail Vdds
                 │                      │
     full adder  x = NOR(s_and,s_nor), sum = x ⊕ CAR, cout = s_and + x·CAR    rail Vddp
     function select (one-hot TG mux: AND NOR OR NAND XOR XNOR SUM; PASS/NOT = AND/NOR of one row)
     RES / CAR / TAG: static TG master-slave flip-flops
     write path: wd = sel_ext ? ext : RES ; wen = we · (TAG + ¬msk)
     write driver: tri-state inverters drive BL = wd, BLB = ¬wd                rail Vddw
```

| File | Content |
|---|---|
| `spice/cells/sram_6t.spice` | 6T cell (`wpd`, `wpu`, `wax`, `l` parameters) and half-cell for SNM |
| `spice/periphery/` | precharge, WL driver (VWL rail), write driver, StrongARM sense amp |
| `spice/compute/` | gate library + function select, full adder, flip-flops / latch block |
| `spice/column/column_unit.spice` | everything below one bitline pair, built only from the blocks above |
| `scripts/column_tb.py` | builds an n×m array netlist from a list of V0 `cim.isa` instructions, runs it, decodes cells and latches after each cycle, and compares with V0 |

The SRAM cell, the sense amps and the processing unit are separate subcircuits. A different cell only needs a new `cells/*.spice` file and the instance line in `column_tb.py`.

Sizing (W/L in µm): pull-down 0.30/0.13, pull-up 0.15/0.13, access 0.15/0.13 (cell ratio 2). Sense-amp input pair 1.0/0.13, latch 0.5/0.13. C_BL = 20 fF explicit per bitline. Wire and unselected-cell load is not extracted; C_BL stands in for it.

### Control cycle

Each V0 instruction maps to one cycle, and COPY maps to two. The cycle is 3.0 ns at the operating point.

- **Compute (READ, LOGIC, ADD_BIT, SET_TAG):** 0.6 ns precharge, then one or two wordlines for `t_wl`. SAE fires at WL + `t_sense`. The latch clock comes 0.7 ns after SAE.
- **Write (WRITE, WRITE_RESULT, MASKED_WRITE_RESULT):** precharge, then the write driver is enabled. The wordline pulses for 1.0 ns.
- **Latch-only (CLEAR_CARRY, CLEAR_TAG, SET_ALL_TAGS):** clock pulse only.

## Operating point (selected by `make spice-sweep`)

| VWL | t_wl = t_sense | C_BL | Vref | t_pre | VDD | cycle |
|---|---|---|---|---|---|---|
| 1.10 V | 0.45 ns | 20 fF | VDD − 0.15 V | 0.60 ns | 1.2 V | 3.0 ns |

Selection rule:
1. Take tt/27 °C points that are functional, with bitline margin ≥ 0.3 V and disturbance ≤ 0.15 V.
2. Check the 6 with the largest guard at 5 corners × {−40, 125} °C and at VDD = 1.08 and 1.32 V.
3. Keep only candidates that are robust at every one of those PVT points. Pick the largest worst-case guard, then the shortest pulse.

Five candidates passed this check (see REPORT.md).

**Robust** means functional plus both bitline levels sitting at least 102 mV from Vref. 102 mV is 3σ of the measured sense-amp offset.

## Measured results (tt, 27 °C, operating point unless stated)

### Conventional SRAM (`make spice-cell`)
- Hold SNM 486 mV and read SNM 228 mV. Across corners, read SNM ranges from 201 mV (fs) to 255 mV (sf).
- Write trip: BL ≈ 382 mV (319–443 mV across corners).
- Through real periphery, write 0 and write 1 flip the cell 128 ps after WL rise, on cells that start at the complement value. Hold cycles, read 0 and read 1 are correct, the unselected row is retained, and every cycle matches V0.

### Two-row activation (`make spice-cim`, real writes first)

| A B | BL at sense | BLB at sense | SA AND | SA NOR |
|---|---|---|---|---|
| 0 0 | 0.130 V | 1.235 V | 0 | 1 |
| 0 1 | 0.605 V | 0.604 V | 0 | 0 |
| 1 0 | 0.605 V | 0.605 V | 0 | 0 |
| 1 1 | 1.235 V | 0.130 V | 1 | 0 |

- BL is the wired-AND of the selected cells and BLB the wired-NOR, as the V0 contract assumed. The 01 and 10 cases settle at a contention level of about 0.6 V: one cell discharges the line while the other's access device feeds its "1" node.
- Bitline margin is 630 mV and guard to Vref is 185 mV. Maximum storage-node disturbance is 128 mV (455 mV at VWL = 1.2 V nominal).
- Both source cells retain their data, confirmed by re-reading them with single-row reads.
- WL rise to SA output takes 566 ps (388 ps of programmed sense time plus 178 ps SA delay).
- Energy is 132.5 fJ per column per 2-row evaluation: Vdd 40.2, Vdds 42.3, Vddp 47.8, Vwl 2.4.
- Peak currents for 4 columns: Vdds 1.6 mA, Vdd 0.87 mA, Vddp 0.64 mA, Vwl 0.18 mA.

### Operating region (`make spice-sweep`; 266 PVT/parameter points + 200 Monte Carlo samples)
- **Zero retention failures** in all simulated points and Monte Carlo samples. Disturbance reached 0.565 V in the sweeps and 0.40 V in Monte Carlo.
- Every functional failure came from too little bitline signal, never from corruption:
  - VWL ≤ 0.85 V with short pulses
  - C_BL = 160 fF
  - precharge ≤ 0.2 ns (bitline not restored)
  - WL1 skew ≥ 400 ps (robust only up to 200 ps)
  - t_wl or t_sense ≤ 0.2 ns
- **All 5 corners × 5 temperatures (−40…125 °C) are robust**, and so are VDD = 1.08–1.32 V with VWL scaled.
- Vref window at the operating point is VDD − 0.10 V to VDD − 0.40 V for robust operation.
- Pass/fail maps are in `results/plots/region_maps.png`. Trends are in `sweeps.png` and `pvt_sensitivity.png`.

**Monte Carlo (SG13G2 mismatch models, all devices):**

| condition | samples | functional fail | retention fail |
|---|---|---|---|
| tt, 27 °C | 100 | 0 | 0 |
| tt, 27 °C, VDD 1.08 V (worst guard) | 50 | 0 | 0 |
| ff, −40 °C (worst disturbance) | 50 | 0 | 0 |

Zero failures in 200 samples bounds the failure probability only to about < 1.5 % (95 % confidence). This is not a yield or manufacturing-reliability claim.

### Sense amplifier (`make spice-sense`)
- StrongARM latch, gate input. Full-swing outputs: 0 V and 1.24 V.
- Delay is 113–237 ps for 200 mV down to 5 mV input. Energy is 22–27 fJ per decision.
- Kickback onto a floating 20 fF bitline is 75 mV.
- Offset: σ = 34 mV (98 of 100 Monte Carlo samples resolved; 2 had |offset| > 90 mV). Larger input and latch devices did not reduce it: with the small reset devices the decisions became non-monotonic. This offset is why the robust criterion needs a 102 mV guard band.
- Vref is an ideal DC source. A reference generator (divider or replica) is **not implemented**.

### Column logic and latches (`make spice-logic`)
- All six two-input functions plus NOT and PASS are correct on real sensed signals.
- All 8 full-adder input combinations are correct, with carry-in loaded from the array through ADD_BIT.
- CLEAR_CARRY overrides a carry latch that powers up at 1. SET_TAG, CLEAR_TAG and SET_ALL_TAGS work.
- All 15 instructions match V0.

### Local writeback (`make spice-writeback`)
- Normal writeback works, and the result latch writes through the same bitlines.
- With tag 1010, only the selected columns flip.
- A cleared tag blocks the write; set tags allow it.
- Source rows are unchanged and never-addressed rows are unchanged after every instruction. COPY works.
- The final reads re-sense every row correctly.
- Cell flip time is about 225 ps after WL rise. All instructions match V0.

### Bit-serial addition (`make spice-arith`)
- 12-row × 8-column array. Operands are loaded with WRITE instructions, then CLEAR_CARRY and 4 × (ADD_BIT, WRITE_RESULT).
- Cases 0+0, 3+4, 7+9, 15+1, 15+15, 5+10, 8+8 and 1+15 cover a carry rippling through all four bits and overflow.
- Sums, carry-out and every intermediate RES/CAR and memory state match V0. Operands are preserved.
- The kernel takes 9 cycles (27 ns) and 924 fJ per lane, measured directly.
- `make spice-arith-exhaustive` runs **all 256 operand pairs** at transistor level (32 simulations of 8 columns, operands preloaded). Result: 0 sum mismatches, 0 carry-out mismatches and 0 per-instruction state mismatches against V0. Runtime is 29 min on 8 parallel workers, at about 0.95 GB peak per worker process.
- Waveform: `results/plots/arith_waveforms.png`.

### Circuit-derived cost model (`make characterize`)

`characterization/sg13g2_6t.json` holds per-operation, per-column, per-rail energies. `cim/characterization.py` applies them to V0 traces.

| cost category (per column) | fJ |
|---|---|
| precharge after 2-row op / read / write | 40.7 / 23.9 / 36.5 |
| single-row read (cycle) | 159.1 |
| two-row computation, array (Vdd + Vwl) | 42.4 |
| bitline sensing (2 SAs) | 41.3 |
| Boolean evaluation (logic + RES latch) | 61.1 |
| full-adder evaluation (logic + RES + CAR) | 63.7 |
| carry update (CLEAR_CARRY) | 14.4 |
| normal writeback | 71.8 |
| masked writeback (tags 0101) | 64.6 |

Kernel estimates, 8 lanes:
- 4-bit add: 9 cycles, 27 ns, 7.10 pJ (888 fJ per lane). The direct measurement above was 924 fJ per lane, so the estimate is within 4 %.
- 8-bit add: 17 cycles, 51 ns, 14.1 pJ (1.76 pJ per lane).

**Included:** cells, precharge, wordline final stage, sense amps, logic, latches, write path.

**Excluded:** row decoder, control and clock generation, Vref generation, I/O, leakage of rows not instantiated.

**Unavailable (not estimated):** RESET and data-masked WRITE.

The 8-bit estimate reuses 20 fF bitline costs. A 24-row column would have its own C_BL.

## Classification

| Item | Status |
|---|---|
| 6T cell, precharge, WL driver, write driver, StrongARM SA, gates, full adder, flip-flops, column unit, array testbench generator | Implemented |
| 6T hold/read/write, SNM, write trip | Experimentally verified (simulation) |
| Two-row AND (BL) / NOR (BLB) for all 4 operand pairs, nondestructive, source retention | Experimentally verified (simulation, PVT + Monte Carlo) |
| Single-ended SA sensing of both lines with an external Vref | Experimentally verified (simulation) |
| Boolean functions, full adder, RES/CAR/TAG, local and masked writeback, 4-bit addition = V0 | Experimentally verified (simulation) |
| Lumped C_BL represents wire and unselected cells. Ideal Vref and control waveforms. No decoder. | Circuit assumptions |
| Unselected-row leakage on long columns not simulated (only instantiated rows exist) | Circuit assumption |
| SA offset reduction by upsizing (decisions became non-monotonic) | Failed experiment |
| Sweep points with VWL ≤ 0.85 V and short pulses, precharge ≤ 0.2 ns, skew ≥ 400 ps, C_BL 160 fF | Failed (insufficient signal), characterized |
| Layout, parasitic extraction, Vref generator, statistical yield (> 200 samples), 8T/10T comparison | Pending |
| Per-lane kernel energy/latency for wider arrays, cycle-time minimization | Architectural projection |

## Cell topology: recommendation

**Keep 6T for V2 experiments, with wordline underdrive and pulse control.** In the simulated region, the experimental criteria (correct AND/NOR, no corruption, robust guard at all PVT points, no Monte Carlo failures) did not trigger the fallback to an isolated-read-port cell. So, as the task specifies, 8T/10T cells were **not implemented**. Expected trade-offs, which are not simulated:

| | 6T (measured) | 8T read-isolated (expected) | 10T dual read (expected) |
|---|---|---|---|
| transistors per cell | 6 | 8 | 10 |
| read disturbance in 2-row op | 0.13 V at op, no flips | ~0 (decoupled read stack) | ~0 |
| AND and NOR in one access | yes (BL + BLB) | single-ended RBL gives one function per access | yes |
| margin limit | contention level ~0.6 V; VWL/pulse window | wider (no write-like stress) | wider |
| periphery | 2 SAs, Vref, WL underdrive rail | 1 SA per RBL, separate read WLs | 2 SAs, separate read WLs |

The 6T window narrows as C_BL grows: robust only up to 40 fF at VWL = 1.1 V. Taller columns need longer pulses, a higher VWL or a local bitline hierarchy. That, together with the SA offset, is the main scalability risk. An isolated-read-port cell becomes the better choice if extracted parasitics or larger Monte Carlo runs shrink the 6T window.

## Limitations
- Schematic-level only. No layout, so no area numbers and no extracted wire RC or coupling.
- Only instantiated rows exist: 2–12 rows. Taller columns are represented by C_BL alone, without their leakage.
- Fixed 3.0 ns cycle from a schedule. Latencies are measured path delays, not a minimized clock period.
- Vref, control and wordline-select waveforms are ideal sources. There is no decoder or timing generator.
- Monte Carlo is small (≤ 100 samples per condition) and uses the PDK's local mismatch models only.
- The "functional" check samples the SA after it resolves. The guard metric samples BL at the SAE instant, which is conservative.
