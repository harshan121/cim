# V2.1 conventional SRAM baseline (transistor level)

The V2 audit's B6 / B6-lean baselines were analytical. V2.1 replaces them with an **implemented and simulated** conventional design, B2, run in the same harness, the same technology and the same conditions as the CIM candidates.

## 1. B2: single-port 6T SRAM with per-column logic (`col_conv21`)

| Part | Implementation | Size |
|---|---|---|
| Bitcells | conventional `sram6t`: one wordline per row, the same devices as I (PD 0.30, PU 0.15, AX 0.15 µm) | 6 T |
| Wordline drivers | `wldrv2` (4 T), the same as the selected I | 1 per row |
| Row decoding | the same 2-bit predecoders; **single-port** row gates (`rowsp2/3`: NAND3/4 + INV, 8–10 T) | – |
| Precharge | `precharge`, the same as I | 3 T |
| Sensing | **one differential StrongARM per column** (BL vs BLB; no Vref) | 15 T |
| Operand retention | **OPA**: a master-slave flip-flop + inverter capturing the sensed value at ck_opa. A physically necessary register, not removed. | 20 T |
| Operand select | the same RES-feedback mux as I+ (A = OPA or RES); RES reuse is allowed for the conventional design too | 22 T |
| Logic | the **same** truth table (32 T), carry with native inversion (22 T), result select (18 T) as I_lut / I+ | 72 T |
| Result / carry / tag | the same flip-flops | 60 T |
| Write path | the same lean masked write path | 32 T |
| **Column total** | | **224 T**, 149 µm gate width |

**Sequence of a two-memory-operand operation:**
1. **LOADA a**: precharge, wordline a, SAE, OPA ← q(a).
2. **OPB b**: precharge, wordline b, SAE; F(OPA, q(b)) → RES / CAR / TAG.
3. **WB d**: write back RES.

**Single-operand operations:**
- READ: one sense, RES ← B;
- feedback (OPR): A = RES, one sense;
- local transfers: identical to I.

## 2. Timing: each design at its own minimum validated timing

B2's differential sensing develops about 2× the signal of single-ended sensing against Vref, and it needs no Vref margin. It therefore gets its own development time.

**t_dev sweep at SS 1.08 V −40 °C** (16 × 4 macro, 64-column wordline, `results/v2.1/evidence/scr_conv21_ss_1.08_-40_tdev*`):

| t_dev | Minimum BL − BLB at SAE | Functional |
|---|---|---|
| 10 | 46 mV (< 149 mV guard: **rejected**) | 0 mismatches |
| **14** | **552 mV** | 0 |
| 18 | 1015 mV | 0 |
| 26 | 1139 mV | 0 |

**Selected for B2:**
- t_dev = 14;
- t_sa = 25: the sense → logic path has 411 ps of slack at t_sa 28 at SS;
- LOADA t_sa = 16: LOADA only captures the SA output into OPA. Its OPA setup is measured by `opa_setup_slack_ps`.

**Command lengths:**

| Command | B2 | I+ |
|---|---|---|
| Sense (OPB / READ / OPR) | 3 + 12 + 1 + 14 + 25 + 1 + 4 + 4 + 1 = **65 ticks (3.25 ns)** | 80 ticks (4.0 ns) |
| LOADA | 3 + 12 + 1 + 14 + 16 + 10 = **56 ticks (2.8 ns)** | – |
| Two-memory-operand operation | LOADA + OPB = **6.05 ns** | **4.0 ns** |

The I+ timing cannot be shortened in the same way: its single-ended margin and the feedback-mux path set t_dev 26 / t_sa 28 (`datapath_candidates.md` §5).

The tuned settings are validated at TT, SS 1.08 V −40 / 125 °C, FS / SF 1.08 V −40 °C and FF 1.32 V 125 °C (`verification_results.md`).

## 3. B1 and B3 (analytical, from measured parts)

| Baseline | Organization | Cost basis |
|---|---|---|
| **B1** | word-oriented SRAM (the same array) with a shared bit-parallel W-bit ALU | 2 row reads + 1 row write of the B2 array (measured) per 64-bit row of W-bit words, + the measured registered ALU energy (`results/v2/audit/conv_energy.json`), 3.6 ns per ALU cycle. **Not a simulated circuit.** |
| **B3** | two B2 banks, operands read in parallel | 2 × measured B2 READ energy, one access time. **Not simulated.** |

Both are labelled "analytical from measured parts" wherever they appear.

## 4. Word-oriented versus bit-plane data

B2 (like I) computes bit-serially on bit-planes. Word-oriented data needs transposition; B1 works on words natively. Both scenarios are reported (`benchmark_methodology.md` §3).
