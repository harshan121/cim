# I+ 64-column slow-corner failure: measurement validation, reconstruction and root cause

## Evidence labels and sources

Every statement is labelled:

| Label | Meaning |
|---|---|
| **[M-array]** | measured on the stored full 16 × 64 array transient |
| **[M-red]** | measured on the reduced transistor-level circuit (validated against the array within 1 %) |
| **[M-char]** | primitive characterization |
| **[A]** | analytical from measured parts |
| **[H]** | unverified hypothesis |

**Baseline commits:**
- `990a8b3`: partial array evaluation;
- `15b2f77`: Phase A reconstruction;
- `78026d1`: reduced-circuit correlation;
- `53e93b7`, `8aa18d3`, `5996086`: checker, discriminator, dependency test.

The array netlists were not modified. The `control_tree()` refactor and the new `t_lpost` option produce byte-identical array netlists, checked by SHA-256 for I+ / B2 at 4, 8 and 64 columns.

## 1. Gate A: trustworthy measurement

### 1.1 What went wrong in the first dependency experiment

It was discarded; its numbers are not used anywhere.
1. A capture was associated with the next command boundary instead of with its own strobe. The strobe arrives after its window, so the checker sampled the value from before the capture. The result was false "settled mismatches".
2. The ideal SA outputs arrived about 350 ps late: `f` changed 1.50 ns after the SAE source, against 1.15 ns in the array. That produced false setup violations in the add commands.
3. (Found during validation.) The writeback check treated residual bitline levels as drives. The reduced circuit has no precharge, so bitlines keep the levels of the previous write.

### 1.2 Checker (`scripts/v21/ctrl/checker21.py`)

**Capture event.** A capture belongs to the command that launched its strobe. It is the first rising 50 % crossing of the column's local clock after that launch, within 1.5 ns. The next capture of the same register bounds the sampling instant.

**Classes:**

| Class | Meaning |
|---|---|
| `correct_in_window` | correct, valid (10 / 90 % VDD) by the window end |
| `correct_after_window` | correct, valid only after the window end |
| `setup_fail` | wrong, with negative setup slack |
| `hold_fail` | wrong, with negative hold slack |
| `wrong_data` | wrong, timing met |
| `missing_strobe` | no clock edge within 1.5 ns of the launch |
| `+glitch` | flag on a correct result: transient excursion of Q |
| `dependency_fail` | consumer failure caused by a correctly settling producer that settled within t_su of the consumer clock |
| writeback | polarity at the end of WWL; "driven" observed from `wen` or from bitline motion; `writeback_corruption` / `writeback_source_unstable` |

**Synthetic validation:** 11 tests (`tests/test_v21_checker.py`), one per class, plus:
- a strobe arriving after its window;
- sampling bounded by the next event;
- residual bitlines that must not count as a drive;
- an observed `wen` drive.

All pass. [M]

**Real-data validation:** on the stored array, the checker classifies all 544 RES / CAR captures in the saved columns (groups 0 and 3) as correct. [M-array] Its command-12 settle time, 640 ps after the window, matches the manual reconstruction (635 ps).

### 1.3 Ideal sense-amplifier stimulus

| Property | Array | Reduced (ideal SA) | Status |
|---|---|---|---|
| `f` change after the SAE source, SS 16 × 64 | 1038–1200 ps (median 1152) | 1122–1176 ps (median 1163) | median matched (+1 %); the spread is narrower |
| SA output levels | rail-to-rail StrongARM outputs | ideal 0 / VDD | equivalent for the logic levels |
| SA output transition time | not saved in any array run | 50 ps ideal edge | **not matched (unknown)** |
| Data-dependent SA resolution (small differential → slower) | present (spread above) | absent | **not reproduced** |
| SA output drive and loading | real StrongARM driving amux21 / lut4 / carry21 | ideal source (infinite drive) | **not reproduced** |
| SA kickback on bitlines, SA supply current | present | absent | **not reproduced** |
| Variation over PVT | – | TT and FF delays scaled by FO4 ratio, not measured | **estimated** |

**Consequence.** The isolated experiment is valid for **local-transfer** timing, where the SAs are in reset (the failing case), and for **dependency structure** (who consumes what, when). For the setup margin of **sense-command** captures it is approximate by the array's spread (about ±80 ps). Those margins are taken from the array data instead (§2), not from the reduced circuit.

**Gate A decision:** the checker is validated, synthetically and against the array. The reduced-circuit results are used only within the scope stated above.

## 2. Gate B: physical event sequence

### 2.1 Command 12, `LOCAL RES ← CAR`, 16 × 64, SS 1.08 V −40 °C

| Segment | Value | Source |
|---|---|---|
| Command start; selects launched (ideal source; the controller is not modelled) | 30.85 ns | [M-array] |
| Selects at the columns (same tree as the strobe) | ≈ +0.30 ns | [M-red] |
| D (`r`) valid, latest column | 31.43 ns | [M-array] |
| Strobe launch (tick 13 of 15) | 31.51 ns | [M-array] |
| Window end; next command starts | 31.60 ns | [code] |
| Local clock at the flip-flops: groups 0 / 1 / 2 / 3 | 31.810 / ≈ 31.810 / ≈ 31.811 / 31.811 ns (tree 300–302 ps, skew ≤ 3 ps) | groups 0 and 3 [M-array]; 1–2 [M-red] |
| Clock 10–90 % rise / 90–10 % fall at the leaf | 166–190 / 143 ps | [M-array] |
| Pulse width: source / leaf | 520 / 511 ps | [M-array] |
| Setup: requirement / slack (worst) | 171 / 210 ps | [M-char] / [M-array] |
| Hold slack (worst, all captures) | ≥ 554 ps | [M-array, checker] |
| clk → Q50: 0→1 / 1→0 | 234 / 306 ps | [M-array] |
| clk → valid: 0→1 / 1→0 | 351 / 424 ps | [M-array] |
| RES valid, worst of 48 switching columns | 32.235 ns (= window end + 635 ps) | [M-array] |
| Harness check (window end + 10 ticks, 50 % threshold) | 32.05 ns | [code] |
| First consumer of RES (`WB 3 TAG`, first bitline drive) | 33.60 ns | [M-array] |

### 2.2 Slack definitions and values (command 12)

| Slack | Definition | Value |
|---|---|---|
| Setup | t_clk − t_D,last − t_su | +210 ps [M] |
| Hold | t_D,first-after − t_clk − t_h | ≥ +554 ps [M] |
| Completion (harness) | t_check − t_valid | −185 ps (10 / 90 %); −140 ps at 50 % [M] |
| **Dependency** | t_first-use − t_valid − t_path | ≥ +1.2 ns to the writeback drive [M] |
| Writeback (TAG → masked write, commands 13 → 14) | first drive − TAG valid | +763 ps (TAG 0→1 only in this run) [M-array] |

### 2.3 Worst-case dependency sequences (reduced circuit, SS, 64 columns, existing timing) [M-red]

Program `dep21.PROG`:
- consecutive adds with carry dependence;
- carry → result immediately after a carry update;
- RES consumed by feedback (`OPR`);
- TAG update → masked writeback;
- repeated RES captures with alternating data;
- result → carry feedback (`OPR add`);
- **TAG 1 → 0 in all columns immediately before a TAG-masked writeback** (no column may be written);
- **RES 1 → 0 in all columns immediately before an unmasked writeback** (all must write 0).

Results:
- **All 22 capture events (64 columns each) and all 3 writebacks are architecturally correct.** No setup, hold, dependency or writeback failure. Minimum setup slack 78 ps (CAR in add commands, SA-timing dependent, see §1.3); minimum hold slack 144 ps.
- Every local transfer settles 480–660 ps after its window: **completion-check violations, 9 of 13**.

**Tight producer → consumer pairs (`dep21 tight`, SS, existing timing and t_lpost = 4) [M-red]: 0 failures.**
- `CAR ← const` followed immediately by `RES / TAG ← CAR` is safe by construction: during the producer, the result-select mux already drives D to the same constant (K path), so D does not change at the consumer's clock.
- The tightest real pair is a sense-produced CAR (ADD) followed immediately by `RES ← CAR`: setup slack 187 ps.
- Minimum hold slack 143 ps (SS) and 99 ps (FF 1.32 V 125 °C, `dep21 ff`).

**Gate B decision.** The original failure is a **command-completion problem**: the declared window ends before the result is valid. It is **not** a producer-consumer dependency violation in any legal sequence tested at SS: every consumer samples at least about 0.7 ns after the producer is valid. The dependency slack is positive but finite. By the calibrated model it falls to about 0 at about 512 columns (SS) with the present tree (`physical_scaling_model.md`) [A].

## 3. Gate C: competing hypotheses

### H1: timing allocation inside the command
- **Hypothesis:** enough total time, but the capture strobe sits too close to the command boundary.
- **Supporting:**
  - The launch is at tick 13 of a 15-tick command for every local transfer [code].
  - Only 90 ps of the 722 ps launch-to-valid lies inside the window [M].
  - Lengthening `t_lset` moves the launch with it, leaving post-strobe time unchanged [code].
  - D is valid 381 ps before the clock reaches the flip-flops, against t_su = 171 ps [M]. The launch can therefore move earlier by at most about 210 ps (4 ticks) at SS, and only at zero setup margin.
- **Contradicting:** none.
- **Smallest discriminating experiment:** the post-strobe-tick sweep (`t_lpost` = 4, 8) and an earlier launch (`t_lset` 6). Queued; the reduced circuit takes about 12 min per point.
- **Prediction:** completion moves 1:1 with `t_lpost`; capture correctness and hold are unchanged. `t_lset` 6 cuts the setup slack by about 200 ps, to about 0 at SS. So an earlier launch is **not** a usable fix at SS; explicit post-capture time is.
- **Result [M-red, SS, 64 columns]:** with t_lpost = 4, the latest local-transfer settle moves from 660 to 460 ps after the window (−200 ps, exactly 1:1). Harness violations fall from 11 of 13 to 0. Setup (184 ps) and hold (143 ps) are unchanged, with 0 architectural failures. TT with the existing timing: 400 ps, 0 violations. **Confirmed.**
- **Confidence:** high.

### H2: global control fan-out
- **Supporting** [M-red, existing tree, SS]: tree delay 229 / 254 / 301 / 392 / 569 ps at 16 / 32 / 64 / 128 / 256 columns. Skew ≤ 2 ps up to 64 columns, 36 ps at 256. The global stage's electrical effort grows with the number of groups.
- **Separated contributions** [A]:
  - wire RC (Elmore) < 2 ps at 64 columns;
  - gate capacitance of the local-buffer inputs plus trunk wire capacitance on the fixed 2.4 µm global driver: the dominant width-dependent term;
  - local-net load (16 × 3.8 fF + wire): constant with width.
- **Contradicting:** the completion violation already occurs at **16 columns** [M-red]: RES valid 563 ps after the window (predicted from parts: 569 ps). Width adds only about 70 ps from 16 to 64.
- **Confidence:** high that fan-out is secondary at 64 columns and dominant beyond about 128.

### H3: storage element
- **Supporting:**
  - clk → valid at the RES load: 424–430 ps at SS = **59 % of launch-to-valid** [M-array, M-char].
  - The output is a minimum inverter (0.3 / 0.6 µm) driving 10 fF: at SS, clk → valid rises from 309 ps (2 fF) to 468 ps (10 fF lumped) [M-char].
  - Width-independent.
- **Contradicting:** setup (171 ps), hold (−11 ps) and minimum pulse width (120 ps) are not limiting. The register is slow, not malfunctioning.
- **B6:** see `register_architecture_study.md`. The corrected variant measurement is pending.

### H4: unequal data and control propagation
- **Supporting:** none for a failure. Selects and strobes share the same tree and buffers, so they scale together.
- **Measured:**
  - setup ≥ 184 ps on all local transfers at SS;
  - hold ≥ 144 ps at SS;
  - the next command's selects are launched 2 ticks after the strobe and travel the same tree, which protects hold by construction.
- **Risk:** a faster strobe tree without a matching select tree would erode setup. An earlier launch (`t_lset` < 6) erodes setup: D needs about 380 ps from the select launch at SS [M].
- **Pending:** the fast-corner hold check (FF 1.32 V 125 °C), queued.
- **Confidence:** medium-high that H4 is not a cause.

### H5: the synchronous command abstraction
- **Supporting:**
  - Completion differs by command class: sense captures settle 170–290 ps after their window, local transfers 480–660 ps [M-array, M-red].
  - The window end is not a completion event for any class.
  - Column-to-column spread inside one capture is small: ≤ 3 ps clock skew and < 2 ps clk → Q spread at 64 columns [M]. It grows to about 36 ps skew at 256 [M-red].
- **Conclusion:** a synchronous abstraction remains valid if completion is defined per command class as the worst column plus a guard band. Asynchronous per-column completion is not needed at 64–256 columns.
- **Confidence:** high.

### Ranking of causes by contribution

1. **H1 (timing allocation).** The command declares completion 90 ps after the launch, but the physical launch-to-valid time is 722 ps. D is needed about 550 ps after the select launch (tree + logic + t_su), so the launch cannot move much earlier (at most 210 ps, at zero margin). The contract must instead reserve explicit post-capture time (about 13 ticks at SS, 64 columns) or let independent commands overlap it. No circuit change is needed. [A; verification queued]
2. **H3 (register output stage at the RES load).** Largest single delay, 424–430 ps (59 %), width-independent.
3. **Intrinsic distribution delay** of the 4-stage buffer path: 229 ps at 16 columns, SS.
4. **H2 width-dependent fan-out:** +70 ps from 16 to 64 columns, +340 ps from 16 to 256 (SS).
5. H4 and H5: not causes.

**SS is the limiting corner for completion.** TT launch-to-valid at 64 columns is 470 ps, inside the current allowance [A, calibrated]. FF is relevant only for hold (queued).
