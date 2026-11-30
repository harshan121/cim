# Next experiments: minimal, discriminating, ranked

**Status:** final for this session. The reduced-circuit sweeps are complete:
- t_lpost +4 → +4 ticks shift completion 1:1;
- t_lset 6 → setup failures;
- 200 ps strobe → pulse-width failures;
- FF → hold ≥ 99 ps;
- tight producer → consumer pairs → correct.

Nothing here is a full-array campaign. The one full-macro experiment (§1) is a **shortened** program and **needs approval** before it runs.

## 1. The single most informative next experiment

**Contract validation on the complete 16 × 64 I+ macro, shortened program, SS 1.08 V −40 °C.** It reproduces the failure before claiming the fix.

| Field | Content |
|---|---|
| Hypothesis | The 64-column failure is a completion-contract defect. With an explicit post-capture interval (or dependency-aware issue), the unchanged circuit meets setup, hold, pulse-width, dependency and writeback requirements, and every result is valid inside its declared window. |
| Reference circuit | `scale21` 16 × 64 I+, tuned timing (t_sa 28, t_dev 26, t_lset 10), existing tree (G = 16, cbuf 2.4), command 12 pattern |
| Proposed modification | schedule only: **`t_lpost` = 4** after each local-transfer strobe (M2-lite). Reduced circuit at SS: 0 completion violations, setup / hold unchanged. Same circuit, same netlist except the stimulus. Optional second point: `t_lpost` = 0 with a dependency-aware check (M3). |
| Controlled variables | array, devices, tree, corner, data pattern (seed 7), operands, ideal controller |
| Program | CAR ← 1; ADD (CAR update); **RES ← CAR immediately**; OPR (RES consumer); TAG ← 1; TAG ← CAR (1 → 0 everywhere); WB TAG-masked (nothing written); RES ← 0; WB unmasked; READ of both written rows. About 12 commands, about 25 ns. |
| PVT | SS 1.08 V −40 °C (completion), then FF 1.32 V 125 °C (hold), each about 1 h |
| Measured | per-column capture class (`checker21`), setup / hold / pulse width at all four groups (all group clocks are now saved), latest valid against the window end, writeback polarity and cell contents, disturbance, sense margin, energy |
| Success | 0 architectural failures; every result valid by its window end (M2) or by its first consumer (M3), with a guard band ≥ the larger of 3σ of the reduced-model error and 10 % of the launch-to-valid time, until Monte Carlo provides a variation-based guard |
| Failure | any setup / hold / pulse-width / dependency / writeback failure, or a valid time later than the reduced model predicts by more than its 1 % correlation error plus 20 ps |
| Expected decision | adopt M3 (static valid-by table), or M2 with k ticks, as the architectural contract for I+ **and B2** (identical local-transfer path) |
| Cost | 2 runs × about 1 h, 1.7 GB each (the memory jump does not occur on short programs: the 16.9 ns test stayed at 1.7 GB) |

**Guard-band derivation [A].** The deterministic sources available now:
- reduced-model error ≤ 1 % (≈ 7 ps of 722 ps);
- clock skew ≤ 3 ps;
- schematic wire uncertainty: +20 ps (C × 1.5) to +68 ps (R × 10 / C × 2.5) at 64 columns.

Local mismatch (Monte Carlo, not started) is **missing**. An interim guard of 2 ticks (100 ps) covers the deterministic terms, the pessimistic wire case and about 30 ps for variation. It must be replaced by a statistically derived value.

## 2. Further inexpensive experiments (ranked by information per cost)

| # | Experiment | Hypothesis / decision | Cost |
|---|---|---|---|
| 2 | ~~B2 differential row sweep~~ **done** | measured ≈ 4× rows (256 vs 64 at SS) | – |
| 3 | `dff_q2` in the reduced 64-column circuit at SS (swap RES / TAG / CAR registers) | −70 ps clk → valid without new hold / pulse-width failures at array level | ≈ 5 min |
| 4 | ~~Skip precharge before writes~~ **done** | I+ rejected (disturbance up to 0.337 V at FF); B2 accepted | – |
| 4b | B2 row sweep in the **full** B2 sensing path (`col_conv21` differential SA, t_dev re-tuned for 128 / 256 rows) | confirms the density advantage with B2's own SA, not the split-cell proxy | ≈ 30 min, single column |
| 5 | ~~LE-sized global driver at 256 columns~~ **done** | G1 measured 449 ps (model 427, +5 %) | – |
| 6 | Wire sensitivity at 64 / 256 columns (queued) | model predictions (317 / 365 ps at 64 columns) hold | 2 × 5 min |
| 7 | First layout slice (`physical_implementation_roadmap.md` §4) | column-unit area and RES-net C | days of layout; first physical milestone |

## 3. Not recommended now

| Option | Reason |
|---|---|
| Local pulse generation, replica timing, asynchronous completion | the causes they address (pulse integrity, PVT tracking of sensing) are not the measured causes |
| 64 × 64 / 128 × 64 full arrays | memory (> 8 GB on this machine) and runtime. The reduced-circuit and row-column decomposition answers the control question; the full array belongs to the 32 GB machine, after the contract is fixed |
| Monte Carlo | excluded by instruction; it is the next phase after the deterministic contract is fixed |
