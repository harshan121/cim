# V2.3 → next stages: handover

Both tracks start from the frozen V2.3 specification, tag `v2.3-architecture-freeze`:

| item | source |
|---|---|
| architecture | `v23_final_architecture.md` |
| ISA and interface | §4–§5 of that document, plus `cim/v23/model.py` |
| timing / energy parameters | `cim/v23/spec.json` |
| regression vectors | `cim/v23/regression.json` |
| open issues | `v23_issue_register.md` |

Neither track changes the architecture. A finding that would change it goes back to the issue register first.

## Track A — V2.4 physical verification

| step | input | exit criterion |
|---|---|---|
| 1. 64 × 64 transistor-level regression | `macro21` (`Cfg(arch='i21', rowctl='W5', fuse=True, rows=64, cols=64)`); the `verify23` + `verify23x` programs; strict checks of `verify23.strict` | 0 strict failures at SS / TT / FF with the complete 64-column control tree. Confirms the items currently only at reduced scale: k 16 / 8 with 64 rows, t_carq 2 (CAR-in-ADD setup ≥ 100 ps), RES ← CAR completion. Needs the larger machine (≥ 32 × 64 runs take 4–5 h and 7+ GB here) |
| 2. full-array timing | same runs | W5 t_off ≤ 600 ps − fall at SS; SAE margin ≥ G for every column; hold ≥ 0 at FF |
| 3. reference generation and distribution | a real Vref generator (replacing the ideal source) + the tap chain | Vref error and ripple at SAE ≤ the 20 mV allowance at SS / TT / FF; generator energy added to the PPA |
| 4. mismatch | larger MC of the SA (and the cell, if layout changes sizes) | σ with a tight confidence interval; G recomputed; still no yield claim without a yield methodology |
| 5. layout | split-WL cell (two WL tracks), column unit (197 T), W5 row path, Metal2 shields between bitline pairs (V2.2 E1) | DRC / LVS clean (pinned IHP tech e73adb4, Magic 8.3.709, netgen) |
| 6. parasitic extraction | KPEX / FasterCap flow from V2.1 / V2.2 | extracted netlist replaces `parasitics.json`; re-run steps 1–2 |
| 7. final PPA | extracted 64 × 64, all corners | updated `spec.json` (`tick_ps` and energies); area from layout, settling the A2 vs B area question (issue #25) |

## Track B — V3 digital system architecture

| step | input | exit criterion |
|---|---|---|
| 1. SystemVerilog functional CIM macro | `cim/v23/model.py` semantics (§4 of the architecture document) | bit-exact against the model on `cim/v23/regression.json` and on random command streams |
| 2. command interface | §5 of the architecture document (valid / ready, one command in flight, one response per command, error = no state change) | interface assertions; backpressure and reset tests |
| 3. instruction sequencer | kernel sequences (`cim/v23/model.py` add, compare_ge, select, maxmin, multiply) | generated streams equal the model kernels; latency = Σ `latency_ticks` |
| 4. parameterized latency model | `spec.json` (`tick_ps`, `latency_ticks`) | RTL timing depends on ticks only, with no fixed clock-frequency assumption |
| 5. multi-bank organization | one bank = one 64 × 64 macro; banks independent | bank-parallel throughput model; no cross-bank operand access assumed (none exists in the macro) |
| 6. software instruction generator | `cim/v23/examples.py` pattern | emits the regression format; round-trips through the model |
| 7. architectural verification | model as golden reference | coverage of every instruction × mask source × aliasing case of §4.2 |

Out of scope for both tracks until decided:
- RISC-V integration;
- new SA topologies;
- changes to the ISA.
