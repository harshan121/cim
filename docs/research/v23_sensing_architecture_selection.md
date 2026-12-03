# V2.3 sensing architecture selection (brief §9, §10, §11)

**Result: the optimized I+ single-ended scheme (A1) is kept. The asymmetric differential pair (D1) is terminated
with negative results. No hybrid read path.**

Freeze note: the optimized I+ sensing is used unchanged in the frozen architecture A2 (`col_i21`, which is A1
without `amux21` / OPR). The status of every sensing issue is in `v23_issue_register.md` §3.

Evidence classes: [Sch] transistor-level schematic simulation (SG13G2 PSP103, estimated parasitics); [A from M]
analysis of measured simulation data; [MC] mismatch Monte Carlo, 100 samples (no yield claim).

## 1. A — optimized I+ (mandatory baseline) → selected

| item | as built (A0) | optimized (A1) | evidence |
|---|---|---|---|
| reference | Vref = 0.70 VDD | **0.80 VDD** | V2.2 E2: guarded rows rise continuously with Vref (0.70 → 0.80: 139 → 170 rows at SS); 0.80 keeps 233 mV high-side margin at 64 rows SS (> G), 0.86 would leave none (V2.2 §4 finding 3) [Sch] |
| guard G | 149 mV (V1 3σ = 102 mV + Vref allowance, applied blindly) | **\|μ\| + 3σ + 20 mV = 115 / 135 / 154 mV (SS / TT / FF)** from the Phase E MC of the as-built StrongARM (σ 30.7 / 37.2 / 43.9 mV) | §4 below; the 20 mV Vref-error allowance is an assumption (not measured) |
| development window (64 rows) | t_dev 26 ticks = 1.3 ns of enable; effective 0.82–0.87 ns at 32 rows (enable-path delay) | **t_dev 10 ticks = 0.50 ns** of enable = WL pulse ± 25 ps with W5 | `scripts/v23/iplus23.py` on the V2.2 trajectories: earliest window at 64 rows SS = 0.41 ns at Vref 0.80 / G 115 mV (0.52 ns at 0.70); +90 ps reserve for kickback (trajectories exclude it; V2.2: +90 ps at 256 rows) [A from M] |
| WL termination | WL stays on through SAE (and up to 1.1 ns after the enable falls, W0 at 64 rows) | **WL far end < 10 % VDD before SAE**: W5 row control + t_wo = 12 ticks | `v23_wordline_control_optimization.md`; checked in `verify23` |
| row timing | W0 (fan-out limited, swallows < 400 ps pulses at 64 rows) | W5 | rowctl23 [Sch] |
| comparator sizing | StrongARM 15 T, input pair 1 µm | unchanged | the window target is met with the as-built σ; upsizing (σ ∝ 1/√(WL)) is the documented next lever if the Vref allowance turns out larger |
| reference distribution | per-column `vref_tap` (2 µm decap) on a resistive Vref line | unchanged (ratio 0.80) | V2.1/V2.2 arrays; Vref ripple at SAE is inside the 20 mV allowance at 16/32 × 64 [Sch]; not re-measured at 64 × 64 |

Earliest guarded windows from the measured trajectories (`results/v2.3/iplus23.json`, G = |μ| + 3σ + 20 mV):

| rows | SS Vref 0.70 / 0.80 / 0.86 | TT 0.70 / 0.80 | FF 0.70 / 0.80 |
|---|---|---|---|
| 16 | 0.25 / 0.21 / 0.19 ns | 0.15 / 0.13 | 0.12 / 0.10 |
| 32 | 0.34 / 0.28 / 0.24 | – | – |
| 64 | **0.52 / 0.41 / 0.35** | 0.32 / 0.25 | 0.25 / 0.20 |
| 128 | 0.87 / 0.67 / 0.56 | 0.54 / 0.42 | 0.43 / 0.33 |

(The 149 mV / 0.70 column of the same script reproduces V2.2's w149: 0.55 ns at 64 rows SS vs 0.548 — the method agrees
with V2.2.) The tick schedule is corner-independent, so SS sets t_dev.

Effect on the command: the sense part becomes decode 3 + PRE 12 + PREOFF 1 + **WL 10 + WL-off 12** + SAE 28 … (66
ticks to CAP instead of 70) — slightly shorter, with a defined window, the WL off before regeneration, and a
smaller BL swing (energy, disturb). Verified at 64 rows × 4 columns, SS / TT / FF (26-command program and the ISA-coverage supplement):
`v23_final_architecture.md` §6, `v23_instruction_timing_contract.md` §3.

## 2. B — hybrid read / compute (Jeloka-style) vs a separate read SA → not adopted

In I+ a single-row READ is already a two-SA access of one row (both WLs): BL and BLB are each compared with Vref, so
read and compute share one window and one schedule. A balanced BL-vs-BLB read would develop faster: the
single-cell differential reaches 149 mV at 0.23 ns at 64 rows SS (`v23_differential_waveform_feasibility.md` §5)
against the single-ended 0.41 ns above. Options and cost:

| option | devices / column | gain | cost |
|---|---|---|---|
| separate differential read SA (B2-style) | +15 T SA + output mux ≈ +21 T | READ window 0.41 → ≈ 0.2 ns (−4 ticks of a 5.95 ns fused command, −3 %) | +11 % column devices, a second window length in the controller, a second SA offset budget |
| reconfigurable SA1 input (Vref ↔ BLB, Chen TCAS-II R-SA concept) | ≈ +4 T (2 TG) | same | mode-dependent SA input loading and kickback, extra control net, MC of a new configuration |

READ-to-row and READ-to-TAG are 40–50 % of the commands only in the select / min / max kernels; even there the gain
is < 4 % of kernel time. **Not justified**; the single-window I+ read is kept.

## 3. C — bounded asymmetric differential test → terminated (negative result)

The S1 skewed StrongARM pair (one AND and one NOR detector on BL / BLB) was evaluated in bounded steps:

| step | result |
|---|---|
| Phase B isolated screen (S1 r 1–4, l 0.13 / 0.26; S2 R-SA; S3 output-equalized) [Sch] | threshold depends on common mode (S1 r2: 17.5 → 72.5 mV over CM 0.3 → 1.0 VDD at SS) and corner (62 / 88 / 128 mV at CM 0.9 for SS / TT / FF) |
| Phase E MC [MC] | skewing does **not** reduce random offset: σ 29.9 / 35.0 / 39.1 mV (S1 r2) vs 30.7 / 37.2 / 43.9 mV (balanced S0); at SS the AND threshold minus 3σ is < 0 (63.4 − 89.7 mV) |
| Phase D column scans (real I+ column, measured row skew) [Sch] | S1 r2: no correct window at 16 rows SS; at TT a single 0.05 ns point |
| **§9C bounded test** (32 rows, skew 45 ps, **WL off 50 ps before SAE**, windows 0.15–0.55 ns, G = 0): S1 r2; S1 with weakened branch r 3 and smaller inputs (0.5 µm); S3 output-equalized / isolated (one isolation candidate) — SS and TT [Sch] | **no window in any of the six configurations**; every failure is the 01 class (both lines fall; the row skew makes D change sign), 34–36 of 36 01-cases fail per configuration; 00, 11, 10 pass everywhere (`results/v2.3/phaseD_c9.json`) |

The 01 class is the structural problem: with A = 0 and B = 1 both bitlines discharge, D = BL − BLB ≈ 0 ± (skew-,
background- and mismatch-induced error), and the AND detector must call it 0 while the NOR detector also calls it
0 — the two thresholds must straddle a quantity whose sign is not controlled. Removing the WL before SAE, weakening
the strong branch, shrinking the inputs and isolating the outputs do not change that. Per the brief, no
compensation or replica structure was added. **D1 is not carried into the PPA comparison as a passing option.**

## 4. Instruction compatibility of the asymmetric pair (brief §10)

An AND / NOR detector pair yields the minterms m3 (A·B), m0 (A̅·B̅) and m1 + m2 merged (XOR); 01 and 10 are not
distinguishable. One access therefore gives AND, OR, NAND, NOR, XOR, XNOR and ADD, but **not** ANDN / ORN / A / B /
NOT A / NOT B (asymmetric functions), native SUB or CMPSUB (they need a polarity of one operand). Recovery needs a
second access: with RES feedback (OPR) or, in the no-RES architecture B, through a temporary row. Cost on the
`arch23` workloads, priced with the same measured commands as B (`org D`, reference only):

| workload | B | D (recovered) | ratio |
|---|---|---|---|
| sub8 / sub16 | 9 / 17 cmds | 17 / 33 | 1.98× time, 1.71× energy |
| cmpu8 / cmps8 | 9 | 17 | 2.40× time, 2.25× energy |
| max8 / min8 | 28 | 36 | 1.35× |
| andn8 / andn16 | 8 / 16 | 16 / 32 | 2.0× |
| all 32 workloads, geomean | — | — | **1.26× time, 1.25× energy** |

So even a working asymmetric pair would need a faster per-command time of ≥ 26 % to break even, and would make the
column depend on a temp row for every subtract and compare.

## 5. Monte Carlo analysis (brief §11; `results/v2.3/sa23_mc.json`, 100 samples per set)

| set | corner | mean T (mV) | σ (mV) | resolved | note |
|---|---|---|---|---|---|
| S0 balanced (as built) | SS / TT / FF | 2.5 / 2.9 / 1.9 | **30.7 / 37.2 / 43.9** | 100 / 100 / 99 | the V1 baseline σ = 34 mV (TT, V1 MC) agrees with 37.2 mV within the 100-sample uncertainty |
| S1 r2 l0.13 | SS / TT / FF | 63.4 / 88.7 / 122.8 | 29.9 / 35.0 / 39.1 | 100 / 97 / 90 | mean moves 59 mV over corners |
| S1 r1.5 | SS / TT | 41.9 / 58.0 | 30.0 / 36.0 | | |
| S1 r2 l0.26 | SS / TT | 72.9 / 99.1 | 39.2 / 38.1 | | longer input pair does not reduce σ here |
| S1 ww2 l0.26 r2 | SS / TT | 32.7 / 47.6 | 38.4 / 40.0 | | |
| S1 r2, low CM | SS CM 0.7 / TT CM 0.6 | 38.1 / 46.5 | 16.5 / 16.1 | | σ smaller at low CM, threshold moves by 25–42 mV with CM |

- Offsets: random offset is set by the input pair, not by the intended skew; the skew adds a corner- and
  CM-dependent systematic threshold on top.
- Unresolved samples: a sample is unresolved if no 0 → 1 transition occurs within ±150 mV; for sets with unresolved
  samples σ is a **lower bound** (S1 FF: 10 of 100).
- Resolution: the 100-sample σ has a ±7 % (1σ) statistical uncertainty (≈ 1/√(2n)), so a 3σ guard is uncertain by
  ≈ ±20 %; G is a design guard, not a yield statement. **No yield claim is made.**
- Guards used: I+ G = |μ| + 3σ(S0, corner) + 20 mV Vref allowance = 115 / 135 / 154 mV (SS / TT / FF). The old
  149 mV is not reused; at SS it was over-conservative, at FF it was 5 mV short of 3σ + allowance.
