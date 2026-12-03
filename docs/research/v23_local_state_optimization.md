# V2.3 local-state optimization: is RES justified? (brief §5, §6)

Script: `scripts/v23/arch23.py` → `results/v2.3/arch23.json`, `arch23.csv` (functional model, no SPICE).
Every workload is executed on the V2.1 functional model (`cim/v21/machine.py`, 64 lanes = 64 columns) and checked
against Python arithmetic: **160 / 160 workload × organization cases correct**. Time / energy are [A from M]:
per-command values measured on the transistor-level 16 × 64 arrays (`characterization/v21_primitive_costs_{tt,ss}64.csv`,
schematic + estimated parasitics), summed per command stream. They are relative comparisons between organizations
sharing the same measured primitives, not absolute macro figures (64-row control/WL energy differs, see
`v23_final_ppa_comparison.md`).

## 1. Organizations

| org | state | operand A | result write | function set | column T |
|---|---|---|---|---|---|
| **A** (I+ as built) | RES dff (readable, feedback), CAR, TAG dff | SA1 or RES (amux21, OPR) | separate WB command (2.15 ns) | lut4 (16) + native sub | 219 |
| Af (reference) | as A | as A | WB fused into the producer when it directly follows; separate otherwise | as A | 219 |
| **B** (CRAM-style) | RES dff as write-data register only (not an operand), CAR, TAG dff | SA1 only | **fused**: sense → logic → RES → write precharge → write, one command | lut4 + native sub | 197 |
| C (minimal) | as B | SA1 only | fused | fixed AND/OR/XOR/NAND/NOR/XNOR + add/sub (col_i21d gates + 8 T B-polarity) | 197 |
| B2 (conv21 as built) | OPA, RES, CAR, TAG dffs | OPA or RES | separate WB | lut4 + native sub | 224 |

B is what Wang 2020 (JSSC CRAM) and FlexSpIM do: the sum / logic result is written in the same instruction (CRAM via
the CWLD port in the same cycle; FlexSpIM via a write phase after a write-precharge phase, ≥ 4 clock cycles per
operation), with only the carry and a tag/mask as persistent column state. B uses the FlexSpIM-style **staged** form
— the result is captured in RES (rising edge at CAP, as today) and the source wordlines are off from SAE onwards,
before the write precharge starts — because a split-WL 6T column has no separate write port (CRAM's same-cycle
writeback needs the 8T transposable cell's CWLD port). There is no combinational read-modify-write path: the write
drivers see only the RES flip-flop output, which is stable from CAP + clk→q until the next command's CAP.
RES / TAG stay flip-flops: a transparent latch (−6 T each) was examined and rejected, because the 0.5 ns strobe
outlasts both the CAR update (2 ticks after CAP in arithmetic commands, which changes the sum) and the SA reset
(5 ticks after CAP) — see `v23_peripheral_complexity_breakdown.md` §1.

Fused command timing: sense part 3 + 12 + 1 + 26 + 28 + 1 + 1 + 1 + 2 = 75 ticks (decode … CAR strobe; SAE falls at
tick 75 exactly as in today's sense command), then the write part, whose precharge starts at the SAE fall and whose
address / data / mask controls are set in its first tick: 12 + 1 + 1 + 20 + 1 + 4 + 1 = 40 ticks →
115 ticks = 5.75 ns vs 80 + 43 = 123 ticks = 6.15 ns for OP2 + WB (−0.40 ns, −6.5 %: the sense command's 4-tick
SAE-off gap and RESP and the WB decode are not repeated). This is the RTL's existing MOVE sequence (`rtl/cim_ctrl.sv`: sense micro-cycle, GAP,
write micro-cycle) with a function select. Energy is priced as E(producer) + E(WB) (no saving claimed); the
removed amux21's switching energy (7–8 % of a command, `amux_fJ` column) is reported separately as `energy_pJ_lo_*`.

## 2. Results (TT; SS ratios identical within 0.5 %)

`c` = commands; latency ns / energy pJ for the whole kernel on 64 lanes.

| workload | A | Af | B | C | B2 |
|---|---|---|---|---|---|
| and8 / xor8 | 16: 49.2 / 149 | 8: 46.0 / 149 | 8: 46.0 / 149 | 8: 46.0 / 149 | 16: 65.6 / 189 |
| andn8 | 16: 49.2 / 149 | 8: 46.0 / 149 | 8: 46.0 / 149 | **16: 92.0 / 298** | 16: 65.6 / 189 |
| add8 / adds8 | 17: 50.0 / 181 | 9: 46.8 / 181 | 9: 46.8 / 181 | 9: 46.8 / 181 | 17: 66.4 / 209 |
| sub8 | 17: 50.0 / 194 | 9: 46.8 / 194 | 9: 46.8 / 194 | 9: 46.8 / 194 | 17: 66.4 / 219 |
| cmpu8 / cmps8 | 9: 32.8 / 113 | 9: 32.8 / 113 | 9: 32.8 / 113 | 9: 32.8 / 113 | 9: 49.2 / 150 |
| select8 | 34: 106.4 / 245 | 18: 100.0 / 245 | 18: 100.0 / 245 | 18: 100.0 / 245 | 34: 92.9 / 241 |
| max8 / min8 | 45: 138.8 / 368 | 28: 132.0 / 368 | 28: 132.0 / 368 | 28: 132.0 / 368 | 45: 142.5 / 399 |
| acc8x8 | 136: 399.6 / 1444 | 72: 374.0 / 1444 | 72: 374.0 / 1444 | 72: 374.0 / 1444 | 136: 530.8 / 1673 |
| maskadd8 | 18: 54.0 / 157 | 10: 50.8 / 157 | 10: 50.8 / 157 | 10: 50.8 / 157 | 18: 69.6 / 193 |
| **expr8** (a+b)⊕c | 25: 82.0 / 255 | 17: 78.8 / 255 | **17: 92.8 / 329** | 17: 92.8 / 329 | 25: 92.4 / 294 |
| reuse8 s=a+b; s⊕c; s∧c | 49: 148.4 / 481 | 25: 138.8 / 481 | 25: 138.8 / 478 | 25: 138.8 / 478 | 49: 175.2 / 550 |
| mul4 | 56: 146.2 / 415 | 36: 138.2 / 415 | 36: 138.2 / 415 | 36: 138.2 / 415 | 56: 176.0 / 476 |
| mul8 | 176: 489.2 / 1420 | 104: 460.4 / 1420 | 104: 460.4 / 1420 | 104: 460.4 / 1420 | 176: 614.4 / 1684 |
| 16-bit versions | same pattern (×2); expr16: A 163.2 / 510, B 184.8 / 658 | | | | |

Geometric mean over the 32 workloads, relative to A (TT): Af time 0.948, energy 1.000; **B time 0.957, energy 1.016**
(range: time 0.935–1.132, energy 0.995–1.291; the maxima are expr8/16 only); C time 1.000, energy 1.061 (andn
doubles); B2 time 1.244, energy 1.180. With the amux21 energy removed (lower bound) B energy is ≈ 0.93 × A on every
workload except expr (≈ 1.19 ×).

Other metrics (from `arch23.csv`): sensings and array writes are identical for A / Af / B on every workload except
expr (B: +1 write per bit, the spilled intermediate); temporary rows: none extra for B (expr writes e twice; reuse
already keeps s in memory in all organizations); vector length / utilization: all organizations use all 64 lanes
per command (masks gate writes only); register transfers: LOCAL counts identical (CAR/TAG handling unchanged).

## 3. Is RES justified?

RES as a *readable operand register* (OPR, amux21, edge-triggered storage) helps exactly one pattern: a chained
expression whose intermediate is used once and never stored (`expr`: −13 % time, −22 % energy vs B). Everything else
— Boolean, add / sub / compare (signed and unsigned), select, masked update, min / max, accumulation, multiply,
intermediate reuse — is equal or better without it, because (a) every result has to be written to memory anyway in
bit-serial kernels and (b) the fused command removes 0.40 ns per result. Reused intermediates (the common case in
multi-operation code) must be stored either way (`reuse`: B = Af, both better than A).

The cost of keeping RES feedback: amux21 (22 T per column, 10 % of the column periphery, 2 control nets
selr / selrb), its switching energy on **every** sense command (7–8 %, measured `amux_fJ`: the B energy lower bound
above), one extra gate level in the SA1 → lut4 / carry21 path — the path that holds the smallest timing margin of
the macro (CAR-in-ADD setup, 38 ps at SS on the 16 × 64 array, `timing_closure_validation.md` §6) — and the OPR
instruction with its feedback timing case. The fused command is an ISA / controller feature that A can also use
(Af); against Af, B gives up only the expression class (+18 % time there) and gains the amux energy and the shorter
operand path. A gain on one workload class does not justify a permanent energy and timing cost on every command.
**Decision: architecture B — RES is no longer an operand (no OPR, no amux21); it remains the edge-triggered
write-data register of the fused sense→write command; CAR and TAG unchanged; lut4 and native subtract kept.**
C is rejected: no device saving once native subtract is kept, and asymmetric functions (ANDN, ORN, A > B style masks)
double in cost.

External READ in B: sense → RES → response (no write phase); same 4.0 ns as today.
LOCAL RES←CAR becomes "write CAR to row d" (RES ← CAR via rsel, then the write part in the same command): the
RES ← CAR completion (720 ps launch → valid at SS) is then covered inside the command — see the timing contract.

## 4. What B changes in the hardware and the interface

- column: remove amux21 (and the selr / selrb control nets); SA1 drives lut4 / carry21 directly (as SA2 already
  does). Everything else unchanged. 219 → 197 T (`spice/v23/column_v23.spice` col_b23).
- controller: sense commands gain an optional destination (`dest`, `mask`) — RTL MOVE generalized; WB disappears as
  a separate instruction (a READ-to-row is MOVE). OPR disappears.
- verification: the fused command at transistor level (RES hold through write precharge + write, source =
  destination, masked, CAR-to-row) — `v23_final_architecture.md` §verification.
- B2 can take the same reduction (202 T) but keeps its two-command operand load (LOADA + OPB); it remains 1.18–1.24 ×
  A in energy / time on these kernels.
