# Matched I+ vs B2 comparison under the validated execution contract (TT and SS, 64 columns)

**Basis:**
- Both architectures run on complete 16 × 64 transistor-level arrays at TT 1.2 V 27 °C and SS 1.08 V −40 °C [M-arr].
- Per-command energy and latency come from those runs (`characterization/v21_primitive_costs_{tt,ss}64.csv`).
- The command streams come from the functional model (`bench21`); all 42 workloads are correct on both architectures.
- Strategies (`strategy21.py`) are applied **identically** to both architectures with **each architecture's own measured** completion need (`results/v2.1/ctrl/contract_k.json`).

Labels as in `timing_closure_validation.md`.

## 1. Both architectures had the same defect; both get the same contract

| SS 16 × 64 full array | I+ | B2 |
|---|---|---|
| Architectural mismatches (old harness) | 1: `LOCAL RES ← CAR` | 1: `LOCAL RES ← CAR` |
| Local-transfer valid after window end (worst) | 640 ps | 640 ps |
| Sense-command valid after window end (worst) | 290 ps | 290 ps |
| Contract need (100 ps guard) | k_local 16, k_sense 8 | k_local 16, k_sense 8 |

[M-arr, `completion21`]

- B2's OPA register (LOADA) cannot be observed: its output is not saved. k_sense is applied to LOADA conservatively, which penalises B2 slightly (it has 2 sense commands per two-operand operation).
- **No comparison below sets a contract-correct I+ against a contract-violating B2, or vice versa.**

## 2. Cost of timing closure (geomean over 42 workloads, latency × M1) [A from M]

| Strategy | I+ | B2 | Description |
|---|---|---|---|
| A: uniform +16 ticks per command | 1.265 | 1.300 | simplest controller; every result in its own window |
| B: primitive-specific (+16 local, +8 sense, 0 write) | **1.106** | **1.129** | every result in its own window |
| C: dependency-aware (existing issue, interlock, one completion tail per workload) | **1.006** | **1.004** | needs a static valid-by table and an interlock; no stalls at 64 columns (dependency slack ≥ 153 ps at SS [M-red]) |

**Idle energy** of the extension ticks (upper bound from the quietest measured 1 ns: I+ ≤ 200 µW, B2 ≤ 673 / 531 µW at TT / SS) adds:
- under A: ≤ 2 % (I+) / ≤ 7 % (B2) to EDP;
- under B: ≤ 1 / 3 %;
- under C: ≈ 0.

## 3. I+ / B2 ratios by strategy (geomean, 42 workloads)

| | Energy | Latency | EDP (EDP with idle upper bound) |
|---|---|---|---|
| TT, M1 (reference, contract-violating) | 0.831 | 0.778 | 0.647 |
| TT, A | 0.831 | 0.757 | 0.629 (0.599) |
| TT, B | 0.831 | 0.762 | 0.634 (0.620) |
| TT, C | 0.831 | 0.779 | 0.648 (0.647) |
| SS, B | 0.830 | 0.762 | 0.633 (0.616) |
| SS, C | 0.830 | 0.779 | 0.647 (0.647) |

**Timing closure does not change the relative merits.** Strategies A and B even favour I+ slightly, because B2 issues more sense commands. The B2-only option of skipping precharge before writes (measured safe for B2, unsafe for I+) moves the M1 / C ratios to latency 0.82 and EDP 0.68 (`architecture_tradeoff_study.md`).

## 4. Arithmetic and kernels (64 lanes; per lane; strategy B, valid in own window; C in brackets)

| Workload | Energy / lane, TT (fJ), I+ / B2 | SS | Latency (ns), I+ / B2 | EDP I+ / B2 |
|---|---|---|---|---|
| 8-bit add | 2821 / 3268 | 2201 / 2525 | 53.9 / 73.5 (49.9 / 66.3) | 0.63 |
| 16-bit add | 5627 / 6521 | 4387 / 5036 | 106.4 / 145.6 (99.2 / 132.0) | 0.63 |
| 32-bit add | 11238 / 13028 | 8758 / 10057 | 211.2 / 289.6 (197.6 / 263.2) | 0.63 |
| 8 × 8 multiply | 22188 / 26310 | 17054 / 20053 | 530.8 / 681.6 (489.2 / 614.4) | 0.66 |
| 16 × 16 multiply | 81263 / 98328 | 62394 / 74862 | 1900 / 2515 (1766 / 2278) | 0.62 |
| 8-bit accumulate, 8 terms | 22568 / 26146 | 17605 / 20201 | 431.6 / 588.4 (399.6 / 530.8) | 0.63 |
| 8-bit accumulate, 32 terms | 89904 / 104221 | 70067 / 80457 | 1689 / 2316 (1580 / 2105) | 0.63 |
| 16-bit multiply-add | 4761 / 5866 | 3651 / 4462 | 110.8 / 149.2 | 0.60 |
| GF(2) dot, 8 | 3492 / 4308 | 2730 / 3401 | 85.3 / 102.9 | 0.67 |
| random AIG, 24 nodes | 5618 / 7297 | 4384 / 5779 | 137.9 / 183.9 | 0.57 |
| **long feedback chain** | 1751 / 2017 | 1335 / 1544 | **50.5 / 45.5** | **0.96** |
| **16-input parity** | 2335 / 2676 | 1777 / 2044 | **68.2 / 60.1** | **0.99** |
| **bitmap filter, 8** | 1167 / 1358 | 893 / 1044 | **32.9 / 30.9** | **0.92** |

**Energy per useful operation (SS, strategy B, per lane):**
- 8-bit add: I+ 2.20 pJ against B2 2.53 pJ.
- 8 × 8 multiply: I+ 17.1 pJ against B2 20.1 pJ.

**Where I+ does not convincingly win.** Single-operand feedback chains (long feedback chain, 16-input parity, bitmap filter):
- B2 is 7–13 % faster;
- EDP is within 1–8 %;
- I+'s only remaining advantage there is about 13 % energy.

These workloads are B2's (or equal) [A from M].

## 5. Timing margins, area, control overhead

| | I+ | B2 | Label |
|---|---|---|---|
| Worst sense margin, SS / TT | 370 / 413 mV | **944 / 1261 mV** | [M-arr] |
| Worst RES setup slack, SS / TT (full program) | 128 / 390 ps | 218 / 390 ps | [M-arr] |
| Worst setup slack anywhere, SS (CAR in ADD, SA path) | 77 ps | not observed (no reduced B2 circuit) | [M-red] |
| Worst hold slack, FF (reduced) | 98 ps | (same local path) | [M-red] |
| Disturbance, SS / TT | 0.107 / 0.142 V | 0.105 / 0.136 V | [M-arr] |
| Rows per column unit inside the SS window | 64 | 256 (differential sensing) | [M, single column] |
| Column-unit transistors | 219 | 224 | [code] |
| Cell area | 3.0 µm² × 1.1 (split wordline) [E] | 3.0 µm² (IHP 6T pitch 2.81 × 1.07 µm) | [PDK-ref] |
| Storage density at the rows each supports | 1 | ≈ 2.3–2.6× | [E] |
| Control distribution share of command energy (TT / SS) | 33.6 / 34.0 % | 31.9 / 31.7 % | [M-arr, rails] |

- **Control distribution is a third of all command energy** in both designs. It is the largest single energy term that the architecture controls, through the number of distributed nets and the tree sizing.
- **Throughput per area [E].** At 16 rows both column units are periphery-dominated: cells are 6–9 % of the column area at 2.5–4.0 µm² per transistor. Throughput per area therefore follows the latency ratio: I+ ≈ 1.3× B2 for arithmetic (strategy B or C).
- At equal storage, B2's 4× rows move the comparison toward B2 for capacity-bound use.

## 6. Verdict (unchanged by timing closure; now on a contract-correct basis)

- **I+ for compute-dense SIMD arithmetic and multi-operand logic:** EDP 0.60–0.67 of B2, energy 0.83, latency 0.76–0.78.
- **B2 for:**
  - capacity: ≈ 4× rows per column unit;
  - robustness: 2.5× the sense margin at SS;
  - single-operand feedback chains: faster, EDP within 1–8 %.
- **The timing contract is common to both**, because their local-transfer path is the same circuit. It does not discriminate between them.
