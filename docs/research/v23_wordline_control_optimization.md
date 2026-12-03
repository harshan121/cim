# V2.3 word-line (row) control optimization (brief §7)

Testbench: `scripts/v23/rowctl23.py` (+ `spice/v23/rowctl_v23.spice`) → `results/v2.3/rowctl23.json` (W0–W4, 144
simulations) and `rowctl23_w5.json` (W5, 30). The circuit is the row path of `scripts/v21/macro21.build`, verbatim
for W0: predecoders (pdec2 / pdec1) on settled addresses, enable buffer(s), every row gate and every WL driver of the
array (they are the enable load and the leakage), the 64-column WL RC of the selected rows (1.3 Ω + 0.36 fF wire +
cell gate per column; split cell: half the gate per port). Enable trunk RC along the rows: 1.2 µm row pitch,
0.15 fF/µm, 0.44 Ω/µm (estimates from `parasitics.json`; macro21 has no enable wire, W0 is reported both ways).
Operand rows 0 (left port) and R − 1 (right port). All SG13G2 LV, schematic + estimated parasitics [Sch].
Delays: enable input 50 % → far-end WL 50 %.

## 1. Candidates

| | enable path | same principle for B2 |
|---|---|---|
| W0 (as built) | in_aen → cbuf 1.2/2.4 → **every row gate** (I+: rowsel nand3 → nand4 per port, right port via the shared aenb = AND(aen, both)) → wldrv2 | rowsp gate per row |
| W1 | W0 with the global buffer 4× (cbuf 4.8/9.6) | same |
| W2 / W3 | W1 + one local cbuf (1.2/2.4) per 8 / 16 rows | same |
| W4 | row select **static** (predecoded, settled during precharge, enable input tied high); the enable enters only at the WL driver: wl = INV(NAND2(sel, eg)) (`wldrv_g`); eg = INV(NAND2(group select, en)) per 8-row group, so only the addressed group's local enable toggles (divided / hierarchical word-line decode, Amrutur–Horowitz); group select from a 3-input decoder per group (6 T counted) | same |
| **W5** | W4 with **16-row groups whose select is the existing top predecoder output** (address bits 4–5 at 64 rows, pdec1 at 32) — no group decoder; local inverter scaled with the group (2.4/4.8) | same |

In W4/W5 a single-row access (READ, WRITE, WB: both WLs of one row) is made by the controller driving the same row
address on both ports and pulsing both enables; the `both` buffer and the shared `aenb` gate are removed from the row
path.

## 2. Results, I+ (split WL), SS 1.08 V −40 °C, with enable wire

| rows | metric | W0 | W1 | W2 | W3 | W4 | **W5** |
|---|---|---|---|---|---|---|---|
| 16 | t_on / t_off far (ps) | 595–602 / 600–604 | 485–496 / 483–490 | 608–619 / 609–616 | 663–673 / 670–677 | 454 / 481 | **489 / 514** |
| 32 | t_on / t_off | 790–799 / 832–836 | 565–577 / 565–573 | 665–676 / 673–680 | 730–741 / 746–753 | 464–465 / 490 | **496 / 520** |
| 64 | t_on / t_off | **1040–1053 / 1086–1094** | 635–650 / 635–645 | 681–693 / 687–695 | 740–751 / 756–764 | 484 / 507 | **509 / 531–532** |
| 64 | operand skew (ps) | 12 | 15 | 12 | 11 | 1 | **0.4** |
| 64 | energy / activation, both ports (fJ) | 621 | 756 | 1079 | 916 | 466 | **523** |
| 64 | standby leakage SS / FF | 3.7 nW / 11.8 µW | 3.7 / 12.1 | 3.9 / 12.9 | 3.8 / 12.5 | 3.1 / 11.2 | **3.1 / 11.1** |
| 64 | transistors / ΣW (µm) | 3306 / 3002 | 3306 / 3034 | 3370 / 3120 | 3338 / 3077 | 2468 / 2620 | **2324 / 2509** |
| 64 | min. enable pulse reaching ≥ 0.9 VDD at the far end | **> 400 ps (400 ps swallowed)** | 300 ps | 300 ps | – | 250 ps | **250 ps** |

TT / FF at 64 rows: W0 642–654 / 438–449 ps on, 729–735 / 572–575 off; W5 328 / 245 on, 351 / 263 off.
B2 (single port) shows the same behaviour: W0 1035 / 1092 ps at 64 rows SS, W5 529 / 552 ps (1160 T vs 1008 T — B2's
as-built row gate is smaller, so W5 adds devices there; energy 276 vs 322 fJ).
An overshoot of the far-end WL of ≈ 3 % above VDD appears identically in every variant (coupling through the driver
Miller capacitance with 20 ps input edges); it is not a variant difference.

## 3. Where the as-built delay comes from (64 rows, SS)

| contribution | evidence | size |
|---|---|---|
| WL RC over 64 columns | near vs far end, all variants | **1–2 ps** — negligible |
| enable wire RC along 64 rows | W0 with vs without wire | 30–35 ps |
| **enable buffer fan-out** (one 1.2/2.4 cbuf driving 64 × 2 row gates) | W0 → W1 | **−405 ps on, −450 ps off**; W0 grows 595 → 790 → 1040 ps for 16 → 32 → 64 rows (≈ 7.5 ps per row) |
| gate depth in the enable path (rowsel nand3 → nand4 → driver) | W1 → W4 / W5 (enable enters only at the driver NAND) | −125 … −150 ps |
| local re-buffering | W2 / W3 vs W1 | +45 / +105 ps (adds depth; the trunk RC is too small to need it) |
| pulse distortion (t_off − t_on) | W0 +45 ps SS, +125 ps FF (wider WL than enable); W1 ≈ 0; W5 +22 ps (all corners) | |
| driver | wldrv2 / wldrv_g final stage unchanged (wp 3 / wn 1.5) | – |

The as-built 64-row problem is fan-out of a single small buffer plus enable-path depth, not wire RC. It is also the
cause of the V2.2 32 × 64 findings: the "real" development window shrank (enable path +160 ps from 16 to 32 rows) and
the write WL outlasted its command by 0.82–0.99 ns.

## 4. Selection: W5

- simplest of the fast options: no new decoder (the group select is an existing predecoder output), fewer devices
  than W0 (−30 % at 64 rows), lower energy (−16 %) and equal leakage;
- delay essentially independent of the row count (489 → 509 ps from 16 to 64 rows at SS) and of the port (skew 0.4 ps
  vs 12 ps), so the development window is the enable pulse width ± 25 ps at every depth and corner;
- shortest reliable pulse 250 ps at 64 rows SS (W0 cannot transmit 400 ps);
- W4 is 25 ps faster but needs a group decoder and 144 more devices; W1 (bigger buffer only) leaves the depth and the
  row-count dependence.

The same principle applies to B2 (single port): static select + gated driver. Implemented in `macro21`
(`Cfg.rowctl = "W5"`, default "W0" unchanged; byte-identical netlists checked for i21fb / conv21 / i21) and used by
the V2.3 verification (`scripts/v23/verify23.py`). Note: at 16 rows macro21's W5 groups are 4 rows (the top
predecoder covers bits 2–3); the rowctl23 W5 point at 16 rows uses one 16-row group.

## 5. Consequences for the timing contract

With W5 the far-end WL follows the enable by ≈ 0.5 ns (SS) / 0.33 (TT) / 0.25 (FF) on both edges. The contract
(`v23_instruction_timing_contract.md`) therefore times SAE, the next precharge and the command end against the WL
**fall** (t_off + fall to 10 % + guard), not against the enable edge.
