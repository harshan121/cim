# Result-register study (B6): existing `dff` against output-stage variants

## Labels and scope

| Label | Meaning |
|---|---|
| [M-char] | isolated transistor-level characterization |
| [M-arr] | array |
| [A] | analytical |

**DUTs** (`spice/v21/ctrl/reg_variants.spice`):

| DUT | Description |
|---|---|
| `dff` | existing: static TG master-slave, posedge, output inverter 0.3 / 0.6 µm |
| `dff_q2` | output inverter 2× |
| `dff_q4` | output inverter 4× |
| `dff_ob3` | separate 3× output inverter from the slave node; keeper loop unchanged |

Only the output stage differs, so **the clock-pin and D-pin capacitances are identical by construction**: ck 3.0–4.3 fF, D 4.35 fF at SS [M-char]. Replacing the registers causes **no control-network loading penalty**.

## 1. Measurement validity (gates)

| Item | Method | Gate | Status |
|---|---|---|---|
| Setup / hold | `scripts/v2/latch_timing.py` job() / reduce(), **imported unchanged** (`regsh21.py`); only the DUT and Q load are substituted | `dff` @ 3 fF must reproduce the stored V2 values | **passed**: SS 171.0 / −11.3 ps, TT 88.9 / −20.6 ps (exact) |
| First own setup / hold implementation (`reg21.py`) | – | same gate | **failed**: 279 vs 171 ps. Not used. |
| Minimum clock-high width | one `cbuf` + 20 fF per flip-flop, single pulse, Q starts opposite | – | first version shared one `cbuf` among 8 flip-flops (runt pulses at SS): **superseded** |
| clk → Q at the actual RES load (`amux21` + `wpath21` res pins, 10 fF) | ideal clock with the measured leaf slew | consistent with the array: `dff` 1→0 clk → valid 430 vs 424 ps [M-arr] | valid |

The validated setup / hold method samples Q at a fixed instant (end of the 2 ns cycle). For the slower output stages (q4, ob3), with the real RES load or long clock pulses, Q is not yet valid at that instant, so the method returns "no requirement found" (`None`). **That is a method limit, not a circuit property.** It is noted wherever it occurs.

## 2. Results

### SS 1.08 V −40 °C

| | `dff` | `dff_q2` | `dff_q4` | `dff_ob3` |
|---|---|---|---|---|
| Transistors / gate width | 18 / 8.1 µm | 18 / 9.0 µm | 18 / 10.8 µm | 20 / 10.8 µm |
| clk → Q50, 0→1 / 1→0, RES load | 222 / 290 | 228 / 287 | 279 / 322 | 283 / 328 |
| **clk → valid, 0→1 / 1→0, RES load** | 360 / **430** | 303 / **360** | 345 / 384 | 350 / 390 |
| Energy per capture (incl. Q load) | 17.0 fJ | 18.5 fJ | 21.5 fJ | 21.5 fJ |
| Setup / hold, 0.3 ns clock pulse, 3 fF | 171 / −11 | 181 / +7 | capture of 1 fails (pulse too short) | same as q4 |
| Setup / hold, 0.5 ns clock pulse, 3 fF | 162 / −40 | 162 / −31 | – / −31 (setup: method limit) | – / −31 |
| Minimum clock-high width (source; ≈ pin −10 ps) | 300 ps | 300 ps | **350 ps** | 300 ps |

### TT

| | `dff` | `dff_q2` |
|---|---|---|
| clk → valid, 0→1 / 1→0, RES load | 243 / 276 | 201 / 231 |
| Setup / hold (0.3 ns pulse, 3 fF) | 88.9 / −20.6 | 88.9 / −20.6 |
| Minimum clock-high width | 200 ps | 200 ps |

**Leakage:** not separately measured. The output-stage upsizing adds 0.9–2.7 µm of gate width per register (+11–33 % of the register), so leakage scales roughly in proportion [A]. That is small against the 147 µm per column.

**Slow-edge sensitivity:** the minimum high width depends on the clock edge rate. It is 120 ps with 50 ps edges at the pin, and about 290 ps with the SS leaf-like slew (`char21`, `regpw21`). The array delivers 511 ps, which leaves ≥ 160 ps of margin for every variant except q4 (≈ 160 ps).

## 3. Why the falling output takes 424–430 ps (SS)

[M-char, `char21` load sweep on `dff`]:

| Q load | clk → valid, 1→0 |
|---|---|
| 2 fF | 309 ps |
| 5 fF | 370 ps |
| 10 fF (lumped) | 468 ps |
| actual RES load | 430 ps |

**Decomposition:**
- **Internal:** clock inverter XI0 + slave TG + XI3 input, ≈ 230–250 ps. This is the clk → Q50 at light load.
- **Output stage:** a minimum NMOS (0.3 µm) discharging about 10 fF to the 10 % level, ≈ 180 ps.
- **Rise / fall asymmetry:** the PMOS has 2× width, so 0→1 is faster (360 ps).

Upsizing the output stage moves delay from the load into the slave node:
- **q2** gains 70 ps;
- **q4 / ob3** lose part of that gain again (the larger input capacitance loads s1 through the minimum slave TG) and need wider clock pulses.

## 4. System-level effect

| Effect | `dff` → `dff_q2` |
|---|---|
| Launch → valid, local transfer, 64 columns, SS | 722 → ≈ 652 ps (−10 %) [A] |
| Control loading | unchanged (same clock pin) |
| Setup / hold | setup unchanged at 0.5 ns pulse, hold +10 ps (still negative, i.e. safe) |
| Area | +0.9 µm per register × 3 registers ≈ +2.7 µm per column (+1.8 % of 147 µm) |
| Energy | +1.5 fJ per capture (+9 % of register energy; ≈ 0.1 % of a 64-column OP2) |
| Completion under contract M3 (dependency-aware) | no throughput change (no stalls either way) |
| Completion under contract M2 (fixed in-window) | −1.4 ticks per local transfer (13 → ≈ 12 at SS / 64 columns) |
| Dependency slack at wide arrays | +70 ps (e.g. 256 columns SS: +278 → +348 ps) [A] |

## 5. Decision

- **Retain the existing `dff` as the baseline.** Under the recommended contract (M3) the faster register brings no throughput gain, so the change is not justified now.
- **`dff_q2` is the preferred upgrade** if contract M2 is chosen, or if wide arrays (≥ 256 columns) need dependency slack. It is the only variant that improves clk → valid without a pulse-width penalty, at +1.8 % column gate width. Required before adoption: the reduced 64-column array check (`next_experiment_plan.md` #3).
- **Reject `dff_q4` and `dff_ob3`:** slower than q2, a larger minimum pulse (q4), more energy and area.
- No alternative register type (pulsed latch, sense-amplifier flip-flop) is proposed. The measured limitation is output loading, which the cheapest change (q2) already addresses. Pulsed latches would add pulse-width and race constraints to a design whose pulse margin is currently comfortable.
