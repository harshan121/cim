# Architecture trade-off study: I+ versus B2, control alternatives, column simplification

## Labels

| Label | Meaning |
|---|---|
| [M-arr] | full array |
| [M-red] | reduced circuit |
| [M-char] | primitive characterization |
| [A] | analytical from measured parts |
| [E] | estimate |
| [H] | unverified hypothesis |
| [P] | literature, primary text |

**Status:** §3 is complete. §4 (the 64-column I+ versus B2 numbers) is filled from the measured 64-column cost tables when the B2 16 × 64 TT run has finished. Until then the 4-column table gives a **debug-only** comparison, marked as such.

## 1. Control alternatives G0–G7 (cause-ranked, cheapest first)

| Alternative | Addresses | Evidence | Benefit at 64 columns | Benefit at 256 columns | Cost | Decision |
|---|---|---|---|---|---|---|
| **G0-contract**: existing circuit, explicit completion contract | completion (cause 1) | [M-red] dependency test: no architectural failures; post-strobe sweep queued | removes the violation; latency cost depends on the contract model (§2) | same, until dependency slack < 0 (≈ 512 columns, SS) [A] | none in area | **adopt** |
| G1: LE-sized global driver | width-dependent fan-out (cause 4) | [A] model; `le_g16` reduced run queued | ≈ 3 ps (not needed) | −115 ps (542 → 427) [A] | 2 inverters, final NMOS 6 µm | adopt for ≥ 128 columns |
| G2: group size 8 / 32 / 64 | local fan-out | [A] model (reduced runs queued) | 8: −4 ps; 32: +74 ps; 64: +264 ps | 8: +130; 32: +6; 64: +151 ps | – | keep G = 16 |
| G2+: extra hierarchy level | global fan-out | [A] | 0 | −27 ps (less than G1) | 1 buffer per 4 groups | not needed if G1 |
| G3: local pulse generation | pulse integrity, distribution of narrow pulses | pulse integrity is not limiting (520 → 511 ps, min width ≈ 290 ps at SS) [M] | none expected: adds NAND + delay chain per group (`regen_g16` queued) | – | ≈ 20 T per group | reject unless the measurement contradicts |
| G4: replica-assisted timing | PVT tracking of completion | completion = buffers + flip-flop; a replica built from the same buffer and `dff` type tracks it by construction [A]; a replica bitline does not [Ab: Amrutur 1998 addresses sensing] | allows SS-tracked completion instead of worst-case fixed | same | 1 replica path per macro | defer (fixed contract sufficient) |
| G5: banked subarrays (e.g. 4 × 64 instead of 1 × 256) | width-dependent delay; wordline / bitline length | Wang et al. JSSC 2020: 4 arrays × 128 × 256 per bank, controller in the middle, logic shared between two arrays [P] | – | 64-column arrays keep the 64-column timing (297 ps) instead of 542 ps; controller broadcast adds one buffered stage | per-array decoders / drivers; peripherals unchanged per column | preferred over a monolithic 256-wide array if extracted wires are pessimistic (§4 of the scaling model) |
| G6: simplified column | area / energy | §3 | – | – | – | see §3 |
| G7: hybrid (G5 + G1 + contract) | all | – | – | – | – | **recommended scaling path** |

## 2. Execution contracts

Applied identically to I+ and B2. The local-transfer path is device-identical in both: the same `rsel21`, `dff`, `carry_latch21`, `wpath21`, `amux21` and control tree [code].

| Model | Definition | Throughput impact | Hardware |
|---|---|---|---|
| M1: existing | nominal windows; results complete up to 0.66 ns after the window [M-red] | – | – |
| M2: fixed completion-in-window | each command extended until its result is valid inside its window: local + k_l ticks, sense + k_s, writeback + k_w (SS, 64 columns: k_l ≈ 13, k_s ≈ 6 [M-red]) | local transfers 0.75 → ≈ 1.4 ns; sense commands +0.3 ns | none |
| M3: dependency-aware issue | next command issues at the M1 rate; a consumer waits only if its producer is not valid at the consumer's use time. Measured dependency slack ≥ 0.7 ns at SS / 64 columns, so **no stalls occur in any tested sequence** | = M1 | a per-command completion table in the controller (static, per PVT class) |

**Measured / derived throughput cost** (42 workloads, command counts from the functional model; latency against M1):

| Contract | I+ (geomean / worst) | B2 (geomean / worst) |
|---|---|---|
| +4 ticks per local transfer: meets the present completion criterion at SS / 64 columns [M-red] | +0.8 % / +4.5 % | +0.5 % / +2.4 % |
| Strict in-window completion: +13 local, +6 sense | +8.3 % / +21 % | +7.9 % / +15 % |
| M3 (dependency-aware) | 0 % | 0 % |

The I+ / B2 ratios are unchanged under every contract (both pay identically).

**Recommendation [A]: M3**, formally specified as per-command "valid-by" times (a static table), with the worst-case column and a guard band. It keeps M1 throughput and gives the architecture a defined completion contract.
- M2 is the fallback if the controller cannot track dependencies. Its cost is up to +13 ticks per local transfer.
- The queued `t_lpost` sweeps verify that extra post-strobe ticks change only completion, not correctness. That is the property M2 relies on.

## 3. Can the computational column be simplified?

I+ column = 219 T [M]: precharge 3, 2 × SA 30, `amux21` 22, `lut4` 32, `carry21` 22, `rsel21` 18, RES / TAG `dff` 18 + 18, CAR `carry_latch21` 24, `wpath21` 32.

| Idea | Benefit | Cost / risk | Evidence | Decision |
|---|---|---|---|---|
| Remove the RES feedback mux (`amux21`, −22 T, −10 %) | area −10 % | chained workloads double in commands: `chain_long` 12 → 22, parity16 16 → 30, energy ×2 [M, 4-column table] | measured | **keep** |
| Fuse compute + writeback into one command | fewer commands | the read discharges the bitlines, so the write still needs precharge: saves only decode / response ≈ 4 of 123 ticks (≈ 3 %) [A] | analytical | reject |
| Skip precharge before writes (WB, WRITE) | −12 ticks per write ≈ −0.6 ns; add8: −4.8 ns of 49.7 ns (≈ −10 %) [A] | writeability from a non-precharged bitline (strong drivers, should hold); disturbance on half-selected cells unchanged (wordline off) | **untested** [H] | candidate: 16 × 4 array screening needed (cells required) |
| Upsize the register output stage (`dff_q2`) | RES clk → valid −70 ps at SS (430 → 360) [M] | setup +10 ps, hold +19 ps, energy +1.5 fJ / capture, width +0.9 µm; clock-pin C unchanged (output stage only) | measured | see `register_architecture_study.md` |
| Share one column unit between 2 bitline pairs (column mux) | bits per area ≈ ×1.8 (periphery ≈ 90 % of area at 16 rows) [E] | half the parallel lanes per array; mux on BL / BLB (sensing margin) | estimate | candidate for the density-oriented variant (layout first) |
| More rows per column unit | bits per area (cells 10 % → 40 % of area at 128 rows) [E] | I+ single-ended: 128 rows marginal at SS [M, V2]; B2 differential: row study queued | partly measured | decisive for density; see §4 |
| Merge `rsel21` into an 8-entry LUT | −~8 T | more select lines (control loading) | [A] | reject (marginal) |
| CAR as a direct writeback source (store-carry fusion: one AOI input more in `wpath21`) | saves `LOCAL RES ← CAR` before storing a final carry (1 local transfer per add / multiply partial) | +2–4 T | [A] | small; candidate after the contract is fixed |

## 4. I+ versus B2 (quantitative)

**Pending:** the B2 16 × 64 TT array run. The pipeline is ready: `anal21` (measured 64-column cost table) → `bench21` (42 workloads × 3 architectures, each checked by the functional model) → `tradeoff21` (three contracts, area range).

**Debug-only preview** (16 × 4 macro costs, TT; not used for conclusions), I+ / B2 geometric means over 42 workloads:

| Metric | Geometric mean | Range |
|---|---|---|
| Energy | 0.88 | 0.75–1.14 |
| Latency | 0.62 | 0.50–0.94 |
| EDP | 0.55 | 0.38–0.93 |

The same ratios hold under the fixed-completion contract (0.62 / 0.55), because both pay it equally.

**Structural (not in the per-command costs):**
- Periphery is ≈ 90 % of the area at 16 rows for both architectures [E]. Density is decided by rows per column unit:
  - I+ single-ended sensing: 64 rows with margin, 128 marginal at SS [M, V2];
  - B2: differential, about 2× signal per row (row study queued) [H].
- If B2 supports 2× the rows, its storage density is about 1.6–1.8× that of I+ at equal periphery. Throughput per area of the two then depends on whether the workload is compute-bound (I+ advantage per command) or capacity-bound (B2 advantage) [E].
