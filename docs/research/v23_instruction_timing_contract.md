# V2.3 instruction timing contract (brief §8)

Tick = 50 ps (controller phase clock). All conditions are checked at each command's **own** window end; no window is
extended to absorb late physical activity. Sources: `timing_closure_validation.md` (k 16 / 8 contract, t_carq,
16 × 64 full-array contract runs at SS / FF), `v23_wordline_control_optimization.md` (WL edges),
`scripts/v23/verify23.py` (64-row reduced verification of the frozen schedule).

## 1. Issues and their resolution

| # | issue | origin | resolution | evidence |
|---|---|---|---|---|
| 1 | **LOCAL RES ← CAR** valid 640–670 ps after its window end (SS) | launch → valid is fixed by the circuit: 289 ps control tree + 431 ps clk → Q into the 10 fF RES net = 720 ps, of which only 80 ps lie in the 15-tick LOCAL window | **k_local = 16** idle ticks after every local strobe (LOCAL = 31 ticks); in architecture B the only remaining use (CAR → memory) is a fused LOCAL + write whose write starts ≥ 850 ps after the strobe (t_wsu 2) | 16 × 64 full array SS / FF: 0 failures, slack 150–160 ps (SS); reduced 64-row B: §3 |
| 2 | sense-produced RES / CAR valid up to 290 ps after the window (SS) | same register / tree path | **k_sense = 8** for non-fused sense commands; a fused command's write part follows the CAP strobe by ≥ 18 ticks (900 ps), so it needs no k_sense | 16 × 64 SS: slack ≥ 120 ps; §3 |
| 3 | CAR-in-ADD setup 38 ps (SS, 16 × 64, group 3) — smallest margin of the macro | SA → (amux21) → carry21 → CAR D path vs a fixed CAR strobe | **t_carq = 2** (CAR strobe 2 ticks later in arithmetic commands): reduced circuit 77 → 180 ps, projected array ≈ 141 ps; architecture B also removes the amux21 stage from the SA1 path | reduced [Sch]; array confirmation is part of the V2.4 regression |
| 4 | **write WL extending beyond its command** (0.55–0.60 ns at 16 rows, 0.82–0.99 ns at 32 rows) | enable-path delay of the W0 row control: the WL falls t_off = 1.09 ns (64 rows SS) after the enable | **W5 row control** (t_off 531 ps at 64 rows SS) + **t_gw = 12** GAP ticks after WOFF: the write command ends (1 + 12 + 1) × 50 = 700 ps after the enable fall ≥ 531 ps + fall to 10 % + 100 ps guard. A first schedule with t_gw = 9 kept the WL off before the *next* precharge but not before the command's own end: (1 + 9 + 1) × 50 = 550 ps after the enable fall, against the 531 ps W5 WL-off delay plus the fall time at SS. Far-end WL 0.488 V at 20 write-command ends at SS, so it failed the strict check (`results/v2.3/verify23_gw9/`; TT / FF had no physical failure) | rowctl23; §3 (WL far end < 10 % VDD at every command end and every precharge start) |
| 5 | late write completion | at 32 rows the written cells' flip landed on the window boundary | covered by 4: the cell is written while the WL is on, the WL is off inside the window; criterion: written cells \|q − qb\| ≥ 0.9 VDD at the own window end | §3 |
| 6 | precharge / write overlap | – | WEN one tick after PREOFF (validated V2.1 structure, unchanged); write drivers released (web = 1) in WOFF, before the GAP; WL off before the next precharge (item 4) | §3 |
| 7 | WL on during sensing (SA regenerating with the cells still connected) | W0 WL fall 1.09 ns after the enable, the as-built SAE fires at the enable fall | **t_wo = 12** ticks between the enable fall and SAE (600 ps ≥ 531 ps + fall): WL far end < 10 % VDD at SAE | §3 |
| 8 | setup / hold | – | RES setup from the CAP strobe (unchanged); FF hold minimum 98 ps (LOCAL CAR ← 1), unchanged by the contract | 16 × 64 FF; §3 |
| 9 | back-to-back execution | – | commands never overlap (one response per command, valid / ready); consecutive fused commands in the verification program | §3 |

### Why the 32 × 64 runs used the old schedule

`scripts/v21/scale21.py` (the V2.1 Phase-13 program) builds its `Cfg` with `t_sa 28, t_dev 26, t_lset 10,
read_single 1` and leaves the contract options at their defaults (`t_lpost = t_spost = t_carq = 0`). The contract
options were added to `macro21.Cfg` with default 0 so that every V2.1 netlist and schedule stays byte-identical, and
the V2.2 32 × 64 runs deliberately reused the V2.1 program and schedule to be comparable with the 16 × 64 cost
tables. They therefore reproduce the known LOCAL RES ← CAR completion defect (1 mismatch, identical in all four
runs) — a schedule choice, not a new defect. The k 16 / 8 contract (`contract21_i21fb_{ss,ff}_l16_s8.json`) is the
recovered contract and is part of the frozen schedule below.

## 2. Frozen schedule (architecture B, W5, 64 rows; ticks)

| command | phases | ticks | ns |
|---|---|---|---|
| sense (OP2 logic/tag, READ) not fused | decode 3, PRE 12, PREOFF 1, **WL 10**, **WL-off 12**, SAE 28, CAP 1, 1, (CAR 1), 2, SAE-off GAP 4, RESP 1, **k_sense 8** | 84 | 4.20 |
| sense arithmetic (add / sub / cmpsub) not fused | as above + **t_carq 2** | 86 | 4.30 |
| fused sense → write (OP2 logic + WB) | sense part to CAP + 4 (SAE released by the write precharge), write PRE 12, PREOFF 1, WEN 1, WWL 20, WOFF 1, **GAP 12**, RESP 1 | 71 + 48 = 119 | 5.95 |
| fused arithmetic → write | + t_carq 2 | 121 | 6.05 |
| WRITE | decode 3, PRE 12, PREOFF 1, WEN 1, WWL 20, WOFF 1, GAP 12, RESP 1 | 51 | 2.55 |
| LOCAL | decode 3, LSET 10, strobe 1, 1, **k_local 16** | 31 | 1.55 |
| CAR → row (LOCAL RES ← CAR fused with write) | decode 3, LSET 10, strobe 1, 1, **t_wsu 2**, write part (48) | 65 | 3.25 |

Development window: WL 10 ticks = 0.50 ns (the WL pulse follows the enable within ±25 ps with W5). Basis: earliest
guarded window 0.41 ns at 64 rows SS, Vref 0.80 VDD, G = 115 mV (`v23_sensing_architecture_selection.md` §1).

Timing rules behind the numbers (all at SS, the slowest corner; the schedule is corner-independent):
- SAE ≥ WL far-end fall (W5 t_off 531 ps) + fall to 10 % + guard → t_wo 12 (600 ps);
- command end (and so the next precharge) ≥ WL far-end fall + fall + 100 ps guard → t_gw 12 (700 ps from the enable fall to the command end);
- RES valid (720 ps after its strobe, 16 × 64 tree) + 100 ps guard before the write enable of a fused command:
  CAP → WEN = 18 ticks (900 ps) for sense-fused, strobe → WEN = 17 ticks (850 ps) for CAR → row;
- local and non-fused sense completion inside the own window: k_local 16, k_sense 8;
- CAR-in-ADD setup: t_carq 2.

## 3. Verification (64 rows × 4 columns + 60 virtual WL columns, B / W5 / frozen schedule)

Circuit: frozen column `col_i21`, W5 row control, 64 explicit rows × 4 explicit columns, plus 60 lumped virtual
wordline columns (full 64-column WL load). The schedule is the frozen schedule of §2 with Vref 0.80 VDD. Operands sit
at rows 0 and 63 (the two ends of the array). Script `scripts/v23/verify23.py`; results
`results/v2.3/verify23_i21_{ss,tt,ff}.json` [Sch].

Program (26 commands, back to back):
- WRITE, unmasked and masked (column 2 half-selected);
- fused AND / XOR / ANDN (ports swapped) → row;
- LOCAL CAR ← 0, fused add ×2 (carry chain), LOCAL CAR ← 1, fused sub, cmpsub;
- CAR → row (LOCAL RES ← CAR + write);
- READ → TAG, READ + TAG-masked write;
- in-place OR (dest = source);
- external READs of the results.

Strict criteria, each checked at the command's **own** window end (a fused pair at the end of its write part, against
the state after both parts):
- memory, RES / CAR / TAG equal the golden model;
- written cells |q − qb| ≥ 0.9 VDD;
- the far-end WL of every row < 10 % VDD at the command end, at every SAE rise and at every precharge start;
- sense margin ≥ guard G.

| corner | strict failures | harness mismatches | min sense margin / G | WL far end max at SAE / at precharge | write WL on / off after enable (max) | disturb max | RES setup min | RES hold min |
|---|---|---|---|---|---|---|---|---|
| SS 1.08 V −40 °C | **0** | 0 | 205 / 115 mV | 0.2 mV / 0.0 mV | 591 / 532 ps | 0.121 V | 222 ps | – |
| TT 1.2 V 27 °C | **0** | 0 | 267 / 135 mV | 0.0 / 0.0 mV | 337 / 352 ps | 0.154 V | 397 ps | 535 ps |
| FF 1.32 V 125 °C | **0** | 0 | 282 / 154 mV | 0.0 / 0.2 mV | 249 / 265 ps | 0.214 V | 475 ps | 444 ps |

All three corners pass. Smallest margin: READ of row 63 at SS (far end of the bitline), 79 % above the guard. The WL
is fully off before every SAE and every precharge. The measured W5 WL-off delay at SS (532 ps) matches the
`rowctl23` value (531 ps) that the t_wo / t_gw rules were derived from.

The first run used t_gw 9. Its results are preserved in `results/v2.3/verify23_gw9/`; it is the reason t_gw is 12.

| corner | stored strict failures | physical | evaluator artefact |
|---|---|---|---|
| SS | 37 | **20 × `wl_at_end`**: write WL far end up to 0.488 V at the command's own end (WRITE, every WB / fused write part, and the fused pairs that end with one) | 17 |
| TT | 17 | 0 | 17 |
| FF | 17 | 0 | 17 |

- **The artefacts:** all 17 per corner are `mem` checks on the sense part of a fused pair. They were evaluated
  against the golden state *before* the write part. Each of them equals the pre-write golden value and differs from
  the post-write one (`gold[i]` vs `gold[i + 1]`). This evaluator bug was fixed before the reported run (issue
  register #34).
- **What fixed the physics:** with t_gw = 12 the command ends 700 ps after the enable fall. The measured far-end WL
  at the command end is ≤ 3.6 mV at SS.
- **The cost:** 3 ticks (150 ps) per write and per fused command. The FF hold minimum here is
444 ps. The 98 ps of item 8 is the 16 × 64 array value, set by the control tree, which this circuit does not have.

### 3.1 Supplementary ISA-coverage verification (verify23x)

Program (`scripts/v23/verify23x.py`, 23 SPICE commands = 17 architectural instructions, same circuit, schedule,
strict checks and guard as verify23):

- TAG writes: LOCAL TAG ← 1, OP XOR → TAG, READ NOT → TAG, LOCAL TAG ← 0, OP OR → TAG (ports swapped);
- TAG-masked fused add → row (the multiply step);
- STORE_CAR, TAG-masked and command-masked;
- command-masked fused NAND → row;
- READ → TAG, then LOCAL TAG ← CAR;
- OP add without destination;
- inverted MOVE (READ NOT → row);
- in-place add (dest = port-A source);
- external READs.

Every TAG-writing step changes TAG in at least one lane, so a missed strobe would be detected.

| corner | PASS | strict failures | harness mismatches | min sense margin / G (mV) | WL far end max at SAE / precharge (mV) | disturb max (V) | RES setup min (ps) |
|---|---|---|---|---|---|---|---|
| SS | **PASS** | 0 | 0 | 200 / 115 | 0.2 / -0.0 | 0.121 | 402 |
| TT | **PASS** | 0 | 0 | 267 / 134 | 0.0 / -0.0 | 0.155 | 816 |
| FF | **PASS** | 0 | 0 | 281 / 154 | -0.0 / 0.1 | 0.214 | 995 |

### 3.2 Storage disturbance, retention and register hold (wave23: repeat of verify23 with the waveforms kept)

The repeat of verify23 with the waveforms kept (`scripts/v23/wave23.py`) uses an identical configuration and
program. It reproduces the stored results: identical outcome at SS / TT / FF: 0 strict failures, margin 205.3 / 267.0 / 281.5 mV (stored 205.3 / 267.0 / 281.5), disturb 0.121 / 0.154 / 0.214 V.

Disturbance metric: over each command window, for every probed cell that the command does not intentionally write,
- low-node rise = max(min(q, qb));
- high-node droop = max(VDD − max(q, qb)).

Rows accessed by the command (the operand rows of a sense) are separated from the unaccessed rows. Half-selected
cells are the masked-off columns of the written row.

| corner | low-node rise, accessed rows (V) | high-node droop, accessed (V) | low-node rise, unaccessed (V) | high-node droop, unaccessed (V) | half-selected cell (V) | RES hold min (ps) | retention: probed cells wrong at the end |
|---|---|---|---|---|---|---|---|
| SS | 0.121 | 0.016 | 0.114 | 0.013 | 0.114 | None | 0 of 256 |
| TT | 0.154 | 0.018 | 0.154 | 0.008 | 0.154 | 535 | 0 of 256 |
| FF | 0.214 | 0.018 | 0.214 | 0.010 | 0.214 | 444 | 0 of 256 |

## 4. External view

The external interface sees only command-level latencies (table above, in ticks) and one response per command;
none of them depends on the SA topology (`v23_final_architecture.md` §3).
