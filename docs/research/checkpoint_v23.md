# V2.3 reproducible checkpoint — architecture freeze (2026-12-03)

- **Branch:** `cim-v2.3-reconfigurable-sa`.
- **Tag:** `v2.3-architecture-freeze`, on the commit that adds this version of the file. It supersedes the earlier
  local tag on c9c7019, which was never pushed.
- **Frozen architecture:** **A2**. The spec is in `v23_final_architecture.md`.
- **Next stages:** V2.4 (physical verification, track A) and V3 (digital system, track B); see
  `v23_handover.md`.

## 1. Freeze criteria

| criterion | status | evidence |
|---|---|---|
| A2 confirmed as the selected architecture | **yes**: fastest and lowest-energy valid option; fewest peripheral devices | `v23_final_ppa_comparison.md` |
| PPA timing consistent with the verified configuration | **yes**: the PPA runs used t_gw 12 (stored cfg, 51-tick writes). Only the `ppa23.json` doc string was stale. Re-priced with identical numbers | §1 of the PPA report |
| required reduced-circuit functional tests pass | **yes**: verify23 (26 commands) and verify23x (ISA coverage, 23 commands) PASS at SS / TT / FF; verify23 reproduced with waveforms | `verify23_i21_*`, `verify23x_i21_*`, `wave23_*` |
| final transistor counts established | **yes**: from the generated netlists. A2 197 T per column, 15 014 peripheral / 39 654 total at 64 × 64 | `v23_peripheral_complexity_breakdown.md`, `count23.json` |
| workload comparison complete | **yes**: 32 workloads × 5 options, all correct; 4 comparisons, sensitivity | `final23.json` |
| architectural model passes its regression | **yes**: self-test, 8 unit tests, 9 examples, 32 / 32 workload streams, both circuit programs | `model23_check.json`, `tests/test_v23_model.py` |
| instruction semantics documented | **yes** | architecture §4 |
| external interface frozen | **yes** | architecture §5, `cim/v23/spec.json` |
| no unresolved architectural correctness blocker | **yes**: no OPEN item | `v23_issue_register.md` |

Explicitly deferred:
- the 64 × 64 full array, layout, extraction and the Vref generator (V2.4);
- exhaustive mismatch validation (no yield claim);
- the controller RTL (V3).

## 2. Deliverables

| deliverable | file |
|---|---|
| final architecture: four diagram levels, exact A2 implementation, ISA, interface | `v23_final_architecture.md` |
| netlist-derived hierarchical schematics | `v23_netlist_schematics.md` (`scripts/v23/schem23.py`) |
| timing diagrams from the measured waveforms | `fig/v23_t_*.svg` (`scripts/v23/fig23w.py`) |
| final PPA comparison, timing audit, energy audit | `v23_final_ppa_comparison.md` |
| timing contract and verification | `v23_instruction_timing_contract.md` |
| sensing selection (incl. D1 negative result, MC) | `v23_sensing_architecture_selection.md` |
| device accounting | `v23_peripheral_complexity_breakdown.md` |
| issue register V2.1–V2.3 | `v23_issue_register.md` |
| handover to V2.4 / V3 | `v23_handover.md` |
| model, parameters, regression vectors | `cim/v23/model.py`, `cim/v23/spec.json`, `cim/v23/examples.py`, `cim/v23/regression.json` |
| earlier V2.3 studies (prior art, instruction audit, local state, row control, SA literature) | `v23_prior_art_comparison.md`, `v23_instruction_architecture_audit.md`, `v23_local_state_optimization.md`, `v23_wordline_control_optimization.md`, `v23_sense_amplifier_literature.md` |

## 3. Experiments

| experiment | runs | result | files |
|---|---|---|---|
| functional architecture benchmark (A / Af / B / C / D / B2) | – | 192 / 192 correct | `arch23.{json,csv}` |
| row control W0–W5 | 174 | W5 selected: 509 / 531 ps at 64 rows SS | `rowctl23*.json` |
| §9C bounded asymmetric test | 432 | no window in any configuration; D1 terminated (negative result) | `phaseD_c9.json` |
| frozen-design verification (verify23) | 3 (+3 failed with t_gw 9) | PASS SS / TT / FF; margin 205 / 267 / 282 mV vs G 115 / 135 / 154 | `verify23_i21_*.json`, `verify23_gw9/` |
| PPA per-command runs A0 / A1 / A2 / B0 / B1 (TT) | 5 (+5 repeated after a probe crash) | A0 / B0 invalid at 64 rows; A2 frozen | `ppa23_*.json` |
| **freeze: ISA-coverage supplement (verify23x)** | 3 | PASS SS / TT / FF; margin 200 / 267 / 281 mV | `verify23x_i21_*.json` |
| **freeze: verify23 repeated with waveforms (wave23)** | 3 | identical results; disturbance split; timing figures | `wave23_*.json`, `waves/wave23_*.npz` |
| **freeze: analyses without SPICE** (timing audit, device count, workload / energy audit, model conformance) | – | see §1 | `count23.json`, `final23.json`, `model23_check.json`, `ppa23.json` |

## 4. Reproduce

```
python3 scripts/v23/verify23.py run ss tt ff         # frozen-design verification (~25 min, 3 parallel)
python3 scripts/v23/verify23x.py ss tt ff            # ISA-coverage supplement (~25 min)
python3 scripts/v23/wave23.py ss tt ff               # verify23 with waveforms kept (~27 min)
python3 scripts/v23/fig23w.py tt                     # timing diagrams from the waveforms
python3 scripts/v23/ppa23.py run && python3 scripts/v23/ppa23.py price
python3 scripts/v23/final23.py                       # comparisons, energy audit, sensitivity
python3 scripts/v23/count23.py                       # device accounting from the generated netlists
python3 scripts/v23/schem23.py                       # netlist-derived schematics document
python3 scripts/v23/model23_check.py                 # spec.json + model conformance
python3 -m cim.v23.examples                          # regression vectors
python3 -m unittest tests.test_v23_model
```

- **Simulation environment:** ngspice-47, PSP103 OSDI, IHP-Open-PDK e73adb4.
- **Netlists:** produced by `scripts/v21/macro21.py`. Its V2.3 options default to off, so the V2.1 netlists stay
  byte-identical.

## 5. Failures and repeated work (preserved)

| failure | what happened | kept in |
|---|---|---|
| **verify23 with t_gw 9** | physical failure at SS only: 20 write-command ends with the far-end WL up to 0.488 V. The stored files also carry 17 evaluator artefacts per corner (37 / 17 / 17 in total) | `verify23_gw9/` |
| **verify23 evaluator bug** | fused pairs were compared with the pre-write golden state; fixed before the reported runs | – |
| **ppa23 first run** | crashed on missing far-end WL probes; the 5 runs were repeated | `ppa23_crash_noprobes.log` |
| **stale `ppa23.json` doc** (t_gw 9) | corrected by re-pricing | old file `ppa23_c9c7019.json` |
| **model RESET** | the model listed RESET as 31 ticks, but the column has no clear net; corrected to 2 × LOCAL (62 ticks) | – |
| **standby estimate** | from the verification idle tail; withdrawn: the tail is too short (SS > FF) | – |

Rejected design steps, each with its evidence document:
- transparent latches;
- W0–W4 row control;
- the D1 asymmetric pair;
- the H1 hybrid read;
- t_gw 9.

## 6. Not claimed

- No 64 × 64 full-array result, no layout, no extracted parasitics. The reduced-circuit pass is not a full-array
  verification.
- No manufacturing yield: σ comes from 100 MC samples per corner, and the 20 mV Vref allowance is assumed.
- No silicon validation from the prior-art patent.
- No TOPS/W comparison with MAC macros.
- No controller or Vref-generator energy.
- No standby figure for A2.
