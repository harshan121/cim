# V2.3 reproducible checkpoint — architecture freeze (2026-12-03)

**Commit:** the commit that adds this file, on branch `cim-v2.3-reconfigurable-sa`. **Tag:** `v2.3-architecture-freeze`.

**Frozen architecture:** `docs/research/v23_final_architecture.md`. V2.3 is the last architectural stage. The
64 × 64 full-array regression, layout and extraction are V2.4.

## 1. Brief deliverables (§16)

| deliverable | file | status |
|---|---|---|
| prior art (Wang 2020 JSSC CRAM, US12658239B1, FlexSpIM) | `v23_prior_art_comparison.md` | done; patent claims are not treated as silicon evidence |
| instruction audit | `v23_instruction_architecture_audit.md` | done |
| 219 / 224 T breakdown | `v23_peripheral_complexity_breakdown.md` | done; frozen column 197 T |
| A / B / C local state, RES justification | `v23_local_state_optimization.md` | done; B (no RES operand, fused staged write) selected |
| row control | `v23_wordline_control_optimization.md` | done; W5 selected |
| timing contract | `v23_instruction_timing_contract.md` | done; verified SS / TT / FF |
| sensing selection, asymmetric compatibility, MC | `v23_sensing_architecture_selection.md` | done; optimized I+ kept, D1 terminated, no hybrid |
| final PPA | `v23_final_ppa_comparison.md` | done |
| final architecture (interface, model, spec) | `v23_final_architecture.md`, `cim/v23/model.py` | done |
| checkpoint + freeze tag | this file, `v2.3-architecture-freeze` | done |

## 2. Experiment status (this brief)

| experiment | runs | result | files |
|---|---|---|---|
| functional architecture benchmark A / Af / B / C / D / B2 (no SPICE) | 32 workloads × 6 | 192 / 192 correct; B 0.957× time, 1.016× energy vs A | `scripts/v23/arch23.py`, `results/v2.3/arch23.{json,csv}` |
| row control W0–W5 (16 / 32 / 64 rows, SS / TT / FF, pulse sweep) | 174 | W5: 509 / 531 ps at 64 rows SS (W0 1.05 / 1.09 ns), skew 0.4 ps, 2324 T | `results/v2.3/rowctl23*.json` |
| §9C bounded asymmetric test (32 rows, 6 configurations) | 432 | no window in any configuration; terminated | `results/v2.3/phaseD_c9.json` |
| I+ window from the MC guard (V2.2 trajectories, no SPICE) | – | 0.41 ns at 64 rows SS, Vref 0.80, G 115 mV | `results/v2.3/iplus23.json` |
| frozen-design verification, 64 × 4 + 60 virtual WL columns, 26 commands | 3 (+3 failed, t_gw 9) | **PASS SS / TT / FF**: 0 strict failures, margin 205 / 267 / 282 mV vs G 115 / 135 / 154 | `results/v2.3/verify23_i21_*.json`, `verify23_gw9/` |
| PPA per-command runs A0 / A1 / A2 / B0 / B1 (TT) | 5 (+5 repeated, see §4) | A2 0.94× E / 0.91× t of A1; 0.85× / 0.67× of B1; A0 / B0 strict-fail at 64 rows | `results/v2.3/ppa23*.json` |

The earlier V2.3 phases (literature, Phase A–F, MC) are in commits a732640 … dfc831b.

## 3. Reproduce

```
python3 scripts/v23/arch23.py                        # functional benchmark
python3 scripts/v23/rowctl23.py ...                  # row control (see script header)
python3 scripts/v23/iplus23.py                       # windows from the MC guard
python3 scripts/v23/verify23.py run ss tt ff         # frozen-design verification (~25 min, 3 parallel)
python3 scripts/v23/ppa23.py run && python3 scripts/v23/ppa23.py price
python3 -m cim.v23.model                             # functional model self-test
```

Netlists come from `scripts/v21/macro21.py`. Its V2.3 options default to off, and the V2.1 netlists stay
byte-identical; this was checked for i21fb, conv21 and i21.

## 4. Failures and repeated work (preserved)

- **verify23 with t_gw 9:** SS strict failure. The write WL far end was 0.49 V at the command's own end. The
  results are kept in `results/v2.3/verify23_gw9/`, and this run is why t_gw is 12.
- **verify23 evaluator bug:** fused pairs were compared with the golden state *before* the write part. Fixed
  (gold[i + 1]) before the reported run.
- **ppa23 first run:** all five simulations completed, then the strict check crashed on missing far-end WL probes.
  No results were written (log: `results/v2.3/ppa23_crash_noprobes.log`). The five runs were repeated after the
  fix (`verify23.probes()`). This is the only duplicated simulation work in this brief.
- **Rejected design steps:**
  - transparent latches for RES / CAR / TAG: unsafe under 0.5 ns strobes;
  - W0–W4 row control;
  - D1 asymmetric pair;
  - H1 hybrid read.

  The evidence for each is in the respective documents.

## 5. Not claimed

- No 64 × 64 full-array result, no layout, no extracted parasitics.
- No manufacturing-yield claim. σ comes from 100 MC samples per corner, and the 20 mV Vref allowance is assumed.
- No silicon validation from the patent.
- No TOPS/W comparison with MAC macros.
- The V2 RTL controller is not updated to the V2.3 ISA.
