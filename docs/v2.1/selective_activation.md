# V2.1 selective activation

## 1. Implemented and measured

| Mechanism | How | Measured effect (TT, 16 × 4, 64-column wordline) |
|---|---|---|
| **Independent SA enables** (I candidates: sae1, sae2) | separate global lines; feedback (OPR) and single-operand reads fire SA2 only | – |
| **Single-operand READ** (I+, `read_single`) | READ executed as A = RES, B = row (right wordline only, SA2 only), T = B / ¬B. Same architectural semantics. | READ **1178 → 917 fJ (−22 %)**: sense 170 → 97, wordline 193 → 110, row gates 145 → 52 fJ (`scr_i21fb_tt_1.2_27` against `scr_i21fb_tt_1.2_27_tuned`) |
| **Operation-dependent strobes** | RES only for RES-writing modes; TAG only in tag mode; CAR only in arithmetic / compare modes; carry-only modes skip RES | CMPSUB 1173 fJ against SUB 1313 fJ (I+) |
| **No logic switching outside sensing** (dual-rail datapath) | SA outputs stay at 0 unless the SAs fire, so the truth table, carry and result select do not toggle during writes, writebacks or local transfers. In I_ref, the conversion and the full adder switch on every command, because SA reset drives (0, 0) through them. | WB column part 94 fJ (I+) against 105 fJ (I_ref); a local transfer is 131–388 fJ in total |
| **Local transfers without precharge / wordline / SA** | `local_state_optimization.md` | 3–10× lower energy |

## 2. Investigated, not implemented

| Mechanism | Finding |
|---|---|
| Single-SA reads on B2 | already inherent (one differential SA) |
| Precharging only the used bitline | Feedback / single-operand accesses discharge only BLB. Precharge restores only the discharged line, so the energy is already proportional to the swing; skipping BL precharge would save only the equalizer and gate energy (about 3 fJ per column per command). Not worth a second pchb line. |
| Column-group gating (inactive lanes) | Would need per-group SAE / strobe enables (one AND per group-line pair at the local buffers: about 20 local gates per 16-column group). Every column consumes its column-dependent energy on every command, so energy per useful lane grows as 1 / utilization (V2 audit). With group gating, about 85–90 % of the column part of an idle group would be saved (cells / precharge still swing with the wordline, unless the wordline is also segmented). **Not implemented**; the benefit is estimated in `benchmark_results.md` (utilization study, analytical). |
| Power gating | Not considered: leakage is < 1 µW per 16 × 4 macro at TT (V2 audit). |

All additional control in §1 consists of signals already present (sae1 / sae2 split, sequencer choices) or included in the column counts (`rsel21`, `carry_latch21`). The energy of every buffer is included in the "control" component of the measurements.
