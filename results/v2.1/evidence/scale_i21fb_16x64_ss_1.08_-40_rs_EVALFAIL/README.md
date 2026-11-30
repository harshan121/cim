# I+ 16 x 64, SS 1.08 V -40 C: simulation complete, evaluation failed (harness bug)

- ngspice finished normally (08:35-11:42; peak memory 5.55 GB). `out.txt.gz` holds the complete written vectors.
- Evaluation raised `KeyError: 'v(ck_res_g1)'`: the save-only vector list (commit f711996) kept `ck_res` only for
  the first and last control groups. `evaluate()` times every column against its own group's clock, so 64 columns
  (4 groups) failed, while 8 to 32 columns (1 to 2 groups) did not.
- No result is derived from this run: per-column setup / hold slack cannot be measured for groups 1 and 2.
- Fixed in the following commit (all group clocks saved). The case is re-run in full.
