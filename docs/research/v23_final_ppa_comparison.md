# V2.3 final PPA comparison (brief §12)

**Result:**
- **A2 (the frozen architecture B) has the lowest energy of the options that work at 64 rows:** 0.94× A1, 0.85× B1.
- **It is also the fastest of them:** 0.91× A1, 0.67× B1. Times are geomeans over 32 equivalent workloads.
- **It has the fewest peripheral devices.**
- **The as-built options A0 and B0 do not work at 64 rows.** Their numbers below are optimistic references, not
  achievable designs.

Scripts:
- `scripts/v23/ppa23.py`: per-command measurement (`run`) and workload pricing (`price`);
- `scripts/v23/arch23.py`: the workload command streams.

Results:
- `results/v2.3/ppa23_<opt>.json`: one transistor-level run per option;
- `results/v2.3/ppa23.json`: per-command table and workload rows.

Evidence classes:
- [Sch]: per-command measurement;
- [A from M]: scaling to 64 columns and workload pricing.

## 1. Options and method

| option | column | rows | schedule | sensing | notes |
|---|---|---|---|---|---|
| A0 | I+ as built `col_i21fb` (219 T) | W0 | old: t_dev 26, Vref 0.70, no k contract, separate WB | I+ | V2.1/V2.2 reference |
| A1 | `col_i21fb` (219 T) | W5 | V2.3 contract (t_dev 10, t_wo 12, k 16 / 8, t_carq 2, t_gw 12), Vref 0.80, separate WB | optimized I+ | |
| **A2** | **`col_i21` (197 T)** | **W5** | **as A1 + fused sense → write** | **optimized I+** | **frozen (architecture B)** |
| H1 | A2 + differential read SA | W5 | as A2 | I+ compute, differential read | analytical only (§4) |
| D1 | asymmetric differential pair | – | – | – | **excluded: no passing window** (`v23_sensing_architecture_selection.md` §3) |
| B0 | B2 as built `conv21` (224 T, single-WL 6T) | W0 | old: t_dev 14, t_sa 25, LOADA 16 | differential | |
| B1 | `conv21` (224 T) | W5 | V2.3 contract, t_dev 6 | differential | B2 with the same optimizations |

Every option runs the same kind of program on the same circuit:
- 64 explicit rows × 4 columns, plus 60 virtual WL columns, at TT 1.2 V / 27 °C;
- operands at rows 0 and 63;
- every command class, including RES feedback (OPR) for the options that have it.

Energy per command at 64 × 64 is the sum of three parts [A from M]:
- 16 × the column-proportional rails of the 4-column run;
- the row-path rails, which already carry the full 64-column WL load;
- the control and Vref rails of the measured 16 × 64 array of the same column type
  (`characterization/v21_primitive_costs_tt64.csv`). Control distribution does not depend on the row count, and the
  4-column run under-loads it.

In the fused A2 run, the sense part and the write part of a pair are kept as separate keys (`|s`, `|w`). The
workload streams of `arch23` (all 32 × 5 results correct) are then priced with each option's own table.

## 2. Validity at 64 rows (strict check, TT)

| option | harness mismatches | strict failures | cause |
|---|---|---|---|
| A0 | 0 | **16** | W0: the WL is still fully on (1.2 V) at the end of every write and LOCAL command, and on at SAE and at the next precharge; LOCAL RES / CAR / TAG ← CAR not complete in the window (no k contract) |
| A1 | 0 | 0 | |
| A2 | 0 | 0 | also passes SS / TT / FF in `verify23` |
| B0 | 0 | **12** | same two causes (W0 WL on at write end and at SAE, LOCAL completion) |
| B1 | 0 | 0 | |

The harness check alone finds 0 mismatches in A0 and B0, because the cells still flip correctly before the
harness looks. The strict check (own window end, WL off) shows that their schedules end commands while the row is
still driven. **A0 and B0 are therefore not valid 64-row designs.** Their times are lower bounds. A1 and B1 are
what A0 and B0 cost once they are made correct with the same rules.

## 3. Results (TT, 64 × 64, 32 workloads)

### 3.1 Workload geomeans (equal tasks, every result correct)

| option | energy vs A2 | time vs A2 | EDP vs A2 | valid at 64 rows |
|---|---|---|---|---|
| A0 | 1.064 | 0.986 | 1.049 | **no** |
| A1 | 1.063 | 1.094 | 1.163 | yes |
| **A2 (frozen)** | **1.000** | **1.000** | **1.000** | **yes** |
| B0 | 1.236 | 1.227 | 1.517 | **no** |
| B1 | 1.170 | 1.482 | 1.734 | yes |

### 3.2 By workload class (energy pJ / latency ns; 64 lanes)

| workload | A0 | A1 | **A2** | B0 | B1 |
|---|---|---|---|---|---|
| add8 | 204.7 / 50.0 | 200.3 / 56.4 | **166.5 / 50.0** | 225.0 / 66.3 | 216.2 / 80.8 |
| sub16 | 427.5 / 99.2 | 420.0 / 111.2 | **366.8 / 98.3** | 463.9 / 131.9 | 453.1 / 159.9 |
| and16 / xor16 / andn16 | 356.4 / 98.4 | 341.6 / 108.0 | **315.6 / 95.2** | 419.1 / 131.2 | 385.7 / 156.8 |
| cmpu16 / cmps16 | 244.4 / 64.8 | 295.7 / 70.3 | **277.2 / 70.3** | 354.9 / 97.5 | 366.1 / 119.2 |
| maskadd16 | 381.6 / 103.2 | 394.8 / 115.3 | **352.5 / 102.5** | 460.4 / 135.2 | 439.1 / 163.8 |
| select16 | 649.0 / 204.8 | 572.4 / 224.4 | **647.1 / 198.8** | 685.8 / 179.3 | 559.1 / 212.5 |
| max16 / min16 | 893.8 / 269.2 | 869.3 / 296.2 | **925.1 / 269.8** | 1040.4 / 277.2 | 925.5 / 333.4 |
| expr16 | 588.0 / 163.2 | 592.1 / 178.3 | **647.9 / 193.6** | 624.6 / 183.9 | 643.9 / 221.6 |
| reuse16 | 1111.0 / 295.9 | 1044.2 / 327.1 | **963.5 / 288.8** | 1182.7 / 349.6 | 1125.0 / 419.1 |
| mul8 | 1727.1 / 489.2 | 1773.0 / 558.0 | **1627.4 / 500.0** | 2032.2 / 614.4 | 1935.7 / 750.4 |
| acc8x16 | 3270.9 / 793.2 | 3200.2 / 889.2 | **2658.4 / 786.8** | 3596.5 / 1055.6 | 3454.0 / 1279.6 |

All 32 rows are in `results/v2.3/ppa23.json`.

Where A2 loses:
- **expr: about +9 % energy and time vs A1.** These are unreused chained expressions that A1 computes through RES
  feedback, while A2 has to write intermediates to a row. This matches the `arch23` prediction (+13 % / +29 % at
  equal command cost). Measured command costs shrink the gap, because A2's commands are cheaper.
- **max / min and select: up to 6 % more energy vs A1.** These are dominated by READ → TAG / row, where fusion gives
  no saving.

B1 has the lowest select energy (−14 %): select needs no two-operand access, and the differential read is cheap
there. A2 wins every arithmetic and Boolean class.

### 3.3 Per command (A2, 64 × 64, TT; energy is data dependent, values from the verification-style program)

| command | energy (pJ) | per lane (fJ) | latency |
|---|---|---|---|
| WRITE | 3.5 | 55 | 2.55 ns |
| OP logic → row (fused) | 9.4 + 10.3 = 19.7 | 308 | 5.95 ns |
| OP add → row | 10.4 + 10.3 = 20.7 | 324 | 6.05 ns |
| OP sub → row | 12.3 + 10.3 = 22.6 | 353 | 6.05 ns |
| OP cmp (CAR only) | 17.0 | 265 | 4.30 ns |
| READ → out | 12.7 | 198 | 4.20 ns |
| READ → TAG | 13.1 | 205 | 4.20 ns |
| READ → row (MOVE) | 8.6 + 10.3 = 19.0 | 296 | 5.95 ns |
| STORE_CAR | 2.5 + 10.3 = 12.8 | 199 | 3.25 ns |
| LOCAL | 0.6–5.4 (CAR 0 → 1 toggles) | 10–84 | 1.55 ns |

Attribution:
- In a fused pair, the write part carries the bitline recharge after sensing (10.3 pJ, against 3.5 pJ for a WRITE
  that starts from precharged lines).
- A1's separate sense + WB pair costs 14.4 + 6.9 = 21.4 pJ for the same logic result. Fusion saves 8 % energy and
  0.8 ns.

### 3.4 Area (device counts; no layout)

| option | column T × 64 | row path T (64 rows) | peripheral total | vs A2 | bitcells |
|---|---|---|---|---|---|
| A0 | 219 × 64 = 14016 | 3306 (W0) | 17322 | 1.160 | 64 × 64 split-WL 6T |
| A1 | 14016 | 2324 (W5) | 16340 | 1.094 | same |
| **A2** | **197 × 64 = 12608** | **2324 (W5)** | **14932** | **1.000** | same |
| H1 | 218 × 64 = 13952 | 2324 | 16276 | 1.090 | same |
| B0 | 224 × 64 = 14336 | 1008 (W0, single WL) | 15344 | 1.028 | 64 × 64 6T |
| B1 | 14336 | 1160 (W5) | 15496 | 1.038 | same |

Device counts are not area. The split-WL cell routes a second wordline per row, so its layout area is larger than
the single-WL 6T cell. That difference is unknown until layout (V2.4) and could reverse the A2 vs B peripheral
ordering, which differs by only 3–4 %.

## 4. H1 (hybrid: separate differential read SA) — analytical

H1 adds about 21 T per column (a 15 T SA plus an output mux; `v23_sensing_architecture_selection.md` §2). It only
shortens the READ window, from 0.41 to about 0.2 ns: −4 ticks of a 4.2 / 5.95 ns command, and < 4 % of kernel time
even in select / min / max. That buys at most −3 % time on the READ-heavy kernels and nothing on arithmetic or
logic, for +9 % peripheral devices. **Not adopted.**

## 5. Context: the V2.1 0.83× figure

V2.1 measured I+ / B2 energy as 0.83× (latency 0.78×) on 42 workloads with the as-built 16 × 64 costs. The
comparable figures here:

| pair | energy | latency | note |
|---|---|---|---|
| A0 / B0 (as built, 64 rows) | 0.861 | 0.804 | V2.1 schedules, 64 rows; both invalid at 64 rows |
| A1 / B1 (both optimized) | 0.909 | 0.738 | |
| **A2 / B1 (frozen vs B2 optimized)** | **0.855** | **0.675** | |

The as-built ratio (0.86 / 0.80) agrees with V2.1's 0.83 / 0.78 within the difference in workload set and row
count. The same optimizations applied to both non-fused options narrow the energy gap (B1 / A1 = 1.10, B0 / A0 = 1.16)
and widen the latency gap. The WL-off wait t_wo is the same 12 ticks for both, so the differential scheme loses
most of its short-window advantage. Fusion and the 197 T column bring A2 back to 0.855.

## 6. What these numbers are not

- **Schematic-level energies** with estimated parasitics. The ratios are the meaningful quantity; the absolute pJ
  are not a silicon prediction.
- **TT only.** The tick schedule is corner-independent, so the latency ratios hold at every corner. Energy ratios
  were not re-measured at SS / FF.
- **Not comparable with published MAC TOPS/W.** These are bit-serial Boolean and arithmetic operations on
  64 lanes, priced per workload. The useful figure is energy per lane-operation (for example 2.6 pJ per 8-bit add
  per lane for A2), not a TOPS/W number.
- **Command energies are data dependent** (LOCAL ranges 10–84 fJ per lane). The workload pricing uses one measured
  value per command class.
- **Not a 64 × 64 full array.** The columns are scaled ×16 from a 4-column run, and the control tree comes from
  16 × 64 arrays. The full 64 × 64 regression is V2.4.
