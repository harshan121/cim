# Timing closure: the execution contract, quantified and validated

**Labels:**

| Label | Meaning |
|---|---|
| [M-arr] | full 16 × 64 array |
| [M-red] | reduced 64-column transistor-level circuit (within 1 % of the array) |
| [A] | analytical from measured parts |
| [E] | estimate |
| [H] | hypothesis |

**Scripts:**
- `scripts/v21/ctrl/budget21.py` (budget, diagram)
- `completion21.py` (architecture-independent completion extraction)
- `dep21.py` (reduced circuit, now with `t_spost`)
- `contract21.py` (full-array contract test)
- `strategy21.py` (cost of closure)

## 1. The question: how can 4 ticks (200 ps) resolve a 640 ps overrun?

**They do not, relative to the window end.** The earlier "M2-lite: t_lpost = 4, 0 violations" result was measured against the old harness criterion. That criterion samples the result at **window end + 10 ticks (500 ps)**, not at the window end. In budget terms [M-arr, M-red]:

| Quantity (SS 1.08 V −40 °C, worst column) | k = 0 | k = 4 |
|---|---|---|
| Local-transfer valid time after its own window end | +640 ps (array) / +670 ps (reduced, worst of all local transfers) | +440 / +470 ps |
| Margin to the old harness check (window end + 500 ps) | −140 / −170 ps | **+60 / +30 ps** |
| Margin to the command's own window end | −640 / −670 ps | **−440 / −470 ps** |

So M2-lite was a combination of two things:
- (i) **an implicit redefinition** of completion: valid within 10 ticks after the window, i.e. during the next command;
- (ii) a 4-tick **delay of the next command**.

Its 30 ps margin at SS is **below** the guard that the experiment plan itself required (≥ 72 ps, 10 % of launch → valid). **M2-lite with k = 4 is withdrawn.** Running the 1 h full-array test with it would have tested an under-guarded, implicitly defined contract.

## 2. Mechanism of the fix

`t_lpost` / `t_spost` (default 0, netlists byte-identical) insert idle ticks **after** the strobe of a local transfer / at the end of a sense command:

| Possible mechanism | Used? |
|---|---|
| extends the completion boundary (window end) | **yes**: the window end moves k ticks later |
| advances the capture strobe | no. An earlier launch was measured to fail: t_lset 6 gives a −13 ps setup slack at SS |
| delays the next command | **yes**: the next command starts at the new window end (this is the cost) |
| changes local timing generation | no. Tree, strobe width, clock edges and register are unchanged |

Completion moves exactly one tick per tick [M-red: t_lpost 0 / 4 / 8 → 660 / 460 / 260 ps]. Nothing before the strobe changes, so setup slack is unchanged. Hold slack can only grow, because the next D change moves later.

## 3. Measured timing diagram (command 12, `LOCAL RES ← CAR`, I+ 16 × 64, SS) [M-arr]

![command 12 timing](fig/cmd12_timing.svg)

| Event | Time | Interval |
|---|---|---|
| Strobe launch at the source (tick 13 of 15) | 31.520 ns | – |
| Window end, k = 0 (next command starts) | 31.600 ns | launch + 80 ps |
| Clock at the flip-flop pins (groups 0 / 3 within 3 ps) | 31.809 ns | **tree 289 ps** |
| Old harness check (k = 0) | 32.100 ns | – |
| RES valid (10 / 90 %), worst of 48 switching columns | 32.240 ns | **clk → valid 431 ps** |
| Window end with k = 16 | 32.400 ns | slack **+160 ps** |

Launch → valid is 720 ps. It is **fixed by the circuit**: 289 ps tree + 431 ps register into the 10 fF RES net. Only 80 ps of it lies inside the existing window, hence the 640 ps overrun.

## 4. Minimum adjustment (from the measured budget, `results/v2.1/ctrl/budget21.json`)

Worst valid time after the own window end at k = 0, over every capture of every program measured:
- array SS;
- reduced SS (base and tight);
- reduced TT and FF.

| Class | Worst | Ticks for own-window completion, guard 0 / 72 / 100 ps | Ticks for "valid by window end + 10 ticks", guard 100 ps |
|---|---|---|---|
| Local transfer (RES / CAR / TAG) | 670 ps | 14 / 15 / **16** | 6 |
| Sense command (OP2 / OPR / READ: RES, CAR) | 290 ps | 6 / 8 / **8** | 0 |
| Write / writeback | the cell is written while WWL is on, inside the window [A]; read-back verified (§6) | 0 | 0 |

**Chosen for validation (strategy B, primitive-specific): k_local = 16, k_sense = 8.** The 100 ps guard is the interim deterministic guard (`next_experiment_plan.md`):
- model error ≤ 7 ps;
- skew ≤ 3 ps;
- wire uncertainty;
- ≈ 30 ps for variation.

It must be replaced by a Monte Carlo-derived value.

**Corners.** TT and FF need less: local ≤ 400 / 290 ps, sense ≤ 50 / −60 ps. The tick schedule is corner-independent, so the SS values set the contract.

**B2.** The local-transfer path is the same circuit; at TT it is measured equal (380 ps, I+ and B2). Sense completion at TT is also equal (≤ 50 ps both) [M-arr, `completion21`]. B2's SS sense value comes from its SS run (§7).

## 5. Reduced-circuit confirmation (k_local 16, k_sense 8) [M-red]

**SS 1.08 V −40 °C, dependency program (`dep21 strict_l16_s8`), 64 columns [M-red]:**
- 0 architectural failures; every capture (22 events × 64 columns) is `correct_in_window`; 3 / 3 writebacks are correct (TAG-masked with TAG 1 → 0 everywhere, masked, unmasked).
- **Completion slack against the own window end:** local transfers ≥ **140 ps** (the worst was 670 ps late at k = 0, then 670 − 800 = −130 … −140 ps); sense commands ≥ **110 ps** (290 − 400). Both exceed the 100 ps guard. The shift is again exactly one tick per tick.
- **Setup:** unchanged from the existing schedule, as predicted (nothing before the strobe moved). The minimum is **77 ps**, on the CAR capture inside ADD commands. That is the SA-output → carry path (`dependency_root_cause.md` §1.3), not the contract. It is the smallest deterministic margin in the design and is listed as a Monte Carlo priority.
- **Hold:** ≥ 143 ps (unchanged or larger).

**Tight producer → consumer program, SS, same k [M-red]:** 0 failures; all captures in window (slack ≥ 110 ps); setup ≥ 153 ps; hold ≥ 143 ps.

**FF 1.32 V 125 °C, dependency program, same k [M-red]:** 0 failures; all captures in window (slack ≥ 460 ps); 3 / 3 writebacks correct; setup ≥ 462 ps; **hold ≥ 98 ps** (existing schedule: 99 ps).
- The extension does not change the worst hold path, as expected: it lies inside a command (the D change caused by the same command's later ticks), not at the command boundary.
- FF hold is the smallest timing margin at the fast corner.

**Gate for the full-array runs: passed** at SS and FF.

## 6. Full-array contract test (I+ 16 × 64, shortened worst-path program) [M-arr]

**SS 1.08 V −40 °C: PASSED** (`contract21_i21fb_ss_1.08_-40_l16_s8.json`, 93 min, ≤ 3.6 GB) [M-arr]

| Criterion | Result |
|---|---|
| Architectural mismatches (`M.evaluate`: registers, accessed rows incl. written cells, READ results) | **0** |
| Incorrect captures / missing strobes / setup / hold / pulse-width / dependency failures (checker21, RES / CAR / TAG, all 64 columns, own group clock, real D node) | **0** (all 11 capture events × 64 columns `correct_in_window`) |
| Writebacks (TAG-masked with a mixed mask; unmasked after RES ← 0) and read-back | correct (0 mismatches in rows 9 / 10 and both READs) |
| Completion slack vs the **own** window end, every group | ≥ **120 ps** (sense CAR); local RES ← CAR **150–160 ps** in all four groups (was +640 ps late: shift exactly 1:1 on the array) |
| Clock width at the pins | 503–515 ps (≥ 290 ps) |
| Hold slack, minimum | 143 ps |
| **Setup slack, minimum** | **38 ps**: CAR capture in ADD, group 3 (groups 0–3: 66 / 45 / 46 / 38 ps). RES: ≥ 164 ps |
| Sense margin / disturbance | 371 mV / 0.106 V (unchanged) |

**Uncertainty.**
- Completion slack is measured on the 10 / 90 % band at a 10 ps time step (±10 ps).
- The deterministic error terms are: model error (≈ 7 ps), skew ≤ 3 ps, and wire uncertainty (+20 … +68 ps at 64 columns).
- The 120 ps worst slack therefore covers all deterministic terms, with ≥ 50 ps left for variation. That remainder is not yet quantified (no Monte Carlo).

**New finding: the CAR setup path (38 ps at SS) is the smallest margin in the macro.**
- It is not created by the contract: nothing before the strobe moved, and the reduced circuit gave 77 ps with ideal SA outputs.
- It shrinks along the array (66 → 38 ps from group 0 to group 3), so it must be re-checked at 2 × 128.
- A schedule-only remedy delays the CAR strobe in arithmetic sense commands (`Cfg.t_carq`, default 0; schedules byte-identical by default). Reduced circuit [M-red], k 16 / 8:

| t_carq | SS CAR-in-ADD setup | SS hold / completion | FF CAR-in-ADD setup / hold | FF worst hold | Failures |
|---|---|---|---|---|---|
| 0 | 77 ps | 143 / 110 ps | 902 / 366 ps | 98 ps | 0 |
| 1 | 129 ps | 143 / 110 ps | 952 / 366 ps | 98 ps | 0 |
| **2** | **180 ps** | 143 / 110 ps | 1002 / 365 ps | 98 ps | 0 |

- Each tick adds +51 ps, linearly. Hold, completion and writebacks are unchanged at both corners.
- Projected on the array (38 ps at t_carq 0): 1 tick gives ≈ 89 ps (below the 100 ps guard); **2 ticks give ≈ 141 ps. `t_carq = 2` is proposed.**
- Cost: 2 ticks per arithmetic sense command (≤ 2.3 % each) [A].
- Confirmation on the full array is deferred to the full regression and the 2 × 128 run (user decision 1: no extra expensive run now).

**FF 1.32 V 125 °C: PASSED** (`contract21_i21fb_ff_1.32_125_l16_s8.json`, 93 min) [M-arr]

| Criterion | Result |
|---|---|
| Architectural mismatches | **0** |
| Incorrect captures / missing strobes / setup / hold / pulse-width / dependency failures | **0** (all 11 events × 64 columns `correct_in_window`) |
| Writebacks and read-back | correct |
| Completion slack (own window, every group) | ≥ **460 ps** |
| Setup slack minimum | 456 ps |
| **Hold slack minimum** | **98 ps** (`LOCAL CAR ← 1`, all groups), identical to the reduced circuit (98 ps) and to the existing schedule (99 ps): **no new fast-corner failure** |
| Clock width | ≥ 515 ps |
| Sense margin / disturbance | 415 mV / 0.194 V (FF baseline disturbance 0.196 V) |

**Conclusion [M-arr]:**
- The k_local 16 / k_sense 8 contract passes the shortened worst-path program on the complete I+ 16 × 64 macro at SS and FF.
- This is not a complete regression and not signoff.
- The proposed `t_carq = 2` is validated on the reduced circuit only; its full-array confirmation is part of the full regression.

Program (`contract21.PROG`, 11 commands):
- CAR ← 1;
- ADD (carry-dependent);
- **RES ← CAR** (the failing path);
- OPR add (result feedback and carry, back-to-back);
- TAG ← 1, then TAG ← CAR (consecutive updates, mixed mask);
- **WB TAG-masked**;
- RES ← 0;
- WB unmasked;
- **READ** of both written rows.

Checks:
- `M.evaluate` architectural state after every command, including written cells;
- `checker21` on RES / CAR / TAG of all 64 columns at their own group clock and real D node: class, setup, hold, pulse width, dependency;
- completion slack against the **own** window end, per group.

## 7. B2 under the same contract

*Pending the B2 SS run.*
