# V2.1 implementation plan (as executed)

**Branch:** `cim-v2.1-optimization`, from `cim-v2-circuit-audit` @ `7d7c404`.

**Policy:**
- **References unchanged.** The validated references (`column_unit_v2r` = I_ref, `column_unit_v2` = A), the V2 Python model and the RTL are not modified.
- **New code paths:** `spice/v21/`, `scripts/v21/`, `cim/v21/`, `results/v2.1/`, `docs/v2.1/`.
- **No Monte Carlo, layout or accelerator work.**
- **Ideal sources and excluded energy are stated** wherever used.

| Phase | Content | Status / documents |
|---|---|---|
| 0 | Regressions; inspection; reproduction of 6 reference cases with retained netlists, logs and raw waveforms; controller tick breakdown; timing erratum | done: `reference_reproduction.md` |
| 1 | Operand-aliasing bug in `cim/v2/kernels.py` (A + A computed as 0 + 0); tests; ISA / kernel / circuit restriction levels | done: `functional_corrections.md` |
| 2 | Transistor-level conventional baseline B2 (6T array, one differential SA, operand register, same optimized datapath); B1 / B3 analytical from measured parts | done: `conventional_baseline.md` |
| 3 | Datapath candidates I_ref, I_direct, I_lut (+ I+ with feedback); 4-bit truth table; MAJ via carry | done: `datapath_candidates.md` |
| 4 | Local state transfers; native operand inversion and carry-only execution; RES feedback | done: `local_state_optimization.md`, `operand_inversion.md`, `result_feedback.md` |
| 5 | Wordline driver (15 T → 4 T); selective activation (single-SA reads, operation-dependent strobes) | done: `wordline_optimization.md`, `selective_activation.md` |
| 6 | Measured control-pin loads; hierarchical control tree; verification in instantiated arrays | `control_distribution.md` |
| 13 | Instantiated arrays 16 × 8 … 64 × 64 | `scalability.md` |
| 7 | Boolean graph mapping and cost model with / without feedback | `computational_mapping.md` |
| 8 | Matched benchmarks (arithmetic, Boolean, layouts) | `benchmark_methodology.md`, `benchmark_results.md` |
| 9 | Stage A–D verification | `verification_results.md` |
| 10 | Pareto comparison and selection | `energy_area_comparison.md`, `architecture_selection.md`, `final_report.md` |

**Common harness.** All circuit candidates and the conventional baseline run in `scripts/v21/macro21.py`:
- the same generator, sequencer, control buffers, wordline loading and measurements;
- I_ref itself is re-run inside it, as the `iref` mode;
- the harness is validated against the RTL-driven reference in `reference_reproduction.md` §4.

**Run manifest:** `results/v2.1/RUN_MANIFEST.md`. For every experiment it gives the purpose, circuit version, configuration, command, result and evidence location.
