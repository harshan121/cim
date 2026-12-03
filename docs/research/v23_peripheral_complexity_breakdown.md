# V2.3 peripheral complexity breakdown (brief §4)

Counts from the flattened netlists (`results/v2.3/audit_devices.json`, produced by `scripts/v23/audit23.py`);
all devices SG13G2 LV, L = 0.13 µm. ΣW is the summed drawn width (a device-size measure, **not** an area estimate —
no layout exists). Per column of 64 rows the cell array is 64 × 6 = 384 T (ΣW 76.8 µm).

## 1. I+ column (`col_i21fb`, 219 T, ΣW 151.5 µm) and B2 column (`col_conv21`, 224 T)

| block | T | ΣW µm | role | fundamental? | note |
|---|---|---|---|---|---|
| precharge | 3 | 1.5 | BL/BLB precharge + equalize | **fundamental** | |
| SA1 + SA2 | 30 | 18.0 | two single-ended StrongARM SAs vs Vref | **fundamental to dual-port single-cycle operand access** (B2: one 15 T SA + OPA 20 T instead) | 0.5–2 µm devices, input pair 1 µm |
| operand mux `amux21` | 22 | 17.1 | operand A = SA1 or RES (OPR) | **organization-specific** — exists only for RES feedback | 2 × AOI22-style 8 T + 3 inverters |
| LUT `lut4` | 32 | 25.2 | any of 16 f(A,B) | organization choice (programmability) | fixed 6-function gates + carry = 46 T vs lut4 + carry21 = 54 T (`col_i21d`) |
| carry `carry21` | 22 | 15.9 | P, G, cout, B-inversion k2/k3 for native SUB | **fundamental for bit-serial add**; the B-inversion part (≈ 8 T) is the native-subtract option | |
| result select `rsel21` | 18 | 14.4 | F or sum (P⊕CAR), kk invert | fundamental (one result mux) | |
| RES dff | 18 | 8.1 | write data / OPR operand / external read | **fundamental** as edge-triggered: captured at CAP, while CAR (and so the sum) changes 2 ticks later in the same command and the SA resets 5 ticks later; the strobes are 0.5 ns pulses, so a transparent latch would still be open | |
| CAR latch | 24 | 12.0 | carry (dff + set NOR + inv) | **fundamental** (read and written by the same command) | |
| TAG dff | 18 | 8.1 | write-enable mask | fundamental under the 0.5 ns strobe contract (a latch would be open when the SA resets) | a latch (12 T) would need a shorter strobe / later SAE release: a new timing contract, not adopted |
| write path `wpath21` | 32 | 31.2 | data mux RES/ext, enable mux xm/TAG, web, 2 × driver | fundamental | largest ΣW: 2 µm PMOS / 1 µm NMOS BL drivers |
| **total I+** | **219** | **151.5** | | | |
| B2 adds | +15 SA, +18 OPA dff, +2 inv; −15 SA2 | | | | B2 = 224 T |

Duplicates / redundancy found:
1. `amux21` (22 T) — only OPR uses it, but every sense command pays its switching energy (7–8 % of the command,
   `amux_fJ` in the cost tables) and its gate level in the SA1 → lut4 / carry21 path (the CAR-in-ADD setup path is
   the smallest timing margin of the macro, 38 ps at SS on the 16 × 64 array).
2. B2 keeps `amux21` (OPR) in addition to its OPA register: the RES / OPA choice duplicates the operand register.
3. Latches instead of flip-flops (−6 T each) were examined and **rejected**: RES is captured at CAP while CAR changes
   2 ticks later in arithmetic commands, and every strobe is a 0.5 ns pulse that outlasts the SA's SAE (the SA resets
   5 ticks after CAP). A transparent latch would capture the changed value; making it safe needs a new strobe
   contract, which is not the simplest reliable option.
4. Precharge equalizer (1 T) and the per-column Vref tap (1 T, `vref_tap`, 2 µm) are small and kept.

Oversized devices: none in the logic (all 0.45–0.9 µm per-gate pairs). The write drivers (2/1 µm) and SA tails (2 µm)
are sized by the V1/V2 write-margin and SA-speed characterization and were not changed here. The row driver
`wldrv2` (4 T, 5.4 µm: wp 3 / wn 1.5 output) is per row, not per column — see `v23_wordline_control_optimization.md`.

## 2. Per-row and shared periphery (64 × 64 I+, from `macro21.build` and `rowctl23`)

| block | count | T | note |
|---|---|---|---|
| row gates (rowsel nand3 → nand4 per port, rowsp*) | per row × 2 ports | `rowctl23` W0 total 3306 T at 64 rows incl. drivers / predecoders / cbuf | row path of the macro |
| WL driver `wldrv2` | per row-half (left/right) | 4 | |
| predecoders pdec2/pdec1 | per port | — | static during precharge |
| control buffers cbuf/cbufi | per control net | 4 / 6 | |

The row-control choice (W0 → W4) changes the per-row count; results are in `v23_wordline_control_optimization.md`.

## 3. Reduced organizations

| column | T | Δ vs I+ | change |
|---|---|---|---|
| A (I+ as built) | 219 | — | |
| **B** (no RES feedback, fused sense→write) | **197** | −22 (−10.0 %) | −amux21; RES / CAR / TAG unchanged |
| C (B + fixed symmetric functions instead of the LUT) | 197 | −22 | −lut4 32 −carry21 22 +i21d logic+carry 46 +B-polarity mux 8 (estimate) |
| B2 as built | 224 | +5 | |
| B2 reduced (no OPR) | 202 | −17 | −amux21 |

Per column including the 64-row cell array: A 603 T, B 581 T (−3.6 %). C gives no device saving over B once native
subtract is kept, and loses 10 of the 16 functions (ANDN, ORN, A, B, …: two commands each, `arch23` andn8/16), so C is
not pursued. Functional consequences of removing OPR are quantified in `v23_local_state_optimization.md`.
