# V2.1 Phase 0: trustworthy reference

**Starting point:** branch `cim-v2-circuit-audit` @ `7d7c404`. V2.1 branch: `cim-v2.1-optimization`.

## 1. Regressions at the starting point

| Command | Result | Log |
|---|---|---|
| `make test` | 63/63 OK | `results/v2.1/regression/make_test_phase0.log` |
| `make test-rtl` | 10/10 OK | `results/v2.1/regression/make_test_rtl_phase0.log` |

## 2. Findings confirmed or corrected from the inspection

| Finding (audit / review) | Status | Evidence |
|---|---|---|
| Selected netlist: `spice/column/column_unit_v2r.spice`, 213 T | **confirmed** (`count_devices.py`) | – |
| SA polarity: outp = (inp > inn); both outputs 0 while SAE is low, one rises monotonically | **confirmed** (`spice/periphery/sense_amp.spice`; observed in the V2.1 harness waveforms) | – |
| I: SA1 = A (BL = q(a)); SA2 compares BLB = q̄(b), so sa2o = ¬B and sa2n = B | **confirmed** | `scripts/v21/smoke21.py` |
| I keeps the dual-level `wldrv_dual` (15 T) although VWL = VDD; the validated controller toggles `wmode` between write and compute anyway | **confirmed** (the toggling costs wordline energy; see §4) | – |
| RES / CAR / TAG are master-slave TG flip-flops (18 T; CAR + 6 T clear) | **confirmed** | – |
| Timing erratum: sense = 80 ticks | **corrected** — RTL trace: IDLE/DEC 3 + PRE 12 + PREOFF 1 + WL 26 + SAE 28 + CAP 1 + REL 4 + GAP 4 + RESP 1. Write = 43 ticks; latch-only = 33 (3 + LSET 28 + LATCH 1 + RESP 1); CARRY_SET 1 = 80 (sense0). The wordline turns off as SAE rises. | `results/v2.1/regression/controller_tick_breakdown.txt` |
| Local state operations use precharge / SA (CARRY_SET 1, CARRY_GET, TAG_SET CARRY: 80 ticks) or wait 28 ticks (CARRY_SET 0, TAG_SET 0 / 1, RESET: 33 ticks) | **confirmed** | same |
| Energy boundary: ideal controller / timing / Vref / supplies excluded; command window [start, end + 1] ticks; precharge pays for the previous command | **confirmed** | `docs/v2_energy_area_audit.md` §1 |
| Array: 16 × 4 physical; wordline 64 columns lumped; control lines 4 columns | **confirmed** | – |
| B6 / B6-lean are analytical, not circuits | **confirmed**; replaced by the transistor-level conventional baseline in V2.1 Phase 2 | – |

The documentation erratum is corrected in `docs/v2_design_decisions.md` §2.3, `docs/v2_circuit_audit.md` §1 / §3.12 (table and timing diagram) and `docs/v2_bottleneck_analysis.md` §2, each marked "corrected in V2.1".

## 3. Reproduced reference set (`scripts/v21/ref_repro.py` → `results/v2.1/ref_repro.json`)

Every case was re-simulated with the validated generators. The generated netlist (`tb.sp`), the ngspice log, the raw output of all saved vectors (`waveforms.npz`, float32) and the reduced summary are kept in `results/v2.1/evidence/<case>/`. The waveform files are kept out of git (size) and shipped in the V2.1 review archive.

| Case | What it covers | Reproduced against | Result |
|---|---|---|---|
| `ref_I_tt_char` | TT: ordinary write and read, two-row AND, TAG_SET, NOT, tag-masked writeback with half-selected columns | `validate_char45_I3.json` (tt, q0) | **identical**; 1283.36 fJ; RES setup +813 ps |
| `ref_I_tt_prim` | TT: every primitive incl. local state (CARRY_SET / GET, TAG_SET ZERO / ONE / CARRY, RESET), MOVE, BROADCAST, masks | `validate_prim9_I3.json` | **identical** |
| `ref_I_tt_kernel` | TT: 2-bit add, signed compare, masked accumulate (Python kernels) | `validate_prim9_I3.json` | **identical** |
| `ref_I_ss_faworst` | SS 1.08 V −40 °C: worst passing slow-corner case, full-adder transitions (36-command worst sequence) | `validate_fa45_I3.json` | **identical**; RES setup **+208.88 ps** |
| `ref_I_ff_char` | FF 1.32 V 125 °C: worst read disturbance | `validate_char45_I3.json` | **identical**; disturbance 0.196 V |
| `ref_A_tt_char` | architecture A, TT | `validate_char45_B.json` | **identical**; 1074.4 fJ |

"Identical" means every compared summary value agrees to 1 ppm: mismatches, unresolved SAs, guards, disturbance, RES / CAR setup, hold, energy, pass flags.

## 4. V2.1 harness validated against the reference

The V2.1 candidates run in a new harness (`scripts/v21/macro21.py`): netlist generator + Python micro-sequencer with the measured controller phase structure + golden model + per-block energy. It is not driven by the RTL controller, because the V2.1 operations are not in the V2 ISA.

To check that the harness and the validated flow agree, the **unmodified** `column_unit_v2r` was run in the harness (`arch = "iref"`) on the opening commands of the characterization program, with the same data and initial memory, 64-column wordline and flat buffers.

**Functional result:** 0 mismatches.

**Energy of the two-row AND, by component (fJ):**

| Component | Harness | Validated |
|---|---|---|
| Precharge | 56.1 | 56.2 |
| SAs | 79.8 | 81.8 |
| Vref | 9.7 | 9.6 |
| Operand conversion | 41.6 | 44.0 |
| Full adder | 33.9 | 31.8 |
| Row gates | 93.8 | 96.2 |
| Predecoders | 178.9 | 176.5 |
| Control buffers | 353.6 | 338.8 |
| Wordline | 201 | 351 |
| **Total** | **1188** | **1283** |

**Explained differences:**
1. **Wordline (−150 fJ).** The harness holds `wmode` at the full-VDD path; the validated controller toggles it every command.
2. **Function-select and latch activity.** These differ with the select-line sequence.

The array, sense and decode components agree within 3 %. **All V2.1 comparisons therefore use I_ref inside the harness** (same sequencer, buffers, wordline loading and measurements), not the RTL-flow numbers.
