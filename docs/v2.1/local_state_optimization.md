# V2.1 local state transfers

## 1. Before (I_ref, the validated controller)

| Operation | Mechanism | Ticks | Precharge | Wordline | SAE |
|---|---|---|---|---|---|
| CARRY_SET 0 | latch cycle: carry-clear gate, LSET t_sa (28) + strobe | 33 | – | – | – |
| CARRY_SET 1 | sense0: precharge, SAE with no wordline (virtual operands (1, 1)), cout = 1 | 80 | yes | – | yes |
| CARRY_GET (RES ← CAR) | sense0, select SUM | 80 | yes | – | yes |
| TAG_SET CARRY | sense0, select SUM, TAG strobe | 80 | yes | – | yes |
| TAG_SET ZERO / ONE, RESET | latch cycle, SA idle (0, 0), select AND / OR | 33 | – | – | – |

## 2. V2.1 mechanism (I_lut, I_direct, I+, B2)

With the SAs in reset, every operand rail is 0. Therefore:
- the truth table gives F = 0 for any configuration;
- G = 0, so COUT = 0;
- the result select gives R = F ⊕ c = c, where c = arith ? CAR : K.

Local operations therefore need **only the control levels and one strobe**:

| Operation | Controls | Strobe |
|---|---|---|
| CAR ← 0 | – (COUT = 0) | ck_car |
| CAR ← 1 | cset = 1 (CAR_d = COUT + cset; 6 T, replacing the 6 T carry-clear) | ck_car |
| RES ← CAR | arith = 1 | ck_res |
| TAG ← CAR | arith = 1 | ck_tag |
| RES ← 0 / 1 | arith = 0, K = 0 / 1 | ck_res |
| TAG ← 0 / 1 | arith = 0, K = 0 / 1 | ck_tag |
| RES ← NOT CAR, TAG ← RES, RES ← NOT RES | **not provided** | – |

**Why those three are not provided:**
- **RES ← NOT CAR** would need an inverting select on CAR (one more AOI input). It has no use in the kernels.
- **TAG ← RES and RES ← NOT RES** (I+) are executed as RES-feedback commands with a truth table on RES. That is a sense command (B = any row, T independent of B), so it is not free. A direct RES → TAG path (one more mux input on TAG) was not added, because no kernel in the benchmark set needs it more than once per vector.

**Timing:** 3 accept / decode + t_lset 10 + strobe 1 + response 1 = **15 ticks = 0.75 ns**.
- At t_lset = 8 the RES setup slack at SS 1.08 V −40 °C was 121 ps; I_direct's RES ← CAR was only 51 ps.
- t_lset = 10 adds 100 ps.
- The control change reaches the column through the control buffers (about 150–200 ps at SS), then the AOI22 / XNOR (about 150 ps), then the flip-flop setup (≤ 172 ps).

**Energy** (TT, 16 × 4 macro, 64-column wordline; `characterization/v21_screen_costs_tt.csv`; fJ per command):

| Operation | I_ref | I_lut | I+ | B2 |
|---|---|---|---|---|
| CAR ← 0 | 232 (1.65 ns) | 135 (0.45 ns at t_lset 4) | 131 | 114 |
| CAR ← 1 | 992 (4.0 ns) | 344 | 388 | 340 |
| RES ← CAR | 1131 (4.0 ns) | 307 | 349 | 302 |
| TAG ← CAR | 1031 (4.0 ns) | 97 | 118 | 118 |
| RES ← 0 | 202 (1.65 ns) | 131 | 131 | 131 |
| TAG ← 1 | 174 (1.65 ns) | 147 | 147 | 103 |

Local transfers are **3–10× cheaper and 2.2–5.3× faster**. The cost of the selection logic is 18 T (`rsel21`) per column; it replaces the function-select path that I_ref also needs for these operations.

**Kernel impact.**
- The carry-out store in multiplication (I_ref: sense0, 80 ticks) becomes a 15-tick local transfer.
- CAR initialization of every add / sub / compare: 33 or 80 ticks become 15.

**Retention and masking.** Local commands strobe only their destination flip-flop. Memory is untouched (no wordline). Masks gate memory writes only, so they do not apply. Correctness was checked after every command in every screen (0 mismatches at TT, SS 1.08 V −40 °C and FF 1.32 V 125 °C) and in the instantiated arrays (`scalability.md`).
