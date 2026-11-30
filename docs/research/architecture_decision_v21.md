# CIM V2.1: consolidated architecture decision (2026-11-30)

**Scope:** schematic-level, transistor-level simulation in IHP SG13G2 (ngspice-47, PSP103, PDK e73adb4).

**This is not a fabrication-readiness claim:**
- no layout;
- no extraction;
- no Monte Carlo;
- the full-array contract test is a shortened program, not a regression.

**Labels:**

| Label | Meaning |
|---|---|
| [M-arr] | full 16 × 64 array |
| [M-red] | reduced 64-column / tree circuits |
| [A] | analytical from measured parts |
| [E] | estimate |
| [P] | literature |
| [PDK-doc] / [PDK-ref] | IHP documents / IHP SRAM macro geometry |

Detailed evidence:

| Document | Content |
|---|---|
| `timing_closure_validation.md` | timing closure |
| `matched_comparison_v21.md` | matched comparison |
| `physical_scaling_model.md` §4 | wire |
| `physical_organization_study.md` | organization |
| `layout_test_structure_plan.md` | physical test structure |
| `experiment_log.md` | timestamps |

## 1. Verified root cause

**[M-arr, M-red] A command-completion defect, not a functional or dependency failure.**

The local-transfer strobe launches 80 ps before its window ends. Launch → valid is fixed by the circuit:
- 289 ps control tree;
- 431 ps register clk → valid into the 10 fF RES net.

So the result becomes valid **640 ps after** the window end.

The evidence for "completion, not function":

| Evidence | Detail |
|---|---|
| I+ 16 × 64 SS full array | **864 / 864 captures correct**, 0 setup / hold / data / glitch failures |
| Old harness | its single mismatch is the window-end check of `RES ← CAR` |
| Dependency programs at SS / FF | 0 failures; dependency slack ≥ 153 ps |
| **B2 16 × 64 SS** | **the identical defect:** the same command, 640 ps local / 290 ps sense |

The defect is in the **shared** local-transfer and control path. It is not specific to I+.

## 2. Validated timing correction

- **Mechanism:** idle ticks after the strobe.
  - k_local = 16 after local transfers;
  - k_sense = 8 after sense commands.
  - They move the window end, and thus delay the next command.
  - They do not move the strobe, change local timing generation, or touch the circuit (netlists byte-identical by default).
- **4 ticks were not enough:** they only met an implicit "window end + 10 ticks" check, with a 30 ps margin (below the guard). **M2-lite is withdrawn.**
- **Reduced circuit [M-red]:**
  - SS dependency program: all captures valid in their own window; slack ≥ 110 ps (sense) / 140 ps (local); 0 failures.
  - SS tight producer → consumer program: the same.
  - FF: 0 failures; hold ≥ 98 ps (unchanged: the worst hold path is intra-command).
- **Full array:** see §2.1 (pending at the time of writing).
- **Guard:** 100 ps, deterministic and interim; it must be replaced by a Monte Carlo value.

### 2.1 Full-array contract test (I+ 16 × 64, shortened worst-path program, SS then FF)

**SS: PASSED** [M-arr]:
- 0 mismatches;
- all captures (RES / CAR / TAG, 64 columns, 11 events) valid inside their own window;
- completion slack ≥ 120 ps (RES ← CAR: 150–160 ps in every group, from +640 ps late);
- writebacks and read-back correct;
- hold ≥ 143 ps;
- clock width ≥ 503 ps.

**The smallest margin is the CAR setup in ADD: 38 ps** (group 3), pre-existing and contract-independent. A one-tick remedy (`t_carq`) is under test.

**FF:** running.

This is a shortened worst-path program, not a complete regression and not manufacturing signoff.

## 3. Matched I+ vs B2 results (TT and SS, 64 columns, 42 workloads, both all-correct) [M-arr costs, A]

| | I+ / B2 |
|---|---|
| Energy | 0.83 (TT and SS) |
| Latency, strategy B (own-window contract) | 0.76 |
| Latency, strategy C | 0.78 |
| EDP, strategy B / C | 0.63 / 0.65 |
| 8-bit add, energy per lane (SS) | 2.20 vs 2.53 pJ |
| 8 × 8 multiply, energy per lane (SS) | 17.1 vs 20.1 pJ |
| **B2 wins** | long feedback chain, 16-input parity, bitmap filter: B2 7–13 % faster, EDP within 1–8 % |
| Sense margin, SS | **370 vs 944 mV (B2 2.5×)** |
| Rows per column unit | 64 vs **256** (≈ 2.3–2.6× storage density for B2 [E]) |

**Decision:**
- **I+ for compute-dense SIMD arithmetic and multi-operand logic;**
- **B2 where capacity, sense robustness or single-operand feedback chains dominate.**

Timing closure does not change this ranking.

## 4. G1 wire-sensitivity results (SS, endpoint coverage) [M-red, PDK-bounded wires]

**PDK bounds** [PDK-doc, A]:
- R ×0.4 … ×1.9 of the model (the R × 3 / × 10 study cases are not physical for drawn wires);
- C ×0.9 … ×4.6 (open until extraction);
- column pitch 2.81 µm [PDK-ref].

| 256 columns | Schematic | Worst plausible (R × 1.9, C × 3.19) | Miller worst (C × 4.59) |
|---|---|---|---|
| Existing tree | 569 ps | **0 / 256 endpoints** | – |
| G1 end-fed | 449 ps | 644 ps, width 421 ps | **invalid** |
| **G1 centre-fed** | **429 ps** | **578 ps, width 446 ps** | **666 ps, width 382 ps: valid** |
| Repeaters every 64 columns | – | 1230 ps, skew 840 ps (rejected) | 1450 ps |
| 4 × 64 banks, G1 spine | 535 ps | 767 ps, width 459 ps | – |

- At 128 columns everything is valid; G1: 355 / 467 / 531 ps.
- FF: G1 at 256 is valid, skew ≤ 119 ps.
- **Economical fix found: segmentation (centre feed), at zero extra devices.**

## 5. Recommended subarray organization

**2 × 128, centre-fed G1, central row decoder with two 1.5×-sized wordline drivers (256 lanes).** [M-red timing and wordline; E area]

- Fastest valid 256-lane form, and valid at all three wire corners.
- 128-column wordline with inv2 4.5: 215 ps ≤ the validated 224 ps, so the sense timing is unchanged.
- Area within 1–3 % of the alternatives.
- The same organization IHP uses for its SG13G2 SRAM macros.

**Fallback: 4 × 64** (robust, but +100 … +190 ps tree delay and +11 % control energy), if the test structure shows C beyond ×3.2 under design spacing.

**1 × 64 stays the first-silicon vehicle.** It is the only fully transistor-validated array.

## 6. Performance cost of timing closure (geomean over 42 workloads) [A from M]

| Strategy | I+ | B2 | Note |
|---|---|---|---|
| A: uniform +16 | +26.5 % | +30 % | trivial controller |
| B: primitive-specific | **+10.6 %** | **+12.9 %** | every result in its own window; simple static extension table |
| C: dependency-aware | **+0.6 %** | **+0.4 %** | static valid-by table plus interlock; no stalls at 64 columns |

- **Recommendation: C for the architecture, B as the safe fallback mode** (one configuration bit).
- At 256 columns (2 × 128) the local need grows to k_local = 18 (schematic) … 21 (worst plausible wire) under B. Under C it stays hidden while dependency slack exceeds the guard.

## 7. Remaining physical-design uncertainties (ranked)

1. **Control-wire capacitance** (×0.9 … ×4.6): decides 2 × 128 vs 4 × 64, and the G1 margin.
2. **Column-unit area and the RES-net capacitance:** the dominant register delay (431 ps of the 720 ps) and ≈ 90 % of the area.
3. **Bitline C** (±50 %): row limits.
4. **IR drop and Vref coupling** (I+ single-ended sensing: 370 mV margin at SS).
5. **Local mismatch:** no Monte Carlo. The smallest deterministic margins are setup **38 ps on the full array** (CAR in ADD, SA → carry path, SS; reduced circuit 77 ps) and hold 98 ps (FF).
6. **Wordline RC with extracted coupling** at 128 columns.

## 8. First recommended layout experiment

**CTS-256 control-distribution test structure** (`layout_test_structure_plan.md`):
- G1 driver;
- 719 µm trunk at the 2.81 µm column pitch, in three variants (min width dense / 0.6 µm / shielded);
- dummy column environment (bitline and wordline tracks);
- 16 local `cbuf`;
- real `dff` loads at the near / middle / far groups.

Flow: KLayout (installed) → IHP DRC / LVS decks (**not in the local sparse PDK checkout: needs approval to add**) → extraction (tool to be chosen and checked against a hand calculation) → the same `scal21` endpoint checks.

**Success:**
- all endpoints switch;
- width ≥ 290 ps at SS;
- extracted C inside the `wire21` range.

## 9. Readiness criteria for Monte Carlo

Start Monte Carlo only when all of the following hold:
1. The full-array contract test passes at SS and FF (§2.1).
2. The organization (§5) and wire assumptions are fixed, at least by the CTS-256 extraction.
3. The netlist under test is frozen: contract k, G1 and centre feed, the WL driver size.
4. The statistical targets are defined. The metrics are:
   - setup slack: CAR in ADD (38 ps array / 77 ps reduced, or the `t_carq` value if adopted) and RES;
   - FF hold (98 ps);
   - completion slack (110 ps);
   - I+ sense margin (370 mV);
   - pulse width at the far leaf (≥ 290 ps).

   Targets: the yield goal per metric (e.g. 6σ for the column-replicated paths, 4σ for shared control) and the sample plan (local mismatch on the reduced 64-column circuit first, then global corners).
5. Compute plan: the reduced circuits (minutes per sample) on this machine; full arrays on the 32 GB machine.

## 10. Recommended scope of CIM V2.2

| Workstream | Content |
|---|---|
| **Contract** | strategy C controller (static valid-by table, interlock) with a strategy B fallback; RTL plus a model check against the measured table |
| **Organization** | 2 × 128 centre-fed G1, inv2 4.5 wordline drivers; one full 2 × 128 array simulation on the 32 GB machine (the only large run needed) |
| **Physical** | CTS-256 test structure (layout, DRC, LVS, extraction), then the I+ and B2 column-unit layouts (area, RES-net C) |
| **Robustness** | Monte Carlo on the reduced circuits once the criteria of §9 are met. Priority: I+ sense margin and the 77 ps CAR setup path |
| **Architecture** | keep both I+ (compute) and B2 (capacity) as variants of one macro family: the same control, contract and organization; only the column unit and the rows differ |
| **Out of scope** | 64 × 64 and larger full arrays on this machine; replica timing and asynchronous completion (not supported by the measured causes); fabrication claims |
