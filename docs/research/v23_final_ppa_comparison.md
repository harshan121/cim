# V2.3 final PPA comparison (architecture freeze)

**Result (TT, complete 64 × 64 bank energy [A from M], 32 equivalent workloads, every result correct):**

| A2 vs | energy (geomean) | latency | speedup | EDP | workloads better: E / t / EDP | A2 valid at 64 rows, X valid? |
|---|---|---|---|---|---|---|
| A0 (I+ as built) | 0.940 (−6.0 %) | 1.014 | 0.986× | 0.953 (−4.7 %) | 22 / 15 (+4 equal) / 21 of 32 | yes / **no** |
| **A1 (I+ optimized)** | **0.940 (−6.0 %)** | **0.914** | **1.094×** | **0.860 (−14.0 %)** | 24 / 26 (+4 equal) / 28 | yes / yes |
| B0 (B2 as built) | 0.809 (−19.1 %) | 0.815 | 1.227× | 0.660 (−34.0 %) | 30 / 28 / 28 | yes / **no** |
| **B1 (B2 optimized)** | **0.855 (−14.5 %)** | **0.675** | **1.482×** | **0.577 (−42.3 %)** | 26 / 32 / 30 | yes / yes |

- **A2 is the selected architecture.** It is the fastest and lowest-energy of the options that are valid at
  64 rows (A1, A2, B1). It also has the fewest peripheral devices (15 014 T).
- **A0 and B0 are not valid at 64 rows.** They are listed as optimistic references.
- **The timing question is resolved:** the PPA simulations already used the verified `t_gw = 12`. Only the doc
  string of `results/v2.3/ppa23.json` was stale (§1).
- **No simulation had to be repeated.** The recalculated values equal the provisional ones: 1.48× speedup, −14.5 %
  energy and −42.3 % EDP against B1.

Scripts:
- `scripts/v23/ppa23.py`: per-command runs (`run`) and workload pricing (`price`);
- `scripts/v23/final23.py`: statistics, comparisons, energy decomposition, sensitivity → `results/v2.3/final23.json`
  and `final23_tables.md`;
- `scripts/v23/arch23.py`: workload command streams.

Evidence classes:
- [Sch]: transistor-level, SG13G2 PSP103, estimated parasitics;
- [A from M]: scaling and pricing of measured data;
- [F]: functional model.

## 1. PPA timing consistency (`t_gw`)

**Finding:** the PPA simulations used the verified `t_gw = 12`. The `t_gw 9` in the report metadata was a stale doc
string.

| evidence | value |
|---|---|
| `cfg` stored in each per-option run (the dataclass passed to the netlist generator) | A1, A2, B1: `t_gw = 12`, `t_wo = 12`, `t_dev` 10 / 10 / 6, `t_carq 2`, `t_lpost 16`, `t_spost 8`, `t_wsu 2`, `rowctl W5`, Vref 0.80. A0, B0: `t_gw = −1` (= t_gap 4), W0, as intended |
| measured window lengths (ticks of 50 ps, from the schedule that produced the PWL stimulus) | WRITE / WB = **51** ticks = 3 + 12 + 1 + 1 + 20 + 1 + **12** + 1 (with t_gw 9: 48). Fused write part = 48 = 12 + 1 + 1 + 20 + 1 + **12** + 1. A0 / B0 WRITE = 43 (t_gap 4) |
| file times | verify23 PASS (t_gw 12): 09:23–09:25; ppa23 runs: 10:27–10:48; preserved failed t_gw 9 run: 08:57–09:00 |
| `scripts/v23/verify23.py` FROZEN (imported by `ppa23.py` as NEW) | `t_gw=12` |
| committed `scripts/v23/ppa23.py` docstring | `t_gw 12` |
| committed `results/v2.3/ppa23.json` "doc" | `t_gw 9`: written by the `price` run at 12:03, before the docstring fix committed at 12:05 |

Actions:
- The pricing was re-run (`ppa23.py price`). All 160 workload rows and all per-command entries are identical to the
  committed file. Only the doc string changed.
- The previous file is preserved as `results/v2.3/ppa23_c9c7019.json`.
- The pricing now also records every fallback substitution of a missing per-command key. There are none in any
  option, and no command class is missing.

Nothing needed re-simulation. The netlist generator reads `t_gw` only in the write sequence (`macro21.schedule`), and
the stored windows prove which value was used.

## 2. Options (exact configurations)

All options run on the same 64-row × 4-column circuit with 60 virtual WL columns, at TT 1.2 V / 27 °C. Operands are
at rows 0 and 63, the program covers every command class, and the strict check is applied at each command's own end.

| | column (netlist) | rows | schedule (ticks of 50 ps) | sensing | valid at 64 rows (strict, TT) |
|---|---|---|---|---|---|
| A0 | `col_i21fb` 219 T | W0 | t_dev 26, t_sa 28, t_gap 4, t_lset 10, no k contract, Vref 0.70, separate WB, READ single-row | I+ | **no**: 16 strict failures (WL fully on at write end / SAE / next precharge; LOCAL completion) |
| A1 | `col_i21fb` 219 T | W5 | frozen contract: t_dev 10, t_wo 12, t_gw 12, k 16 / 8, t_carq 2, t_wsu 2, Vref 0.80; separate WB; READ single-row | optimized I+ | yes (0) |
| **A2** | **`col_i21` 197 T** | **W5** | **as A1 + fused staged sense → write** | **optimized I+** | **yes (0); also SS / TT / FF in verify23 and verify23x** |
| B0 | `col_conv21` 224 T, 6T cell | W0 | t_dev 14, t_sa 25, LOADA t_sa 16, t_gap 4, t_lset 10 | differential | **no**: 12 strict failures (same causes) |
| B1 | `col_conv21` 224 T | W5 | frozen contract, t_dev 6, t_sa 25, LOADA 16 | differential | yes (0) |

The circuit differences, as present in the netlist:
- A0 → A1: row control W0 → W5 (static predecoded row select, 16-row group enable, `wldrv_g`) and schedule only.
  The column is identical.
- A1 → A2:
  - `amux21` is removed, together with its control nets `selr` / `selrb`;
  - OPR and the single-port READ mode are removed (a READ now drives both WLs of the row and both SAs);
  - a RES-producing sense command and the following write become one staged command (the SAE is released by the
    write precharge, with no RESP / decode / GAP between them).
- B0 → B1: as A0 → A1, on the conventional column (single WL per row, one differential SA, OPA register, amux21 for
  OPR). B1 is B2 with the same row-control and contract improvements as A1.

The full A2 implementation, per block, is in `v23_final_architecture.md` §2. Device counts are in
`v23_peripheral_complexity_breakdown.md`.

## 3. Workload results

### 3.1 Geomean over 32 workloads, relative to A2

| option | energy | latency | EDP | valid at 64 rows |
|---|---|---|---|---|
| A0 | 1.064 | 0.986 | 1.049 | no |
| A1 | 1.063 | 1.094 | 1.163 | yes |
| **A2** | **1.000** | **1.000** | **1.000** | **yes** |
| B0 | 1.236 | 1.227 | 1.517 | no |
| B1 | 1.170 | 1.482 | 1.734 | yes |

Best and worst A2 workloads per comparison (A2 / X):

| vs | best EDP | worst EDP | best energy | worst energy | best latency | worst latency |
|---|---|---|---|---|---|---|
| A0 | acc8x16 0.806 | expr8 1.312 | acc8x16 0.813 | cmpu8 1.138 | and16 0.967 | expr8 1.190 |
| A1 | acc8x16 0.735 | expr16 1.187 | acc8x16 0.831 | select16 1.130 | and16 0.881 | expr16 1.085 |
| B0 | and16 0.546 | expr8 1.096 | acc8x16 0.739 | expr8 1.038 | cmps16 0.721 | select8 1.115 |
| B1 | cmps16 0.447 | select8 1.090 | cmps16 0.757 | select8 1.159 | cmps16 0.590 | select8 0.941 |

### 3.2 Per workload (A2 in detail, the others for comparison)

Definitions:
- **Instructions:** macro commands. A fused OP → row or MOVE counts as 1 in A2; in A0 / A1 it is a sense command plus
  a WB (2); in B0 / B1 an OP is LOADA + OPB (2).
- **Sense:** array read accesses with SAE.
- **Writes:** WRITE + WB, including fused write parts.
- **Local:** LOCAL transfers.
- **Scratch rows:** rows written by the workload that are not part of its result. Constant rows Z0 / Z1 / ONE are
  not counted.
- **Throughput:** 64 lane results per workload latency.
- **Energy:** complete-bank energy, 64 lanes.

| workload | ok | A2 instr / sense / writes / local / scratch | A2 latency ns | A2 energy pJ | A2 EDP pJ·ns | A2 pJ / lane | A2 Glane-results/s | latency A0 / A1 / B0 / B1 (ns) | energy A0 / A1 / B0 / B1 (pJ) |
|---|---|---|---|---|---|---|---|---|---|
| and8 | 5/5 | 8 / 8 / 8 / 0 / 0 | 47.60 | 157.8 | 7511 | 2.47 | 1.345 | 49.2 / 54.0 / 65.6 / 78.4 | 178.2 / 170.8 / 209.5 / 192.8 |
| xor8 | 5/5 | 8 / 8 / 8 / 0 / 0 | 47.60 | 157.8 | 7511 | 2.47 | 1.345 | 49.2 / 54.0 / 65.6 / 78.4 | 178.2 / 170.8 / 209.5 / 192.8 |
| andn8 | 5/5 | 8 / 8 / 8 / 0 / 0 | 47.60 | 157.8 | 7511 | 2.47 | 1.345 | 49.2 / 54.0 / 65.6 / 78.4 | 178.2 / 170.8 / 209.5 / 192.8 |
| and16 | 5/5 | 16 / 16 / 16 / 0 / 0 | 95.20 | 315.6 | 30042 | 4.93 | 0.672 | 98.4 / 108.0 / 131.2 / 156.8 | 356.4 / 341.6 / 419.1 / 385.7 |
| xor16 | 5/5 | 16 / 16 / 16 / 0 / 0 | 95.20 | 315.6 | 30042 | 4.93 | 0.672 | 98.4 / 108.0 / 131.2 / 156.8 | 356.4 / 341.6 / 419.1 / 385.7 |
| andn16 | 5/5 | 16 / 16 / 16 / 0 / 0 | 95.20 | 315.6 | 30042 | 4.93 | 0.672 | 98.4 / 108.0 / 131.2 / 156.8 | 356.4 / 341.6 / 419.1 / 385.7 |
| add8 | 5/5 | 9 / 8 / 8 / 1 / 0 | 49.95 | 166.5 | 8315 | 2.60 | 1.281 | 50.0 / 56.4 / 66.3 / 80.8 | 204.7 / 200.3 / 225.0 / 216.2 |
| adds8 | 5/5 | 9 / 8 / 8 / 1 / 0 | 49.95 | 166.5 | 8315 | 2.60 | 1.281 | 50.0 / 56.4 / 66.3 / 80.8 | 204.7 / 200.3 / 225.0 / 216.2 |
| sub8 | 5/5 | 9 / 8 / 8 / 1 / 0 | 49.95 | 186.1 | 9294 | 2.91 | 1.281 | 50.0 / 56.4 / 66.3 / 80.8 | 215.7 / 212.7 / 234.0 / 229.3 |
| cmpu8 | 5/5 | 9 / 8 / 0 / 1 / 0 | 35.95 | 141.3 | 5080 | 2.21 | 1.780 | 32.8 / 36.0 / 49.1 / 60.4 | 124.2 / 150.6 / 179.5 / 185.8 |
| cmps8 | 5/5 | 9 / 8 / 0 / 1 / 0 | 35.95 | 141.3 | 5080 | 2.21 | 1.780 | 32.8 / 36.0 / 49.1 / 60.4 | 124.2 / 150.6 / 179.5 / 185.8 |
| select8 | 5/5 | 18 / 18 / 16 / 0 / 0 | 103.60 | 336.6 | 34876 | 5.26 | 0.618 | 106.4 / 116.4 / 92.9 / 110.1 | 338.1 / 298.1 / 355.4 / 290.5 |
| max8 | 5/5 | 28 / 25 / 17 / 3 / 1 | 140.15 | 478.8 | 67097 | 7.48 | 0.457 | 138.8 / 153.8 / 142.4 / 172.2 | 462.6 / 449.8 / 534.5 / 476.6 |
| min8 | 5/5 | 28 / 25 / 17 / 3 / 1 | 140.15 | 478.8 | 67097 | 7.48 | 0.457 | 138.8 / 153.8 / 142.4 / 172.2 | 462.6 / 449.8 / 534.5 / 476.6 |
| acc8x8 | 5/5 | 72 / 64 / 64 / 8 / 0 | 399.60 | 1331.7 | 532159 | 20.81 | 0.160 | 399.6 / 450.8 / 530.8 / 646.0 | 1637.3 / 1602.6 / 1799.8 / 1729.5 |
| maskadd8 | 5/5 | 10 / 9 / 8 / 1 / 0 | 54.15 | 183.1 | 9917 | 2.86 | 1.182 | 54.0 / 60.5 / 69.6 / 84.6 | 197.8 / 203.7 / 236.6 / 225.3 |
| expr8 | 5/5 | 17 / 16 / 16 / 1 / 0 | 97.55 | 324.2 | 31631 | 5.07 | 0.656 | 82.0 / 90.0 / 92.3 / 111.5 | 294.2 / 296.4 / 312.5 / 322.2 |
| reuse8 | 5/5 | 25 / 24 / 24 / 1 / 8 | 145.15 | 482.0 | 69968 | 7.53 | 0.441 | 148.3 / 164.3 / 175.2 / 210.3 | 555.8 / 522.4 / 591.5 / 562.8 |
| add16 | 5/5 | 17 / 16 / 16 / 1 / 0 | 98.35 | 332.3 | 32683 | 5.19 | 0.651 | 99.2 / 111.2 / 131.9 / 159.9 | 408.9 / 400.0 / 449.6 / 431.8 |
| adds16 | 5/5 | 17 / 16 / 16 / 1 / 0 | 98.35 | 332.3 | 32683 | 5.19 | 0.651 | 99.2 / 111.2 / 131.9 / 159.9 | 408.9 / 400.0 / 449.6 / 431.8 |
| sub16 | 5/5 | 17 / 16 / 16 / 1 / 0 | 98.35 | 366.8 | 36070 | 5.73 | 0.651 | 99.2 / 111.2 / 131.9 / 159.9 | 427.5 / 420.0 / 463.9 / 453.1 |
| cmpu16 | 5/5 | 17 / 16 / 0 / 1 / 0 | 70.35 | 277.2 | 19502 | 4.33 | 0.910 | 64.8 / 70.3 / 97.5 / 119.2 | 244.4 / 295.7 / 354.9 / 366.1 |
| cmps16 | 5/5 | 17 / 16 / 0 / 1 / 0 | 70.35 | 277.2 | 19502 | 4.33 | 0.910 | 64.8 / 70.3 / 97.5 / 119.2 | 244.4 / 295.7 / 354.9 / 366.1 |
| select16 | 5/5 | 34 / 34 / 32 / 0 / 0 | 198.80 | 647.1 | 128636 | 10.11 | 0.322 | 204.8 / 224.4 / 179.3 / 212.5 | 649.0 / 572.4 / 685.8 / 559.1 |
| max16 | 5/5 | 52 / 49 / 33 / 3 / 1 | 269.75 | 925.1 | 249543 | 14.45 | 0.237 | 269.2 / 296.2 / 277.2 / 333.4 | 893.8 / 869.3 / 1040.4 / 925.5 |
| min16 | 5/5 | 52 / 49 / 33 / 3 / 1 | 269.75 | 925.1 | 249543 | 14.45 | 0.237 | 269.2 / 296.2 / 277.2 / 333.4 | 893.8 / 869.3 / 1040.4 / 925.5 |
| acc8x16 | 5/5 | 136 / 128 / 128 / 8 / 0 | 786.80 | 2658.4 | 2091668 | 41.54 | 0.081 | 793.2 / 889.2 / 1055.6 / 1279.6 | 3270.9 / 3200.2 / 3596.5 / 3454.0 |
| maskadd16 | 5/5 | 18 / 17 / 16 / 1 / 0 | 102.55 | 352.5 | 36153 | 5.51 | 0.624 | 103.2 / 115.3 / 135.2 / 163.8 | 381.6 / 394.8 / 460.4 / 439.1 |
| expr16 | 5/5 | 33 / 32 / 32 / 1 / 0 | 193.55 | 647.9 | 125397 | 10.12 | 0.331 | 163.2 / 178.3 / 183.9 / 221.6 | 588.0 / 592.1 / 624.6 / 643.9 |
| reuse16 | 5/5 | 49 / 48 / 48 / 1 / 16 | 288.75 | 963.5 | 278196 | 15.05 | 0.222 | 295.9 / 327.1 / 349.6 / 419.1 | 1111.0 / 1044.2 / 1182.7 / 1125.0 |
| mul4 | 5/5 | 36 / 20 / 28 / 8 / 0 | 153.20 | 474.9 | 72755 | 7.42 | 0.418 | 146.2 / 169.4 / 176.0 / 216.8 | 495.9 / 504.2 / 568.5 / 540.4 |
| mul8 | 5/5 | 104 / 72 / 88 / 16 / 0 | 500.00 | 1627.4 | 813710 | 25.43 | 0.128 | 489.2 / 558.0 / 614.4 / 750.4 | 1727.1 / 1773.0 / 2032.2 / 1935.7 |

Command statistics of the other options:
- Array writes, LOCAL transfers and scratch rows are identical in all five options for every workload except expr,
  where A2 writes 2W rows against W.
- Instructions:
  - A0 = A1 = 2 × (A2's fused commands) + its other commands;
  - B0 = B1 = A0 + one LOADA per two-operand step.
- Sense accesses: A0 = A1 = A2. B adds one LOADA per OP, so B has 2W per W-bit add instead of W.
- OPR (RES feedback) commands in A0 / A1 / B0 / B1: W in expr and reuse, 0 elsewhere. The full table is in
  `results/v2.3/final23_tables.md`.

Precision: 8- and 16-bit for every class, plus 4- and 8-bit multiply (no 16-bit multiply in the suite).

## 4. Where A2 wins and where it loses, and why

**Arithmetic and Boolean (add, sub, logic, masked add, accumulate, multiply, reuse): A2 wins every one against the
valid options.**

| cause | measured effect |
|---|---|
| fused staged command | one command instead of sense + WB: 119 / 121 ticks against 84 / 86 + 51 = 135 / 137 (−0.80 ns per result bit) |
| attribution of the fused energy | sense part 9.4 (logic) / 10.4 (add) / 12.3 (sub) pJ + write part 10.3 pJ = 19.7 / 20.7 / 22.6 pJ, against A1's 14.4 / 18.1 / 19.0 + 6.9 pJ. The write part carries the SA release and bitline recharge that A1 pays inside its own sense command and WB |
| no amux21 in the operand path | A1's amux21 switches on every sense command (7–8 % of the command energy in the V2.1 cost tables) |
| against B | B needs LOADA (8.9 pJ, 3.4 ns in B1) + OPB per two-operand step. B1's differential window advantage (t_dev 6 vs 10) is lost to the common WL-off wait t_wo 12 |

Examples: acc8x16 −17 % energy / −12 % time vs A1; add16 −17 % / −12 %; mul8 −8 % / −10 %; cmps16 −24 % / −41 %
vs B1.

**Conditional selection, max / min (READ-heavy): A2 uses more energy than A1: +6 % (max / min) to +13 % (select).
Against B1 it is equal on max / min and +16 % on select.** A2 is still 9–11 % faster than A1 and 6–19 % faster
than B1 here. On select it is 11 % slower than B0, which is invalid at 64 rows.

| cause | measured effect | origin |
|---|---|---|
| single-row READ uses both ports | A2 READ: both WLs of the row, both SAs; every column discharges one bitline of the pair. A1 READ (`read_single`): port B only, SA2 only, operand A = RES through amux21; only BLB discharges, and only where the cell stores 1 | **removal of the operand-selection hardware (amux21)**: without it the LUT has no defined A operand when SA1 is idle, so the single-port READ mode cannot exist in A2 |
| recharge after the READ | A2 MOVE = READ sense part 8.6 + masked write part 10.8 = 19.4 pJ (column rails 4.9 + 7.5); A1 = READ 11.3 + WB_masked 5.8 = 17.1 pJ (column rails 8.0 + 2.7) | same: twice the discharged bitline charge is restored by the write part |
| B1 select | B1 READ (differential, t_dev 6) + WB_masked = 16.8 pJ; select needs no two-operand access, so B pays no LOADA | B's natural case |

So the select / max / min disadvantage is a hardware consequence of removing operand selection. It is not a
scheduling artefact, and it does not come from extra sensing operations: the sense counts are equal.

**Compound unreused expressions (expr: e = (a + b) ⊕ c): +9 % energy and +8–9 % time vs A1, at 8 and 16 bits.**

| cause | measured effect |
|---|---|
| no RES operand (OPR removed) | the intermediate (a + b) must be written to a row and sensed again: A2 = add → row (121) + XOR → row (119) = 240 ticks per bit; A1 = add (86) + OPR (84) + WB (51) = 221 ticks |
| extra writeback | A2 writes 2W rows (16 / 32) against W (8 / 16) |
| sensing | equal count (2 accesses per bit in both) |

The cause is the removed feedback path: one extra writeback per bit plus the longer fused command. Instruction
scheduling cannot recover it, because the intermediate has no other place to live.

**Compare (cmp): A2 = A1 in time and −6 % energy, but +14 % energy vs A0.** A0's sense command is shorter in
energy terms (no k_sense 8 / t_carq 2 / WL-off wait), and A0 is invalid at 64 rows.

## 5. Energy estimation method: audit

### 5.1 Formula

The energy of one command `k` in the complete 64 × 64 bank (pJ) is:

```
E_bank(k) = 16 · E_col4(k) + E_row(k) + E_ctrl+ref(k)
```

| term | what it is | source | measured / extrapolated |
|---|---|---|---|
| E_col4 | rails Vcell, Vpre, Vsa, Vlog, Vcar, Vrsel, Vamux, Vlat, Vwc, Vddw of the 4-column run, integrated over the command window | `ppa23_<opt>.json` [Sch] | measured on 4 columns; ×16 extrapolated |
| E_row | rails Vwldrv, Vrow, Vdec of the same run. The WL load already includes all 64 columns (4 explicit + 60 virtual: lumped wire RC + cell gate load) and all 64 row gates / drivers | same [Sch] | measured, used as is (no scaling) |
| E_ctrl+ref | control buffers (Vcbg + Vcbl) + Vref of the measured **16 × 64** array of the same column type, same command class (`v21_primitive_costs_tt64.csv`) | V2.1 16 × 64 run [Sch] | borrowed: the control tree drives 64 columns and does not depend on the row count. The 4-column run under-loads it |

Audit checks:

| check | result |
|---|---|
| rails partition: `total = col + row + ctrl` for every command of every run | residual 0.000 fJ (16 supplies; each rail in exactly one group) |
| column scaling | 4 explicit columns hold the four operand combinations (00, 01, 10, 11); ×16 = 64 columns with uniform data. Columns are identical netlists, so the scaling is exact for that data distribution |
| WL load | the virtual columns carry the 60-column WL wire RC and cell gate load (`CWV = 60 × (gate + wire)`), so the row path sees 64 columns |
| shared circuitry multiplied? | no: only the column rails are ×16; row-path and control terms are added once |
| double counting | the 4-column run's own control / Vref rails (E_ctrl4) are **replaced**, not added, by the 16 × 64 value |
| control-table applicability | the 16 × 64 runs used W0 and the V2.1 schedule. The control energy is dominated by the number of strobe / select toggles per command class, which the contract does not change (the contract adds idle ticks). A2 uses the I+ (`i21fb`) table, which includes the `selr` / `selrb` buffers A2 does not have; they toggle only on OPR, so the bias is small and against A2 |
| W5 and the simplified column | both are in the measured E_row / E_col4 (W5 row path, `col_i21` netlist) |
| fused windows | the A2 command windows are contiguous (`windows_ticks`, no gap, no overlap): sense part [s0, s1], write part [s1 + 1, …]. The SA release and the bitline recharge fall into the write part and are counted once |
| writeback and recovery | included: every WB / write part integrates precharge, driver and cell-flip energy up to its own end, including the WL fall (t_gw 12) |
| stand-alone sense commands that A2 measured only fused (OP without destination) | priced as the measured sense part; the 13 omitted ticks (SAE-off, RESP, k_sense) are idle and their energy is neglected (< 1 % of the command; affects only commands without a destination) |
| idle vs active | all workload energies are active energy of back-to-back commands. Leakage inside the command windows is included; idle (standby) power between commands is not part of the workload figures (§5.4) |
| controller / timing generator | not simulated: excluded from every option equally (issue register #31) |

### 5.2 Measured vs extrapolated (sum over the 32 workloads)

| option | complete-bank energy (pJ) | 16 × column part | row path | control + Vref (16 × 64 table) | measured energy of the simulated 64 × 4 circuit (pJ) |
|---|---|---|---|---|---|
| A0 | 18 171 | 67.2 % | 5.8 % | 26.9 % | 2 685 |
| A1 | 17 905 | 66.3 % | 6.3 % | 27.3 % | 2 476 |
| **A2** | **16 645** | **62.1 %** | **7.9 %** | **30.0 %** | **2 576** |
| B0 | 20 598 | 69.2 % | 3.2 % | 27.6 % | 2 412 |
| B1 | 19 450 | 65.7 % | 5.1 % | 29.3 % | 2 316 |

- The simulated circuit is measured. The complete-bank values are extrapolated and are what the comparisons use.
- A2 has a larger control share because its column energy is the smallest.

### 5.3 Sensitivity to the borrowed control / Vref energy

A2 / X geomean energy ratio ; EDP ratio ; number of workloads where A2 uses less energy:

| variant | vs A0 | vs A1 | vs B0 | vs B1 |
|---|---|---|---|---|
| baseline (16 × 64 table) | 0.940 ; 0.953 ; 22 | 0.940 ; 0.860 ; 24 | 0.809 ; 0.660 ; 30 | 0.855 ; 0.577 ; 26 |
| control × 0.5 | 0.927 ; 0.941 ; 22 | 0.927 ; 0.848 ; 24 | 0.798 ; 0.651 ; 30 | 0.851 ; 0.574 ; 26 |
| control × 1.5 | 0.950 ; 0.963 ; 22 | 0.950 ; 0.869 ; 24 | 0.817 ; 0.666 ; 30 | 0.857 ; 0.578 ; 28 |
| control × 2 | 0.957 ; 0.971 ; 22 | 0.958 ; 0.876 ; 24 | 0.824 ; 0.671 ; 30 | 0.860 ; 0.580 ; 28 |
| control = the 4-column run's own (lower bound) | 0.898 ; 0.911 ; 22 | 0.915 ; 0.837 ; 24 | 0.779 ; 0.635 ; 30 | 0.857 ; 0.578 ; 26 |
| no control energy at all | 0.910 ; 0.923 ; 22 | 0.909 ; 0.831 ; 24 | 0.783 ; 0.639 ; 30 | 0.846 ; 0.571 ; 26 |

**No conclusion depends on the control / Vref approximation.** Over a 4× range of the control energy the A2 energy
advantage moves by at most ±2 percentage points against every option. The latency ratios do not depend on energy at
all.

### 5.4 Idle energy

Standby power is not part of any workload figure, and V2.3 did not measure it: the idle tail of the verification
runs is too short to settle. The available reference is V2.2 E4: 77 µW for the 64 × 64 I+ bank at FF 125 °C. A
standby measurement of A2 is a V2.4 item.

## 6. Area

From the netlists (`v23_peripheral_complexity_breakdown.md`, 64 × 64):

| | A0 | A1 | **A2** | B0 | B1 |
|---|---|---|---|---|---|
| column unit T | 219 | 219 | **197** | 224 | 224 |
| peripheral T | 17 416 | 16 430 | **15 014** | 15 438 | 15 590 |
| vs A2 | 1.160 | 1.094 | **1.000** | 1.028 | 1.038 |
| total MOS (incl. 24 576 bitcell devices, Vref decaps) | 42 056 | 41 070 | **39 654** | 40 014 | 40 166 |
| total ΣW·L (µm², gate-area proxy) | 2 554 | 2 489 | **2 346** | 2 030 | 2 071 |

Device counts and ΣW·L are not layout area.
- **Against B1:** A2 has 3.7 % fewer peripheral devices but 13 % more ΣW·L, because of the second SA and the Vref
  decaps. Its cell also routes a second WL per row. The area ordering against B is therefore open until layout
  (V2.4).

## 7. H1 (hybrid differential read SA): analytical, not adopted

H1 would add about 21 T per column and shorten only READ (0.41 → about 0.2 ns of window, −4 ticks). Even in the
READ-heavy kernels that is < 4 % of the time, for +11 % column devices and a second offset budget
(`v23_sensing_architecture_selection.md` §2).

## 8. Context: the V2.1 0.83× figure

| pair | energy | latency | note |
|---|---|---|---|
| A0 / B0 (as built, 64 rows) | 0.861 | 0.804 | both invalid at 64 rows; agrees with V2.1's 0.83 / 0.78 (42 workloads, 16 × 64) |
| A1 / B1 (both optimized) | 0.909 | 0.738 | same optimizations narrow the energy gap and widen the latency gap |
| **A2 / B1 (frozen vs B2 optimized)** | **0.855** | **0.675** | |

## 9. What these numbers are not

- **Schematic-level energies** with estimated parasitics. They are not extracted-layout or silicon measurements; the
  ratios are the meaningful quantity.
- **TT only for energy.** The tick schedule is corner-independent, so latency ratios hold at every corner. The
  energy ratios were not re-measured at SS / FF.
- **Data dependent.** One measured pattern per command class (LOCAL ranges 10–84 fJ per lane).
- **Not a 64 × 64 full-array simulation.** The columns are scaled ×16 from a 4-column run, and the control tree is
  borrowed from the 16 × 64 arrays (sensitivity in §5.3).
- **Controller and Vref generator excluded.**
- **Not comparable with MAC TOPS/W.** These are bit-serial Boolean / arithmetic lane operations. The useful figure is
  energy per lane result (A2: 2.60 pJ per 8-bit add per lane, 25.4 pJ per 8 × 8 multiply per lane).
