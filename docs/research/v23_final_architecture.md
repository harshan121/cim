# V2.3 final architecture (frozen) — brief §15

V2.3 is the last architectural stage. This document freezes the 64 × 64 CIM macro in IHP SG13G2: what it is, why,
how it is used from outside, and what is not yet proven. The 64 × 64 full-array regression and layout are V2.4.

## 1. Frozen decisions

| item | frozen choice | rejected alternatives (evidence) |
|---|---|---|
| bitcell | split-WL 6T (`sram6t_split`, wpd 0.30 / wpu 0.15 / wax 0.15 µm, L 0.13) | 6T single-WL B2 (needs LOADA + OPB: 1.18–1.24× energy / time on equal tasks, `v23_local_state_optimization.md`); 8T transposable (CRAM) — not needed for operand access |
| column | **`col_i21`** (V2.1 "I_lut"): precharge, SA1 (BL vs Vref), SA2 (BLB vs Vref), lut4, carry21 (native subtract), rsel21, RES / CAR / TAG flip-flops, wpath21 — **197 T** | I+ `col_i21fb` with amux21 / OPR (219 T); fixed-gate column C (no saving with native subtract); transparent latches (unsafe under 0.5 ns strobes) |
| local state | CAR (carry), TAG (write enable); RES only as the write-data register of a staged command, not an operand | RES feedback (OPR): helps only unreused chained expressions (−13 % time on that class), costs 22 T, 7–8 % energy on every sense command and a gate level in the critical CAR setup path |
| sensing | optimized I+ single-ended: Vref = 0.80 VDD, guard \|μ\| + 3σ + 20 mV (115 / 135 / 154 mV), development window 0.50 ns (64 rows), WL off before SAE | asymmetric differential pair (no window in any bounded configuration; ×1.26 instruction cost even if it worked); hybrid differential read (< 4 % gain) — `v23_sensing_architecture_selection.md` |
| WL control | **W5**: static predecoded row select, 16-row groups gated by the existing top predecoder output, enable applied at the WL driver (`wldrv_g`) | W0 as built (1.05 ns at 64 rows, swallows 400 ps pulses); W1–W3 (fan-out or depth remains); W4 (needs a group decoder) — `v23_wordline_control_optimization.md` |
| timing | tick schedule of `v23_instruction_timing_contract.md` §2 (k_local 16, k_sense 8, t_carq 2, t_wo 12, t_gw 12, t_wsu 2) | extended verification windows (not used) |
| ISA | §2 below (`cim/v23/model.py`) | V2.1 OPR / WB as separate instructions |

## 2. Instruction set (frozen)

| instruction | effect | latency (ticks / ns at 50 ps) |
|---|---|---|
| WRITE d, data, mask | M[d] ← data where enabled | 51 / 2.55 |
| OP a, b, fn, mode=logic, dest=d, mask | M[d] ← F(M[a], M[b]) where enabled — one staged command | 119 / 5.95 |
| OP a, b, mode=add / sub, dest=d, mask | M[d] ← A ⊕ B(⊕1) ⊕ CAR, CAR ← carry | 121 / 6.05 |
| OP a, b, mode=cmp | CAR ← carry of A + ¬B + CAR | 86 / 4.30 |
| OP a, b, fn, mode=tag | TAG ← F(A, B) | 84 / 4.20 |
| OP … without dest (logic / add / sub) | CAR effects only (R discarded) | 84 / 86 |
| READ a, inv, target=out | response data ← M[a] (⊕ inv) | 84 / 4.20 |
| READ a, inv, target=tag | TAG ← M[a] (⊕ inv) | 84 / 4.20 |
| READ a, inv, target=d, mask (MOVE) | M[d] ← M[a] (⊕ inv) where enabled | 119 / 5.95 |
| LOCAL CAR / TAG ← 0 / 1 / CAR | | 31 / 1.55 |
| STORE_CAR d, mask | M[d] ← CAR where enabled | 65 / 3.25 |
| RESET | CAR, TAG ← 0 | 31 |

fn: any 4-bit truth table (16 functions). Masks: ALL, command mask, TAG; they gate memory writes only. a ≠ b for OP
(one access reads one row per port). Destination may equal a source (staged: sensing completes before the write
precharge). Kernels (bit-serial, LSB first, 64 lanes): add / sub W + 1 commands, compare W + 1, logic W,
select 2W + 2, max / min 3W + 4, 8 × 8 multiply 104 (`cim/v23/model.py`, `scripts/v23/arch23.py` org B).

## 3. External interface (independent of the SA topology)

| signal | width | meaning |
|---|---|---|
| cmd_valid / cmd_ready | 1 / 1 | command handshake; ready only when idle (one command in flight, as `rtl/cim_ctrl.sv`) |
| cmd_id | 8 | operation id, returned with the response |
| cmd_op | 4 | NOP, WRITE, OP, READ, LOCAL, STORE_CAR, RESET |
| cmd_fn / cmd_mode | 4 / 3 | truth table; logic, add, sub, cmp, tag |
| cmd_a, cmd_b | 6 + 6 | operand rows (port A, port B) |
| cmd_dest_en, cmd_d | 1 + 6 | destination row (OP / READ), write row (WRITE / STORE_CAR) |
| cmd_target | 2 | READ: out / tag / row |
| cmd_inv | 1 | READ polarity |
| cmd_data | 64 | WRITE data |
| cmd_mask_src, cmd_mask | 2 + 64 | ALL / CMD / TAG; command mask |
| rsp_valid / rsp_ready | 1 / 1 | response handshake; exactly one response per command |
| rsp_id, rsp_status, rsp_data | 8, 3, 64 | id, OK / OPCODE / ADDR / SAME_ROW / MASK / MODE / DATA; READ-out data |
| busy, error (sticky) | 1, 1 | as V2 RTL |
| rst | 1 | synchronous; clears CAR and TAG (memory kept) |

Local-state semantics visible outside: CAR and TAG persist between commands and are changed only by OP (add / sub /
cmp / tag), READ → tag, LOCAL and RESET; RES is not visible. A command with an error changes no state. Nothing in
the interface names a sense amplifier, a reference or a window: those are inside the latency table.

## 4. Technology-independent model and parameterized specification

- functional model: `cim/v23/model.py` (`Macro.execute(Cmd) → Rsp`), self-test `python3 -m cim.v23.model`
  (add, sub, compare, ANDN, select, max, multiply, in-place accumulate, error cases: all pass);
- latency: `LATENCY_TICKS` per command class (§2), tick as a parameter (50 ps in SG13G2 at all corners);
- energy: per command class from `results/v2.3/ppa23.json` (64 × 64 [A from M], TT; schematic level, data dependent):

| command class | energy (pJ) | latency (ticks) |
|---|---|---|
| WRITE | 3.5 | 51 |
| OP logic → row | 19.7 | 119 |
| OP add / sub → row | 20.7 / 22.6 | 121 |
| OP cmp | 17.0 | 86 |
| READ → out / TAG | 12.7 / 13.1 | 84 |
| READ → row | 19.0 | 119 |
| STORE_CAR | 12.8 | 65 |
| LOCAL | 0.6–5.4 | 31 |

  Workload level (32 equivalent tasks, geomean): energy 0.94× / time 0.91× of I+ with the same optimizations (A1),
  0.85× / 0.67× of B2 with the same optimizations (B1); peripheral devices 14 932 T (0.91× A1, 0.96× B1)
  (`v23_final_ppa_comparison.md`).

## 5. B2 comparison

B2 (conventional single-port 6T, one differential SA) with the same optimizations (W5, contract) is B1 in
`v23_final_ppa_comparison.md`. Its per-access sensing is faster (differential, 0.30 ns window) but every
two-operand step needs LOADA + OPB, and its window advantage is mostly lost to the WL-off wait. On equal tasks the
frozen architecture uses 0.85× the energy and 0.67× the time of B1, and B1 wins only select (−14 % energy).

## 6. Verification status

| item | status | evidence |
|---|---|---|
| frozen column + W5 + frozen schedule, 64 rows × 4 columns + 60 virtual WL columns, 26-command program (every command class, fused pairs back to back, operands at rows 0 / 63) | **PASS at SS / TT / FF**: 0 strict failures; margin 205 / 267 / 282 mV vs G 115 / 135 / 154 mV; WL off at every SAE and precharge | `v23_instruction_timing_contract.md` §3 [Sch] |
| W5 row control at 64 rows (decoder → WL, pulse pass, skew) | t_on / t_off 509 / 531 ps (SS), passes 250 ps pulses, 0.4 ps row skew | `v23_wordline_control_optimization.md` [Sch] |
| LOCAL / sense completion (k 16 / 8) with the 64-column control tree | 0 failures at SS / FF on 16 × 64 arrays | `contract21_i21fb_{ss,ff}_l16_s8.json` [Sch] |
| sense-amplifier offset | σ 30.7 / 37.2 / 43.9 mV, 100-sample MC per corner; no yield claim | `sa23_mc.json` [MC] |
| functional model and ISA kernels | self-test passes; 192 / 192 workload results correct (arch23) | `cim/v23/model.py`, `results/v2.3/arch23.json` |
| 64 × 64 full array, layout, extracted parasitics | **not done (V2.4)** | §7 |

## 7. Limitations (carried to V2.4)

- No layout, no extracted parasitics: wire / coupling values are estimates (`parasitics.json`); E1 (V2.2) showed
  foundry shielding has no effect, minimum pitch fails both columns.
- No 64 × 64 full-array run: 64-row loading is verified on 64 × 4 + 60 virtual WL columns; the 64-column control
  tree items (RES ← CAR completion, CAR-in-ADD setup) come from the 16 × 64 arrays (k 16 / 8 at SS / FF), and
  t_carq = 2 is confirmed on the reduced circuit only.
- Guard: σ from 100-sample MC per corner (±7 %); the 20 mV Vref-error allowance is assumed, not measured. No yield
  claim.
- The fused command and W5 are verified at transistor level on the reduced circuit only; the V2 RTL controller has
  not been updated to the V2.3 ISA (MOVE already has the staged sense → write sequence).
- Energy numbers are schematic-level; PPA ratios are the meaningful quantity.
