# V2.4 Track A step 1–2: 64 × 64 full-array regression on the MacBook

This guide covers the first V2.4 step in `v23_handover.md`: the transistor-level regression of the frozen A2 macro
on the complete 64 × 64 array.

- **Starting point:** tag `v2.3-architecture-freeze`. The architecture is unchanged.
- **Branch:** `cim-v2.4-full64-mac` contains everything this run needs.

## 1. What runs

| item | value |
|---|---|
| circuit | `macro21` `Cfg(arch='i21', rowctl='W5', fuse=True)`, frozen schedule `verify23.FROZEN`, **64 rows × 64 physical columns, no virtual columns** |
| control tree | hierarchical: 4 groups of 16 columns, global and local buffers 2.4 µm, the tree validated on the 16 × 64 / 32 × 64 arrays (`scale21`, `contract21`). The reduced verify23 circuit used a flat 4-column tree |
| programs | `v23` (26 SPICE commands, 76.9 ns) and `v23x` (24 commands, 68.4 ns): the verify23 / verify23x programs with their 4-column data, masks and operand rows tiled over the 64 columns (column c behaves like reduced column c mod 4). Other rows are random (same seeds as the reduced runs) |
| probed cells | all 64 columns of every row the program touches, plus rows 0 and 63: 768 cells (v23) and 512 cells (v23x) |
| corners | SS 1.08 V −40 °C, TT 1.2 V 27 °C, FF 1.32 V 125 °C; guard G = 114.7 / 134.5 / 153.7 mV |
| netlist | about 1.9 MB, 4 609 top-level instances, about 2 500 saved vectors (v23), `tran 10p` |

## 2. Checks and PASS criterion

All checks are applied at each command's **own** window end. A fused sense → WB pair counts as one command, as in
verify23.

| check | source | what it covers at full scale |
|---|---|---|
| RES / CAR / TAG of all 64 columns, every probed cell, written cells \|q − qb\| ≥ 0.9 VDD | `verify23.strict` | functional state |
| far-end WL (column 63) < 10 % VDD at every SAE, precharge and command end | `verify23.strict` | W5 t_off with the real 64-column WL. PRE / SAE are taken at group 0, the earliest edge (conservative) |
| sense margin ≥ G for every column at SAE | `macro21.evaluate` | margin with the real WL and bitline loading |
| RES setup / hold per column at its own group clock | `macro21.evaluate` | hold ≥ 0 at FF |
| every RES / CAR / TAG capture of all 64 columns: capture class, setup, hold, completion slack | `contract21.check` (fusion-aware window) | **CAR-in-ADD setup (t_carq 2, target ≥ 100 ps), RES ← CAR completion, k 16 / 8.** Until now these were checked only at reduced scale |

**PASS** requires all of the following:
- 0 strict failures;
- 0 evaluate mismatches;
- 0 contract failures;
- margin ≥ G.

The CAR-in-ADD setup target is reported separately as `car_add_setup_target_met`.

## 3. Setup on the Mac (once)

```bash
git clone git@github.com:harshan121/cim.git && cd cim && git checkout cim-v2.4-full64-mac
bash scripts/v24/setup_macos.sh        # Homebrew deps, ngspice 47 (OSDI), PDK e73adb4, OpenVAF from source, .osdi
bash scripts/v24/setup_macos.sh check  # report only
export CIM_NGSPICE=~/eda/ngspice/bin/ngspice PDK_ROOT=~/eda/IHP-Open-PDK PATH=~/eda/venv/bin:$PATH
```

The setup script mirrors `docs/spice_env.md` with three differences:
- **OpenVAF-reloaded:** there is no macOS binary on the download page, so it is built from source with Rust and Homebrew LLVM 18. Linux used the binary `20260616-3-g0e83f1ed`.
- **OpenMP:** ngspice is built without it. Runs use 1 thread, as on Linux; `CIM_OMP_THREADS` can override this.
- **Python:** a venv in `~/eda/venv`.

## 4. Toolchain equivalence (must pass first)

```bash
python3 scripts/v24/full64.py smoke tt     # 8 × 8 array, group-4 tree, 5 commands: ~2 min, 0.2 GB
python3 scripts/v24/check_mac.py tt        # compares with results/v2.4/reference/full64_smoke_tt_linux.json
```

The comparison requires:
- the same PASS result and failure counts as the Linux run;
- margin within 2 mV;
- setup and hold within 10 ps;
- energy within 1 %.

Linux reference values:
- PASS;
- margin 333.6 mV;
- CAR-in-ADD setup 1126 ps;
- RES setup 851 ps, hold 511 ps;
- energy 7979 fJ.

If the result is `NOT EQUIVALENT`, do not start the 64 × 64 runs.

Optional, stronger check (about 25 min): `python3 scripts/v23/verify23.py run tt`. Compare the result with the stored
`results/v2.3/verify23_i21_tt.json`: margin 267.0 mV, 0 strict failures. This run overwrites that file, so restore
it afterwards with `git checkout results/v2.3/verify23_i21_tt.json`.

## 5. The runs

```bash
python3 scripts/v24/full64.py netlist v23 ss       # optional: generate only, prints size / vectors
PAR=1 bash scripts/v24/run_full64.sh               # queue: v23 SS, FF, TT, then v23x SS, FF, TT
PAR=2 bash scripts/v24/run_full64.sh v23:ss v23:ff # explicit subset
```

- The queue runs under `caffeinate`, skips runs that already finished, and is safe to restart.
- Logs go to `results/v2.4/logs/`.
- A stored run can be re-evaluated without SPICE: `python3 scripts/v24/full64.py eval v23 ss`.

**Expected cost, extrapolated:**
- On the Linux PC, 32 × 64 runs took 4.2–5.1 h at a 7.1–7.3 GB peak, with a shorter program.
- 64 × 64 doubles the cell count, and these programs are longer. Plan for roughly 10–20 h and 12–16 GB per run.
- The real numbers are recorded per run in `evidence/<run>/run.json` (`wall_h`, `peak_rss_GB`).
- Use `PAR=1` below 32 GB of RAM. Run SS v23 first: it has the worst timing, and its result decides whether the rest is worth running.

## 6. Bringing results back

Commit the following on this branch:
- `results/v2.4/full64_*.json`;
- `results/v2.4/logs/`;
- `results/v2.4/evidence/*/{run.json,tb.sp,ngspice.log}`.

`waveforms.npz` is git-ignored because it is hundreds of MB; copy it separately, for example with
`rsync -av results/v2.4/evidence/ <pc>:cim-v0-archi/results/v2.4/evidence/`.

## 7. Notes recorded at migration

- **Device count with the real control tree.** The V2.3 freeze count (`count23.py`, 64 × 64) used the flat control
  distribution: A2 has 15 014 peripheral and 39 654 total devices. With the 16-column tree used here, the
  control distribution is 428 T instead of 86 T, giving **15 356 peripheral and 39 996 total**. The column unit
  (197 T) is unchanged. The relative comparison with A0 / A1 / B0 / B1 is unaffected, because the same tree applies
  to every option. This is to be reflected in the device accounting after the full-array runs.
- **contract21 on fused commands.** `contract21.check` judges each capture against its own command window. With
  fusion, the sense part of a sense → WB pair is checked at the end of the pair, as in `verify23.strict`.
  Without this, the 8 × 8 smoke test showed 2 CAR captures as `correct_after_window` inside a fused ADD → WB.
- **The PASS is not a yield claim.** A pass at 64 × 64 confirms the nominal-corner full-array behaviour. Layout,
  extraction, the Vref generator and mismatch are later Track A steps.
