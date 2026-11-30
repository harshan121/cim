# Control distribution, peripheral timing and scaling of the I+ / B2 macros (SG13G2)

Status: **Phase A complete: root cause from existing evidence, no new simulation.** Later phases are added as
they are carried out. Each number is labelled by origin: **[W]** measured from stored transistor-level
waveforms, **[C]** read from the generator / netlist code, **[A]** analytical estimate with stated
assumptions, **[L]** literature.

Data: `results/v2.1/ctrl/phaseA.json`, produced by `scripts/v21/ctrl/phaseA_extract.py` from
`results/v2.1/evidence/scale_i21fb_16x64_ss_1.08_-40_rs_PARTIAL` (commit `990a8b3`) and the earlier array and
screening runs.

## A1. How a local transfer is generated [C]

`scripts/v21/macro21.py::schedule`, `("LOCAL", dest, src)`:

| Tick (50 ps) | Action |
|---|---|
| 0–2 | decode: select lines (`arith`, `arithb`, `kk`, LUT lines forced 0) change at tick 0 |
| 3 … 3 + t_lset − 1 | wait (`t_lset` = 10) |
| 3 + t_lset (= 13) | strobe launched (`ck_res`, `ck_tag` or `ck_car`) |
| 14 | response; **command window ends** after this tick (15 ticks = 0.75 ns) |

- **Ideal stimulus.** Every control net starts at an ideal PWL source with 20 ps edges, at the input of the first buffer. The controller is not simulated, and its launch delay is zero by construction.
- **Pulse width.** Strobes are fixed 0.5 ns pulses (`strobe_w`), independent of the 2-tick strobe phase, so the pulse continues into the next command.
- **The launch is tied to both ends of the command.** It sits at start + 3 + t_lset, which is always exactly 2 ticks (0.1 ns) before the window ends. **Lengthening t_lset (for example "0.5 → 0.7 ns") moves the strobe by the same amount and leaves the time after the strobe unchanged. It would not fix the failure.**
- **Completion check.** `evaluate` samples state at window end + 10 ticks (0.5 ns), for every command type. This check time is a harness convention; there is no architectural completion definition behind it.
- **Next command.** The following command starts at window end, while the strobe is still propagating.

## A2. Existing control network [C]

The network is the same for every pulsed net (`ck_res`, `ck_car`, `ck_tag`; `ck_opa` in B2). Selected configuration: `group` = 16, `gbuf_wn` = `lbuf_wn` = 2.4 µm.

```
in_ck_res (ideal PWL)
  └ XG cbuf: inv 1.2/2.4 µm -> inv 2.4/4.8 µm   (global, vcbg rail)
      └ trunk: tap0 = driver output; taps 1..3 via R 16.9 Ω + C 5.76 fF each   (38.4 µm segments)
          └ per tap: XL cbuf: inv 1.2/2.4 -> inv 2.4/4.8   (local, vcbl rail)
               └ RL 8.45 Ω -> CL 5.76 fF + 16 × ck pin of the column (RES dff: 4.1 fF measured, pincap21)
```

| Item | Value |
|---|---|
| Stages, source to flip-flop clock pin | 4 inverters (2 global, 2 local), then the inverter inside the flip-flop (XI0) |
| Polarity | non-inverting at the pin, active-high pulse, posedge capture |
| Wire model | M2–M5 0.088 Ω/sq at 0.2 µm width (0.44 Ω/µm), 0.15 fF/µm, 2.4 µm column pitch. **Only the trunk segments and one local segment per group: no coupling, no via resistance, no supply network.** |
| What changes with width | groups = ceil(C / 16): number of trunk taps and local buffers, trunk length. **Sizes are not scaled.** Below 16 columns, group = C (one local buffer). |
| Hierarchy | yes, two levels (global + 1 local buffer per 16 columns) |
| Wire RC [A, Elmore] | trunk about 1 ps to the far tap; local segment 8.45 Ω × 71 fF ≈ 0.6 ps. **Wire RC is < 1 % of the delay**, consistent with the 0.5–3 ps measured skew between group 0 and group 3. |

## A3. The storage element [C]

The RES / CAR / TAG registers are `dff` in `spice/compute/column_latches.spice`: a static **transmission-gate master-slave, positive-edge** flip-flop.
- The clock is inverted locally in every cell (XI0).
- The master is transparent while ck = 0; the slave captures on the rising ck edge.
- CAR is preceded by NOR(cout, cset) and an inverter (`carry_latch21`).

It is not a pulsed latch, so pulse width matters only for minimum high / low time and re-arm, not for transparency.

The characterized setup and hold come from `results/v2/premc/latch_timing.json`: 45 PVT points, worst data edge, pass / fail capture at a 20 fF clock load. At SS 1.08 V −40 °C: **t_su = 171 ps**, t_h = −11 ps, characterized at a ck slew (20–80 %) of 143 ps.

## A4. Reconstructed failure: command 12, `LOCAL RES ← CAR`, I+ 16 × 64, SS 1.08 V −40 °C [W]

| Event | Time (ns) | Note |
|---|---|---|
| Command start; selects change at the ideal sources | 30.85 | |
| Latest data (`r`) transition before the clock | 31.43 | latest of the 24 measured switching columns; data-to-clock separation min 381 ps |
| Strobe launch (source 50 %) | 31.51 | tick 13 of 15 |
| Command window end; next command (`LOCAL TAG ← CAR`) starts | 31.60 | |
| Clock at the flip-flops (leaf 50 %, groups 0 and 3) | 31.809–31.811 | |
| RES 50 %: 0 → 1 / 1 → 0 | +234 / +306 ps after the clock | 16 / 8 measured columns, spread < 2 ps |
| **RES receiver-valid** (90 % / 10 %) | +351 / **+424 ps** → **latest 32.235** | all 48 switching columns (value from all 64; timing for groups 0 and 3) |
| Harness check | 32.05 | **185 ps before the latest valid** |
| First dependent use of RES (`WB 3 TAG`, first WWL tick) | 33.20 | 0.97 ns after RES is valid |

**Switching activity:** 48 of 64 columns switch, 32 rising and 16 falling, all at once.

**The 218 ps setup slack** = data-to-clock separation (≥ 381 ps, measured) − characterized t_su (171 ps). It is a margin against a characterized requirement, not a raw separation. It is positive: the data side is not the problem.

**Decomposition** (launch → RES valid, worst column):

```
  controller launch delay          0 ps    (ideal source; not modelled)
+ control distribution           298 ps    (4 inverter stages; wire RC < 2 ps)
+ register clk -> valid (1->0)   424 ps    (clk->Q50 306 ps + output slew to 10 %)
= 722 ps after launch
  launch is 90 ps before the window end -> valid 0.635 ns after the window end
  harness allowance after launch: 540 ps (2 ticks of the command + 10-tick check offset)
```

**Root cause.**
1. **Scheduling contract (primary).** The strobe is launched at the tail of the command. The only time allowed for distribution plus register settling is the implicit 0.54 ns between launch and the harness check. There is no explicit architectural completion time. The 4-column screening never exposed this: launch to valid there is about 143 ps + clock-to-Q. In the 16 × 64 SS array it needs 722 ps.
2. **Electrical (contributing).** The 298 ps distribution delay is gate delay of a 4-stage buffer path at SS −40 °C (rise slightly slower than fall: 298 vs 289 ps, leaf rise slew 175 ps vs fall 143 ps). It is not wire RC. The register's falling output is the slower edge: 424 ps against 351 ps to valid.
3. **Not involved.** Data arrival (≥ 210 ps setup margin), pulse integrity (520 ps source width → 511 ps at the leaf; W_out = W_in + t_fall − t_rise = 520 + 289 − 298, amplitude full swing), skew (≤ 3 ps), and the SRAM cells and sensing (margin 370 mV, disturbance 0.107 V).

**Architecturally** the value is correct 0.97 ns before its first consumer. The failure is against the completion criterion, which is undefined in the architecture and arbitrary in the harness. Phase H turns it into an explicit contract.

## A5. Existing scaling evidence: `ck_res` source → leaf, rising 50 % [W]

| Run | Columns / group | Corner | Global / local final NMOS | Delay | Leaf rise slew 10–90 |
|---|---|---|---|---|---|
| `scr_i21fb_tt_1.2_27_tuned` | 4 (flat; 60 virtual columns load **only the wordline**) | TT | 0.6 / – | 95 ps | 129 ps |
| `scr_i21fb_ss_1.08_-40_tuned` / `_pvt` | 4 (flat) | SS −40 °C | 0.6 / – | 143 ps | 174 ps |
| `scale_i21fb_16x8_tt` | 8 / 8 | TT | 2.4 / 2.4 | 130 ps | 73 ps |
| `scale_i21fb_16x16_tt` | 16 / 16 | TT | 2.4 / 2.4 | 152 ps | 131 ps |
| `scale_i21fb_16x32_tt` | 32 / 16 | TT | 2.4 / 2.4 | 168 ps | 132 ps |
| 16 × 64 (partial) | 64 / 16 | SS −40 °C | 2.4 / 2.4 | 298 ps | 175 ps |
| 16 × 64 TT | 64 / 16 | TT | 2.4 / 2.4 | *running* | |

**Consequence for earlier results:** the 16 × 4 screening and the 90-point deterministic PVT matrix verified the datapath with a **4-column control load**. They do not verify the 64-column control timing. The `virtual_cols` option adds wordline load only.

## A6. Preliminary logical effort of the existing path [A]

**Assumption:** gate capacitance 1.3 fF per µm of total gate width (the V2 audit's factor; measured pin loads were 30–45 % above that estimate, so the input capacitances are measured in Phase C).

| Stage | Size (N / P µm) | C_in | Load | h |
|---|---|---|---|---|
| 1 global inv | 1.2 / 2.4 | 4.7 fF | stage 2 | 2.0 |
| 2 global inv | 2.4 / 4.8 | 9.4 fF | 4 local inputs (18.7 fF) + trunk wire 17.3 fF | 3.8 (branching 7.7 at this node) |
| 3 local inv | 1.2 / 2.4 | 4.7 fF | stage 4 | 2.0 |
| 4 local inv | 2.4 / 4.8 | 9.4 fF | 16 × 4.1 + 5.8 = 71.4 fF | **7.6** |

- **Path effort:** F = 2.0 × 3.8 × 2.0 × 7.6 ≈ 117, for G = 1 (inverters) with branching included.
- **Stage count:** n_opt = ln F / ln 3.6 ≈ 3.7, so **4 stages is appropriate**.
- **Equal effort:** f = 117^(1/4) = 3.3 per stage. The current efforts (2, 3.8, 2, 7.6) are unbalanced: Σh = 15.4 against 13.1 for equal effort.
- **Expected gain from re-tapering at the same stage count:** about 12 % of the effort delay (≈ 2.3 τ out of 19.4 τ, with p ≈ 1).
- **Calibration:** 298 ps ≈ 19.4 τ gives τ ≈ 15 ps and FO4 ≈ 77 ps at SS 1.08 V −40 °C. This is a rough estimate; FO4 is measured in Phase C.

So the existing tree is already hierarchical and close to logical-effort-optimal in stage count. Re-sizing can recover only about 35–45 ps of the 298 ps. **The 185 ps deficit cannot plausibly be closed by sizing alone without a large energy cost.** Scheduling (where the strobe sits relative to the completion point, Phase F C0) is the first lever. Sizing (C1) and edge optimization (C2) are secondary.

## A7. Smallest circuit that can reproduce the failure

One pulsed net, `ck_res`, extracted exactly:
- ideal source → global `cbuf` 2.4 → trunk (3 × 16.9 Ω / 5.76 fF) → 4 × (local `cbuf` 2.4 → 8.45 Ω / 5.76 fF);
- **64 real `dff` instances** as receivers, with D driven from the actual `rsel21` path. CAR and selects come from the same ideal-source and tree arrangement, or from ideal sources timed to the measured arrival for an isolated register test;
- the same rails (`vcbg`, `vcbl`, `vlat`) and SS / TT models.

That is about 1,400 transistors against about 21,000 for the 16 × 64 array: seconds to minutes per transient. It contains every element of the decomposition in A4: the ideal launch, the 4 stages, the trunk and local RC, the real clock pins, and clk → Q with 48 simultaneous switching registers (32 rising, 16 falling). It does not contain coupling to other control nets or the supply network; neither is modelled in the full array either.

## A8. Open items carried to the next phases

1. **Phase C:** measure C_in, FO4 and τ (TT, SS −40 °C) of the actual `inv` / `cbuf` / `dff` to replace the 1.3 fF/µm assumption.
2. **Phase D / E:** build the reduced circuit (A7), correlate to 298 ps / 424 ps within 10 %, then sweep launch position, post-strobe settling ticks and t_lset independently.
3. **Phase H:** define completion per command class (the RES / CAR / TAG valid time plus a guardband ≤ the next legal dependent use) and replace the harness's fixed +10-tick check with that contract (the threshold itself is not relaxed).
4. **B2:** measure. It shares the local-transfer schedule, the tree and the registers, and also has `ck_opa` (LOADA).
5. **TT 16 × 64:** the I+ run in progress gives the TT distribution delay at 64 columns, in place of the expected ≈ 185 ps from the trend.
