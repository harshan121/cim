# V2.3 Phase A: differential-sensing feasibility from existing waveforms

**Status, 2026-12-03.** §6 (32 × 64 full array) added.

**Method.** No new simulation was run for this phase.

**Script:** `scripts/v23/phaseA.py`, which writes `results/v2.3/phaseA.json`. Figures: `scripts/v23/fig23.py`.

**Sources:**

| Source | Detail | Basis |
|---|---|---|
| Full arrays, every cell explicit | I+ 16 × 64 SS, 1.08 V, −40 °C: `results/v2.1/evidence/scale_i21fb_16x64_ss_1.08_-40_rs/waveforms.npz` (64 columns, 5 two-row OP2 commands, 5 single-row OPR / READ commands). B2 16 × 64 SS, likewise | measured, full array [M-arr] |
| 32 × 64 full array | I+ 32 × 64 SS (`scale_i21fb_32x64_ss_1.08_-40_rs`, run 2026-12-02/03, 5 h 03 min, 7.1 GB peak). Operands are rows 0 and 31 (far apart) and rows 16 and 1 | measured, full array [M-arr], §6 |
| V2.2 reduced-column trajectories | `results/v2.2/cache22*.jsonl`, mode `traj`: no SA fire, WL held, BL and BLB on a 10 ps grid. I+: 16–256 rows at SS / TT / FF and Vref 0.70 / 0.80 / 0.86. B2: 16–512 rows | measured, reduced column [M-red] |

**What Phase A does not test.** No new amplifier is present. Phase A shows which **signals** exist on the bitlines. A new SA adds its own input capacitance, kickback and offset; Phases B and D measure those.

## 1. The decision regions of the split-wordline cell (verified)

I+ OP2(a, b) puts row a on the **left** access device (BL) and row b on the **right** one (BLB). Each line therefore sees one cell (audit §2):
- BL falls ⇔ A = 0;
- BLB falls ⇔ B = 1.

With D = BL − BLB, the expected regions are those of a conventional two-row activation, but for a different reason:

| A, B | BL | BLB | D | VCM |
|---|---|---|---|---|
| 0, 0 | falls | held | **negative** | VDD − ΔV/2 |
| 1, 1 | held | falls | **positive** | VDD − ΔV/2 |
| 0, 1 | falls | falls | ≈ 0 (row and timing imbalance only) | **VDD − ΔV** (falls towards 0) |
| 1, 0 | held | held | ≈ 0 exactly (leak droop only) | VDD (above it during the WL coupling bump) |

**Verified on the 16 × 64 SS full array** (16 columns per class, command 2, `OP2 0 15 XOR`; figure `fig/v23a_diff_iplus_16x64.svg`):

| Class | D at window 0.1 ns | D at 0.2 ns | D at 0.3 ns | D at 0.5 ns | D at 1.0 ns (SAE) | VCM at 0.1 / 0.3 / 0.5 ns |
|---|---|---|---|---|---|---|
| 00 | −166 to −162 mV | −445 to −440 | −715 to −711 | −1084 | −1148 | 1.06 / 0.79 / 0.60 V |
| 11 | +120 to +123 | +392 to +396 | +666 to +670 | +1068 | +1148 | 1.08 / 0.81 / 0.61 V |
| 01 | **−43** | **−48** | **−45** | −15 | 0 | 1.00 / **0.45** / **0.07** V |
| 10 | 0 | 0 | 0 | 0 | 0 | 1.14 / 1.14 / 1.14 V |

The figure is `fig/v23a_diff_iplus_16x64.svg`. Panels: D(t) per class; VCM(t); the feasible AND / NOR threshold intervals.

**Findings:**

1. **The three regions exist** and are separated within 0.1 ns of the WL edge. The existing split-WL sequence needs no change to produce them.

2. **The mixed 01 class is not centred.** BL falls 43–48 mV ahead of BLB while both develop.
   - Cause (measured): the right wordline reaches 50 % 5–17 ps after the left one. The `XRR` row gate has the extra `aenb` stage.
   - The error equals skew × discharge slope, so it shrinks on longer bitlines.
   - The 00 / 11 magnitudes are also unequal (166 against 121 mV at 0.1 ns) for the same reason.
   - Over all five OP2 commands, the largest mixed |D| before SAE is 15–48 mV.

3. **The 10 class is exact:** D = 0 to within 1 mV. Both lines are held, and the WL coupling bump (+63 mV above VDD) is common mode.

4. **The common mode of the 01 class collapses:** 0.45 V at 0.3 ns, 0.07 V at 0.5 ns, about 0 at the as-built SAE.
   - The as-built I+ timing (1.03 ns window) discharges both lines **completely**.
   - At that point an NMOS-input StrongARM no longer operates in its designed regime. The V2 skew sweep shows erratic thresholds of −55 to +95 mV at VCM 0.15–0.30 V (literature §3).

   **Asymmetric differential sensing therefore has a latest decision time, not only an earliest one.** The single-ended I+ comparator has no such limit, because Vref holds its other input at 0.70 VDD.

5. **Single-row OPR / READ (pseudo-reference).**
   - With the right port only, BL stays precharged.
   - B = 1 gives D = BL − BLB > 0 (a full single-cell swing). B = 0 gives |D| ≤ 20–24 mV (leak and coupling difference).
   - The VCM never falls below VDD/2.
   - **This case has no latest-window limit.** The idle line works as a natural pseudo-reference (Wang's LCAD-SA concept), with no Vref.

6. **Storage disturbance** of every sense command is 0.106 V (full array). The development signal does not change it; it is set by the cell and WL.

7. **Bitlines during regeneration.** In the 0.3 ns after SAE, the lines move by about 130–150 mV (WL off plus StrongARM kickback). This is **after** the decision instant: the present SA has latched by then.

## 2. Feasible threshold intervals on the full array

For a fixed AND threshold T+ and NOR threshold T− with guard G on both sides, the conditions are:

```
max D(mixed) + G  <  T+  <  min D(11) − G           width_P = min D(11) − max D(mixed) > 2G
max D(00) + G     <  −T− <  min D(mixed) − G        width_N = min D(mixed) − max D(00)  > 2G
```

Earliest window (WL-driver 50 % → decision) from which both widths exceed 2G, 16 × 64 SS, all 64 columns:

| Command | Differential AND / NOR, G = 75 / 100 / 149 mV | I+ single-ended against the actual Vref, same G |
|---|---|---|
| OP2 (5 commands) | **0.12 / 0.14 / 0.17 ns** | 0.23 / 0.24 / 0.25–0.26 ns |
| OPR / READ, pseudo-reference (5 commands) | 0.12 / 0.14 / 0.17 ns | 0.23 / 0.24 / 0.26 ns |
| As-built window | 1.03 ns | 1.03 ns |

At 16 rows the differential decision is feasible about 0.09–0.11 ns earlier than the single-ended one at equal guard. Both are far inside the as-built 1.03 ns.

## 3. Row-depth scaling (reduced column, all corners)

**How the four classes are built from the reduced-column trajectories:**
- The fixture's worst case (a = 0, b = 0) gives the falling line L(t) and the held line H(t). In H(t), every unselected cell leaks the held line.
- By symmetry of the split cell (both ports use identical devices):
  - the equal classes have |D| = H − L;
  - the 10 class is bounded by |D| ≤ |VDD − H| (one line leaked, the other not);
  - the 01 class carries the measured 17 ps WL skew × |dL/dt|.

**Definitions used in the table:**
- **Latest window:** the first time the 01-class common mode (= L) falls below f·VDD. The best value of f comes from Phase B.
- **I+ single-ended:** the V2.2 pre-sense criterion. Its G = 149 mV column reproduces V2.2's w149 (0.93 ns at SS, 128 rows).

| Rows | SS earliest, G 75 / 100 / 149 (ns) | SS I+ single-ended, Vref 0.70, G 149 | SS ideal mid-reference, G 149 | SS latest (VCM 0.55 VDD) | TT earliest G 100 / latest | FF earliest G 100 / latest at 0.45 / 0.55 / 0.65 VDD |
|---|---|---|---|---|---|---|
| 16 | 0.16 / 0.18 / 0.21 | 0.26 | 0.17 | 0.26 | 0.11 / 0.15 | 0.08 / 0.14 / 0.11 / 0.09 |
| 32 | 0.19 / 0.22 / 0.27 | 0.36 | 0.23 | 0.36 | – | – |
| 64 | 0.25 / 0.30 / 0.39 | 0.55 | 0.35 | 0.56 | 0.18 / 0.33 | 0.13 / 0.32 / 0.26 / 0.21 |
| 128 | 0.37 / 0.46 / 0.63 | 0.94 | 0.60 | 0.95 | 0.26 / 0.58 | 0.19 / 0.57 / 0.46 / 0.36 |
| 192 | 0.49 / 0.62 / 0.87 | 1.33 | 0.84 | 1.35 | 0.35 / 0.82 | 0.26 / 0.81 / 0.65 / 0.51 |
| 256 | 0.61 / 0.77 / 1.11 | 1.71 | 1.08 | 1.75 | 0.44 / 1.06 | 0.32 / 1.06 / 0.85 / 0.66 |

The I+ single-ended earliest window with a better-placed Vref at SS, G = 149 mV:
- 128 rows: 0.74 ns at Vref 0.80 and 0.62 ns at 0.86;
- 256 rows: 1.33 and 1.10 ns.

The figure is `fig/v23a_window_vs_rows.svg`.

**Readings:**

1. **At equal guard, differential sensing equals an ideal reference.** With G = 149 mV, the AND / NOR pair is feasible at almost the same time as a single-ended comparator against an **ideal, mid-placed, perfectly tracking** reference (0.63 against 0.60 ns at 128 rows SS). It is also close to the E2-optimized Vref = 0.86 VDD (0.62 ns).

   The 0.70 VDD reference wastes most of the swing. The intrinsic advantage of the differential pair is **not** a larger signal. It is that the threshold is **referenced to the other line**: it tracks precharge level, coupling and leak droop, with no Vref generator, no Vref error and no shared Vref kickback node.

   **Any speed gain beyond Vref = 0.86 must therefore come from a smaller guard G.** That guard is measured in Phases B and E.

2. **The guard sets the gain.** At 128 rows SS the earliest windows are 0.37 / 0.46 / 0.63 ns for G = 75 / 100 / 149 mV, against 0.94 ns for I+ as built: 2.5× / 2.0× / 1.5× faster.

   The brief's target of a 0.4–0.7 ns window at 128 rows (SS) is met by the **signal** for any G ≤ 149 mV. With fixed timing at all corners it is met only if the latest-window condition (3) is also satisfied.

3. **Fixed timing has a window of both lower and upper bounds.** One fixed window must satisfy:

   ```
   earliest(SS, G)  ≤  w  ≤  latest(FF, VCM floor)
   ```

   Here VCM floor is the lowest 01-class common mode at which the skewed SA still decides correctly. Taking a floor of 0.55 VDD:

   | Rows | earliest SS, G = 100 mV | latest FF | Fixed window possible? |
   |---|---|---|---|
   | 16 | 0.18 ns | 0.11 ns | no |
   | 64 | 0.30 ns | 0.26 ns | no |
   | 128 | 0.46 ns | 0.46 ns | only just |
   | 256 | 0.77 ns | 0.85 ns | yes |

   With a floor of 0.45 VDD the margins open: 128 rows, 0.46 ≤ w ≤ 0.57 ns. Shorter arrays need either a PVT-tracking WL termination (replica timing, Phase F) or a skewed SA that stays correct at low common mode, measured in Phase B.

   **The same physics is the reason C1 keeps the bitline voltage high.**

4. **Coincidence of the bounds.** The latest window at VCM 0.55 VDD equals the I+ single-ended earliest window at G = 149 mV (0.95 against 0.94 ns at 128 rows SS).

   Both are the instant at which the falling line reaches about 0.55 VDD = 0.70 VDD − 149 mV. So the two schemes are **disjoint in time**: the asymmetric pair must decide before the instant at which the existing I+ comparator first may decide.

5. **B2 balanced read.** The single-cell differential read reaches 149 mV at 0.13 / 0.17 / 0.23 / 0.35 / 0.59 ns (16 / 32 / 64 / 128 / 256 rows, SS). This is the target for a balanced R-SA read mode.

## 4. Missing waveform information and the smallest simulations that close it

| Missing | Why the existing data cannot give it | Smallest closing experiment |
|---|---|---|
| Skewed-SA threshold at VCM 0.0–0.5 VDD with capacitive (kicked) lines | V2 swept with ideal sources only; erratic below 0.30 V | Phase B isolated staircase on 30 fF lines, VCM 0.3–1.0 VDD (`sa23.py screen`) |
| Random offset of the skewed pair (the topology-specific G) | V1 MC was a balanced SA at TT only (σ = 34 mV) | Phase B mismatch MC (`sa23.py mc`) |
| 01-class imbalance at rows > 32 | Fixture rows a, b are adjacent and at the far end, with no skew | **Closed for 32 rows** by the full array (§6): peak \|D\| 76 mV for rows 0 / 31. For 64+ rows: fixture with a = row 0, b = row N−1 |
| Kickback of the new pair on undischarged lines | Not present in any stored waveform | Phase D reduced column |

## 5. Verdict of Phase A

- **Feasible.** The split-wordline sequence already produces the decision regions that asymmetric differential sensing needs. The mixed-10 case is exact, and single-row accesses have a natural pseudo-reference.
- **Not automatically faster than a well-placed Vref.** The signal-limited earliest time at equal guard equals that of an ideal mid-placed reference.
- **Bounded both sides.** The 01-class common-mode collapse creates a latest decision time, which fixed timing cannot meet across SS–FF on short bitlines.

These three points define Phases B–F:
1. measure G for the skewed pair;
2. measure the low-common-mode behaviour;
3. evaluate replica-terminated WL timing.

## 6. 32 × 64 full array (I+, SS 1.08 V, −40 °C)

Same program and analysis as §1–2. The operand rows are farther apart than in the 16-row run: OP2 (0, 31) and (16, 1).

| Quantity | 16 × 64 | 32 × 64 | Reduced-column prediction for 32 rows (§3) |
|---|---|---|---|
| As-built window (WL 50 % → SAE 50 %) | 1.03–1.04 ns | **0.82–0.87 ns** (WL propagation 465–518 ps, against ~305 ps at 16 rows) | – |
| Earliest differential, OP2, G = 75 / 100 / 149 mV | 0.12 / 0.14 / 0.17 ns | **0.15 / 0.17 / 0.23 ns** | 0.19 / 0.22 / 0.27 ns |
| Earliest pseudo-reference, OPR / READ, same G | 0.12 / 0.14 / 0.17 ns | **0.15 / 0.17 / 0.23 ns** | – |
| I+ single-ended against the actual Vref, same G | 0.23 / 0.24 / 0.26 ns | 0.30 / 0.32 / 0.34 ns | 0.36 ns (G = 149) |
| Latest window: 01-class VCM falls below 0.65 / 0.55 / 0.45 VDD | 0.21–0.22 / 0.25–0.26 / 0.29–0.30 ns | **0.27–0.29 / 0.33–0.35 / 0.39–0.41 ns** | 0.36 ns (0.55 VDD) |
| 01-class peak transient \|D\| | 15–48 mV | **15–76 mV** (76 mV for rows 0 / 31) | 17 ps skew model |
| 01-class VCM at the as-built SAE | 6 mV | 31 mV | – |
| \|D\| of the mixed classes at the as-built SAE | ≤ 2.2 mV | ≤ 10 mV | – |
| D of the equal classes at SAE | 1149–1153 mV | 1092–1104 mV | – |
| Post-SAE line movement, equal classes | 130–140 mV | 66–76 mV | – |
| Single-ended margin (existing I+ SAs, minimum) | 370 mV | 351 mV | 359 mV (pre-sense, E3) |
| Storage disturbance, corrected (see below) | 0.106 V | 0.110 V | 0.112 V (E3) |

Figure: `fig/v23a_diff_iplus_32x64.svg`.

### Findings

1. **The reduced-column trajectories are conservative.**
   - The full array reaches the differential guards 0.03–0.05 ns earlier than the §3 prediction.
   - It reaches the single-ended guard 0.02 ns earlier.
   - The latest window agrees within 0.01–0.03 ns.
   - The §3 tables can therefore be used for planning at larger N.

2. **The 01 imbalance grows with the row distance between the operands.**
   - The two WLs of rows 0 and 31 reach their cells at different times (decoder and driver path), so for a while one line falls before the other.
   - The transient D reaches −76 mV.
   - The NOR threshold must clear this transient in addition to the guard. The earliest-window figures above already include it, because they use the min/max envelopes over all 64 columns and all times.

3. **The as-built fixed timing is not usable for the asymmetric pair at 32 rows.**
   - The as-built window (0.82–0.87 ns) lies **after** the 01 common-mode collapse at 0.33–0.35 ns.
   - At the as-built SAE, the 01 lines sit at VCM ≈ 31 mV, where no NMOS-input StrongARM can resolve.
   - The feasible fixed-window interval at SS for 32 rows is:

     | Guard G | Interval |
     |---|---|
     | 75 mV | 0.15–0.33 ns |
     | 100 mV | 0.17–0.33 ns |
     | 149 mV | 0.23–0.33 ns |

   - That holds at VCM ≥ 0.55 VDD. Phase B measures the real VCM limit of the skewed SA.
   - This confirms the §3 conclusion: the window must be **shortened and bounded**, by a fixed short window or by replica termination (Phase F). The SA cannot be swapped in with the existing timing.

4. **The pseudo-reference (OPR / READ) has no latest window at 32 rows either.** BL stays precharged, and B = 0 leaves |D| ≤ 13–16 mV at SAE.

### Disturbance metric

The full-array summary reports a disturbance of 0.756 V at 32 rows (0.107 V at 16 rows). This is a **metric artifact**, not a storage disturbance:
- `macro21`'s per-window metric excludes written cells only inside the write command's own window.
- The write WL pulse deliberately outlasts the scheduled window. It falls 0.55–0.60 ns after the window end at 16 rows and 0.82–0.99 ns at 32 rows.
- At 32 rows the intended cell flip lands at about the window boundary (q crosses at about 4.3–4.4 ns for the WRITE window ending at 4.30 ns). Its tail is therefore counted in the **next** command's window.

Recomputed with the previous command's written row also excluded (`scripts/v22/full22.py`, `wave_check`):
- disturb_max = **0.110 V** (16 rows: 0.106 V);
- every flipped, probed cell is fully written at far-end WL fall, with |q − qb| = 1.075 V.

The writes are therefore complete. The write itself, however, lands later at 32 rows, by about 0.2 ns relative to the window. Write timing at 64 rows needs a check (V2.2 §write).
