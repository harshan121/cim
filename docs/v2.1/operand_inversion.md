# V2.1 native operand inversion and carry-only execution

## Mechanism

Carry (`carry21`, 22 T):

    COUT = G + P·CAR,   G = k3·A·B + k2·A·¬B,   P = F

| Mode | Table T (P) | k3 | k2 | RES strobe | CAR strobe |
|---|---|---|---|---|---|
| ADD (A + B + CAR) | XOR | 1 | 0 | yes (R = F ⊕ CAR) | yes |
| SUB (A + ¬B + CAR) | XNOR (= A ⊕ ¬B) | 0 | 1 | yes | yes |
| CMP (carry only, A + B) | XOR | 1 | 0 | **no** | yes |
| CMPSUB (carry only, A + ¬B) | XNOR | 0 | 1 | **no** | yes |

No temporary complemented row is needed; the minterm A·¬B is already available from the dual-rail SA outputs.

**CAR initialization:**
- subtraction and ≥-comparison: CAR ← 1 (local, 0.75 ns);
- addition: CAR ← 0.

## Command counts (verified: `tests/test_v21_isa.py::test_command_counts`)

| Kernel (8-bit) | V2 / I_ref | V2.1 native | Reduction |
|---|---|---|---|
| add | 1 + 2W = 17 | 17 | – |
| subtract | 1 + 4W = **33** (NOT, WB tmp, ADD, WB) | 1 + 2W = **17** | −48 % |
| compare ≥, unsigned, into CAR | 1 + 3W = **25** | 1 + W = **9** | −64 % |
| compare ≥, signed | 1 + 3W + … = 25 | **9**: the MSB step swaps the rows (b on BL, a on BLB), computing b_msb + ¬a_msb (offset-binary order) | −64 % |
| temporary rows | 1 | 0 | – |

## Correctness

Exhaustively tested at 1–3 bits for every architecture: `tests/test_v21_isa.py::test_add_sub_cmp_exhaustive_small` covers every signed and unsigned operand pair of add / sub / compare. Randomized tests run at 8 and 16 bits.

Borrow semantics: CAR = 1 means no borrow (a ≥ b unsigned). Differing widths and masking are covered: the masked writeback uses TAG, the same as add.

**Transistor level:** SUB and CMPSUB run in every V2.1 screen (`scripts/v21/screen21.py`) and in the instantiated arrays (`scale21.py`), with 0 mismatches.

Measured energy (TT, 16 × 4):

| Architecture | SUB | CMPSUB | ADD |
|---|---|---|---|
| I_lut | 1248 fJ | 1129 fJ | 1074 fJ |
| I+ | 1313 fJ | 1173 fJ | 1137 fJ |

CMPSUB saves the RES flip-flop clock compared with SUB.
