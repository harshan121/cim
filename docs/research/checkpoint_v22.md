# V2.2 reproducible checkpoint (2026-12-02)

**Commit:** the commit that adds this file, on branch `cim-v2.1-optimization` (parent `e17dd6e`).

**Report:** `docs/research/v22_sensing_experimental_validation.md`. It holds the measured, analytical, extrapolated and unresolved classification (§10–§11).

## 1. Experiment status

| Experiment | Status | Runs | Key result file |
|---|---|---|---|
| E1 extraction (bitline coupling, FasterCap / 2.5D) | complete (e17dd6e) | 12 | `results/v2.2/e1_blcap.json` |
| E1 coupling × aggressor matrix, I+ and B2, 16 / 128 rows, SS / FF | **complete** | 564 / 564 (231 from e17dd6e) | `results/v2.2/e1_coupling.json`, `e1_summary.json` |
| E1 corrected aggressor timing (audit A4) | **complete** | 72 | same |
| E1 w_min under coupling (SS, 128 rows) | **complete**; 2 min-pitch cases fail at every probed window | 8 searches | `e1_summary.json` (`wmin_ss128`) |
| E3 real B2 vs I+: guarded w_min, I+ 16–256 rows, B2 16–512 rows, SS / TT / FF | **complete**, all bracketed | 34 searches + 14 B2 102 mV variants + 6 no-coupling | `results/v2.2/e3_rows.json` |
| E3 development trajectories | **complete** | 52 | cache (`traj`) |
| E3 signal / restore energy / kickback / t_res at the as-built windows | **complete** | 51 | cache (`sig`), `e3_rows.json` (`signal`) |
| E3 V_crit spot checks (16 / 128 rows, SS / FF) | **complete** | 8 searches | `e3_rows.json` (`vcrit`) |
| E2 Vref 0.70 / 0.75 / 0.80 / 0.83 / 0.86 × VDD, SS 128 / 192 / 256, FF 128 / 256 | **complete**, all bracketed | 25 searches | `results/v2.2/e2_vref.json` |
| E4 standby | complete (e17dd6e) | 24 | `results/v2.2/e4_standby.json` |
| Cost model, standby in energy per operation, break-even, matched 64-column energy | **complete** [A from M] | – | `results/v2.2/ana22.json`, `kbl22.json` |
| 32 × 64 full arrays, I+ and B2, SS (added 2026-12-03) | **complete**: 1 mismatch each (known `LOCAL RES ← CAR`); margin I+ 351 / B2 371 mV; fixture agrees within 2–8 mV at the real window; enable-path delay grows with N (report §13) | 2 | `results/v2.2/fullarray_32x64.json` |
| 64 × 64 full arrays | **not run**: deferred until the V2.3 sensing selection; B2 as-built schedule projected to fail at 64 rows (report §13.3) | – | – |

**Run totals:** 1,051 new simulations (≈ 50 CPU-h, including a 48 min system suspend) plus 329 reused results. No simulation was run twice.

## 2. Result tables (summary; full tables in the report)

### 2.1 Row capacity inside the window, guarded (149 mV), foundry coupling

| | SS | TT | FF |
|---|---|---|---|
| I+ at its window (1.03 / 1.14 / 1.19 ns) | 139 | 266 [X] | 365 [X] |
| B2 at its window (0.45 / 0.55 / 0.515 ns) | 171 | 461 | 595 [X] |
| B2 at the I+ window | 476 | 1065 [X] | 1459 [X] |
| B2 / I+ at equal window | 3.42 | 4.0 [X] | 4.0 [X] |
| B2 / I+ at as-built windows | 1.22 | 1.73 | 1.63 |

### 2.2 I+ rows at SS against the reference

| Vref × VDD | 0.70 | 0.75 | 0.80 | 0.83 | 0.86 |
|---|---|---|---|---|---|
| Rows (1.03 ns window) | 139 | 157 | 170 | 188 | 200 |

At 0.86 × VDD, 256 rows needs a 1.25 ns window.

### 2.3 Predictions

| Prediction | Measured | Verdict |
|---|---|---|
| Slope ratio = swing ratio | 3.24 / 3.46 / 3.55 against 3.23 / 3.37 / 3.47 | validated |
| Rows at equal window | 3.42× against 3.6× | validated |
| Margin ratio at 16 rows | 2.42× against 2.55× | validated |
| Regeneration ratio | 3.04× against 4.1× | partly |
| Vref gain | 1.22× / 1.43× against 1.34× / 1.65× | rejected in magnitude |

### 2.4 E1 coupling

| Layout | Result |
|---|---|
| Foundry | Both columns pass every scenario; w_min unchanged |
| Minimum pitch, unshielded | Both fail (I+ 7 / 8, B2 6 / 8 scenarios at SS, 128 rows) |

### 2.5 Energy, equal capacity, I+ / B2 1 × 256

| Configuration | Energy | Latency | EDP |
|---|---|---|---|
| I+ 1 × 256 | 0.92 | 0.85 | 0.78 |
| I+ 2 × 128 | 0.75 | 0.74 | 0.55 |
| I+ 4 × 64 | 0.68 | 0.73 | 0.49 |

- 4 × 64 break-even at FF: 1.9 % duty.
- Matched 16 × 64: no break-even; I+ / B2 energy 0.83 at d = 1, 0.67 (FF) as d → 0.

## 3. Remaining limitations

1. Rows > 16 are from the reduced real-column circuit (neighbouring SAs lumped). The full arrays are reserved for the MacBook.
2. The guards are deterministic (149 mV; B2 102 mV variant reported). No Monte Carlo was run (by instruction).
3. The Vref source is ideal at the pin. The generator and the decoder / control standby are not modelled.
4. The lumped Vref dummies are +18 mV optimistic for the I+ dynamic margin.
5. The split-WL cell has no layout. The Metal2 shields must be kept (E1).
6. Dual-mode sensing and the shared periphery are analytical.
7. The two minimum-pitch `cell_left` w_min searches are unresolved: they fail at every probed window.

## 4. Environment

| Item | Pin |
|---|---|
| Simulator | ngspice-47, PSP103 OSDI (as V2.1) |
| PDK | IHP-Open-PDK e73adb4045731ddec21634146d536380057f6a26 |
| Extraction | KPEX 0.11.1, KLayout 0.30.14, FasterCap 6.4.0 (`pex_toolchain.md`) |
| Machine | 20 threads, 14 GB RAM; every run under systemd MemoryMax with MemorySwapMax = 0; largest ngspice process 270 MB (B2, 512 rows) |

## 5. Result file hashes (sha256, first 16 hex digits)

| File | sha256 |
|---|---|
| `results/v2.2/e3_rows.json` | `17ebaae137bea1bd` |
| `results/v2.2/e2_vref.json` | `4a1c8948baee48c7` |
| `results/v2.2/e1_summary.json` | `604a4dd4def34d9c` |
| `results/v2.2/e1_coupling.json` | `48713ca05270b583` |
| `results/v2.2/wmin22.json` | `ab4303661e1c8ffb` |
| `results/v2.2/kbl22.json` | `775aaf9b9ddb7b36` |
| `results/v2.2/ana22.json` | `5290fe4a698ef0b3` |
| `results/v2.2/e4_standby.json` | `50f211db26532897` |
| `results/v2.2/e1_blcap.json` | `2f565c8efbdebf92` |
| `results/v2.2/cache22.jsonl` | `7ff55e4ac4014263` |
| `results/v2.2/cache22_sig.jsonl` | `4d1ba2b903078055` |
| `results/v2.2/cache22_confirm.jsonl` | `418f27446c37f945` |
| `results/v2.2/cache22_e1.jsonl` | `1d97670760c550c3` |
| `results/v2.2/cache22_e1c.jsonl` | `1c6e97f76c03c502` |
| `results/v2.2/cache22_vcrit.jsonl` | `cdb4bdded4abc742` |

**What the cache holds:**
- `results/v2.2/cache22*.jsonl` hold every reduced result of V2.2: 1,380 entries, about 2 MB, no raw waveforms.
- A rerun of any command reads them and simulates only missing cases.

**Raw waveforms:** not kept (reduced in the worker, by design). Regenerate a single case with `keep_wave` through `col22.reduce`.

## 6. Exact continuation commands

```bash
cd /home/harshan/cim-v0-archi
git checkout cim-v2.1-optimization            # this checkpoint
python3 scripts/v22/run22.py status           # expect: traj 52/52, E1 564/564, signal 51/51
```

**Regenerate every derived table and figure from the cache.** No simulation; under a minute.

```bash
python3 scripts/v22/ana22c.py && python3 scripts/v22/ana22.py && python3 scripts/v22/fig22.py
```

**Verify that the cache is complete.** `run22.py status` must show traj 52 / 52, E1 564 / 564 and signal 51 / 51.

Re-running `confirm` is **not** simulation-free. Its 6-probe budget applies per run, so it resumes the two unresolved minimum-pitch `cell_left` searches (I+ and B2, SS, 128 rows) from their brackets and probes 6 more windows each. Every other search is fully cached.

A check run (2026-12-02, stopped and discarded) had already found both still failing:
- I+ at 1.05–1.15 ns;
- B2 at 0.95 / 1.00 ns, where pattern 10 fails and pattern 00 passes.

Run it only to resolve those two searches:

```bash
CIM_WORKERS=4 CIM_CACHE_TAG=mp python3 scripts/v22/run22.py confirm
```

**Keep long runs alive** on a laptop: wrap them in an idle-sleep inhibitor.

```bash
systemd-inhibit --what=sleep:idle --why="CIM sims" <command>
```

**32 × 64 addendum (2026-12-03).** Runs and analysis:

```bash
systemd-run --user --unit=v22f-32x64 -p MemoryMax=9G -p MemorySwapMax=0 bash -c \
  '/usr/bin/time -v python3 scripts/v21/scale21.py i21fb 32 64 ss 1.08 -40 28 26 10 1 > results/v2.2/fullarray_i21fb_32x64_ss.log 2>&1;
   /usr/bin/time -v python3 scripts/v21/scale21.py conv21 32 64 ss 1.08 -40 25 14 10 0 16 > results/v2.2/fullarray_conv21_32x64_ss.log 2>&1'
python3 scripts/v22/full22.py      # -> results/v2.2/fullarray_32x64.json
```

The raw waveforms (`waveforms.npz`, ~25 MB each) are git-ignored, like those of the V2.1 evidence. Summaries, meta, netlists and ngspice logs are committed.

**Next step, superseded by V2.3 (branch `cim-v2.3-reconfigurable-sa`):** 64 × 64 full arrays, I+ and B2, only after the sensing selection and with the enable path (`aen`) buffered per row group. The text below is the original plan.

- Use the V2.1 contract harness with the as-built windows. Add the measured extension where a configuration exceeds its window: I+ 64 rows SS needs w ≥ 0.50 ns (as built 1.03 ns: no extension).
- Start command (see `checkpoint_v21.md`):

  ```bash
  python3 scripts/v21/ctrl/contract21.py i21fb ss 1.08 -40 16 8
  ```

  It needs a row-count parameter for 32 / 64 rows. That parameter is to be added on the MacBook, together with the B2 equivalent.
- Compare against `e3_rows.json`: rows 32 / 64, I+ and B2, SS / TT / FF (pre-sense, dynamic margin, disturb, restore energy). The fixture's lumped-Vref error (§3, item 4) is then measured directly.
