# V2.1 reproducible checkpoint (2026-12-01)

**Commit:** tagged `v2.1-decision-2026-12-01` (this file is added in the tagged commit; parent fb638ce).

**Purpose:** freeze the evidence behind `architecture_decision_v21.md`. Measured, analytical, provisional and unvalidated items are classified there.

## Environment

| Item | Pin |
|---|---|
| Simulator | ngspice-47, PSP103 OSDI (`scripts/v21/queue/check_env21.py` prints and checks them) |
| PDK (models) | IHP-Open-PDK e73adb4045731ddec21634146d536380057f6a26, unchanged |
| PDK tech (DRC / LVS / Magic / netgen) | separate sparse checkout of the same commit |
| Extraction | KPEX 0.11.1, KLayout 0.30.14, FasterCap 6.4.0, Magic 8.3.709 (`pex_toolchain.md`) |
| Machine | 14 GB RAM; every job in systemd units with MemoryMax and MemorySwapMax = 0 |

## Commands for the key results

| Result | Command |
|---|---|
| Full-array contract, SS / FF (≈ 93 min each, ≤ 3.6 GB) | `python3 scripts/v21/ctrl/contract21.py i21fb ss 1.08 -40 16 8`; `... ff 1.32 125 16 8` |
| Reduced contract | `python3 scripts/v21/ctrl/dep21.py ss 1.08 -40 10 16 500 strict_l16_s8 8 [t_carq]` (≈ 15 min) |
| Timing budget and diagram | `python3 scripts/v21/ctrl/budget21.py` |
| Completion (any stored run) | `python3 scripts/v21/ctrl/completion21.py <evidence_dir>` |
| Strategy cost | `python3 scripts/v21/ctrl/strategy21.py characterization/v21_primitive_costs_ss64.csv ss 64 results/v2.1/ctrl/contract_k.json` |
| Trees and wire corners | `python3 scripts/v21/ctrl/scal21.py <variant> ss 1.08 -40 <R×> <C×> ss_1.08_-40 [nom]` (≈ 5 min) |
| Wordline | `python3 scripts/v21/wl21.py 128,256 ss:1.08:-40,ff:1.32:125 wl21_wide.json` (`CIM_WORKERS=2`) |
| Capacitance structures | `capstruct21.py` (KPEX venv python) → `pass3.sh` → `pex_summary21.py` |
| 2 × 128 package (not launched) | `python3 scripts/v21/queue/prep_2x128.py 18 11 2` (netlist sha256 must match) |

## Result file hashes (sha256, first 16 hex digits)

| File | sha256 |
|---|---|
| `results/v2.1/ctrl/contract21_i21fb_ss_1.08_-40_l16_s8.json` | `39d0100677478fa9` |
| `results/v2.1/ctrl/contract21_i21fb_ff_1.32_125_l16_s8.json` | `e5d756aebaecbe93` |
| `results/v2.1/ctrl/dep21_ss_1.08_-40_strict_l16_s8.json` | `5007fe3196ccf6cf` |
| `results/v2.1/ctrl/dep21_ff_1.32_125_strict_l16_s8.json` | `b587cfeeb6dc0d2c` |
| `results/v2.1/ctrl/dep21_ss_1.08_-40_tight_l16_s8.json` | `e7914b094313a85e` |
| `results/v2.1/ctrl/dep21_ss_1.08_-40_strict_l16_s8_cq2.json` | `f18ee13014eec627` |
| `results/v2.1/ctrl/dep21_ff_1.32_125_strict_l16_s8_cq2.json` | `cf1e0f217bba5dcb` |
| `results/v2.1/ctrl/budget21.json` | `848ed6fc2cd8e216` |
| `results/v2.1/ctrl/contract_k.json` | `568eb14da26dc4a4` |
| `results/v2.1/ctrl/strategy21_64_tt.json` | `ba680dee134d2b62` |
| `results/v2.1/ctrl/strategy21_64_ss.json` | `5bcdfaa51a87a427` |
| `results/v2.1/ctrl/completion21_scale_conv21_16x64_ss_1.08_-40.json` | `727b898c899c8ed0` |
| `results/v2.1/ctrl/checker_real21_rerun.json` | `e49957d0463f1cbf` |
| `results/v2.1/ctrl/scal21_ctrgle_g16_ss_1.08_-40_w1.9_4.59_sss_1.08_-40_nom.json` | `a1969dfe8e35af78` |
| `results/v2.1/ctrl/scal21_gle_g16_ss_1.08_-40_w1.9_3.19_sss_1.08_-40_nom.json` | `87e6183ecfc34bd7` |
| `results/v2.1/ctrl/scal21_hier3gle_g16_ss_1.08_-40_w1.9_3.19_sss_1.08_-40_nom.json` | `5ba2c90697e7f890` |
| `results/v2.1/wl21_wide.json` | `c3e82d3112e915c1` |
| `results/v2.1/ctrl/wire21.json` | `3f4ec80272a97c30` |
| `results/v2.1/pex/cap_summary.json` | `beda6ff337c99e4d` |
| `results/v2.1/queue/prep_2x128/config.json` | `a7d3a200b1e5abbd` |
| `results/v2.1/queue/prep_2x128/netlist.sha256` | `be78dc53685e0c02` |
| `characterization/v21_primitive_costs_ss64.csv` | `77a8ce98057fa89d` |
| `characterization/v21_benchmarks_ss64.csv` | `adf23c1cab092abe` |

## Preserved failure evidence (D7)

- `results/v2.1/evidence/scale_i21fb_16x64_ss_1.08_-40_rs` (+ `_EVALFAIL`, `_PARTIAL`): I+ SS, the completion failure;
- `results/v2.1/evidence/scale_conv21_16x64_ss_1.08_-40`: B2 SS, the same failure.

Together they show the shared local-transfer / control bottleneck.

Large waveforms (`waveforms.npz`) are gitignored by policy and remain on the source machine (`scripts/v21/queue/export21.sh` packs them for migration).
