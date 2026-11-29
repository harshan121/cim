# V2.1 functional corrections: operand aliasing and repeated operands

## 1. The bug

In `cim/v2/kernels.py`, `add()` did the following:

```python
ra, rb = a.bit(k, L.Z0), b.bit(k, L.Z1)
if ra == rb:                       # both zero-extended
    ra, rb = L.Z0, L.Z1
```

Zero extension already returns **different** constant rows for the two operands (`Z0` for a, `Z1` for b). That is why the layout reserves two zero rows. So `ra == rb` never arises from zero extension alone.

It arises only in two situations:
1. **Both operands extended through the same constant zero row.** For example, shift views filled with `L.Z0`. Substituting `Z0, Z1` is correct here.
2. **A genuine repeated operand.** For example A + A, the same field passed twice, or a shared sign-extension row. Substituting the zero rows silently computes **0 + 0**.

Reproduction before the fix (`results/v2.1/regression/aliasing_bug_demo.txt`):

```
K.add(a, a): a = [1, 2, 3, 5, 7, 9, 12, 15]
  expected 2a = [2, 4, 6, 10, 14, 18, 24, 30]
  computed    = [0, 0, 0, 0, 0, 0, 0, 0]
K.logic('XOR', a, a): ValueError: LOGIC: source rows must be distinct
```

**No existing kernel or test triggered case 2.** The multiply, accumulate, compare and shift kernels always pass distinct fields. The existing results (Python, RTL, SPICE) are therefore unaffected; the bug affected only user code passing a repeated operand.

## 2. The fix

| Kernel | Change |
|---|---|
| `add` | New helper `_two_rows`. A shared constant zero row gives `Z0, Z1`, as before. A genuine repeated row is copied into a caller-supplied scratch row with `MOVE` (COPY + WRITEBACK, which does not touch CAR), then added. Without `tmp=` this is a **ValueError**, never a silent substitution. `add` gains an optional `tmp` argument. |
| `logic` | A repeated operand row is executed as its exact single-input equivalent: AND / OR → COPY; NAND / NOR → NOT; XOR → BROADCAST 0; XNOR → BROADCAST 1. With BROADCAST no sense command is spent; RES is not updated for that bit, and RES is not part of `logic`'s contract. |
| `sub`, `compare_ge` | New `_check_tmp`: a scratch row that is also an operand row raises an error. It would otherwise be overwritten: in `sub(a, b = Field((t,)), d, t)`, b was destroyed. |

**Cost of the fix.**
- A + A costs one extra MOVE (2 commands) per bit, using the current ISA. A doubling kernel (a shift view) is cheaper and remains available through `Field.shl_view`.
- No other command sequence changes. The command counts of all existing kernels are identical, and `make test` reproduces the old results.

## 3. Tests (`tests/test_v21_aliasing.py`, 13 tests; run by `make test`)

| Test | What it checks |
|---|---|
| ISA restriction | LOGIC / ADD_BIT / TAG_SET with a == b raise |
| A + A, signed and unsigned, widths 1 / 4 / 8 | result width + 1 |
| A + A without `tmp` | raises (no wrong result) |
| A − A, widths 1 / 4 / 8, signed / unsigned | 0 with CAR = 1 (no borrow) |
| A op A | AND, OR, NAND, NOR, XOR, XNOR |
| Shared zero-extension rows | shift views filled with the same `Z0` |
| Shared sign-extension rows | 3-bit signed A + A into 6 bits |
| Different operand widths, overflow | carry-out |
| Carry propagation | 255 + 1 |
| Source / destination aliasing | `a ← a + b`, `b ← a ^ b` in place |
| Masked arithmetic with aliasing | TAG-predicated A + A |
| Intermediate-row aliasing | `tmp` used as an operand raises |
| Randomized mixed aliasing | 30 trials, signed / unsigned, widths 1–8 |

**Regression:** `make test` 76/76 (63 existing + 13 new); `make test-rtl` 10/10.

## 4. Levels of restriction

| Level | Restriction | Status |
|---|---|---|
| **ISA** (`cim/v2/machine.py:validate`, RTL `cim_ctrl.sv` error path) | two-source LOGIC / ADD_BIT / TAG_SET reject a == b | **kept** (see §5) |
| **Software kernels** | must produce correct results with repeated operands | **fixed** (§2) |
| **Physical circuit** | can one row be both operands? | analysed below; not yet electrically verified |

## 5. Can the circuits access the same row as both operands?

**Architecture I.** `LOGIC(fn, a, a)` would drive `wl<a>` (left device → BL = q) and `wlr<a>` (right device → BLB = q̄) of the same cell. That is electrically identical to the validated single-row READ, which turns on both wordlines of a row through `aen·both`. With `pair` = 1:

| Signal | Value |
|---|---|
| sa1o | A |
| sa2o | ¬A |
| s_and = sa1o · NAND(1, sa2o) | A · A = A |
| s_nor = sa2o · NAND(1, sa1o) | ¬A · ¬A = ¬A |

These are exactly the two-operand values for (A, A). Then:
- x = NOR(A, ¬A) = 0 = A ⊕ A;
- sum = CAR;
- cout = A, which is correct for A + A + CAR.

**Architecture A.** One row driven alone gives (s_and, s_nor) = (A, ¬A): the same values, through a single-row access.

**Conclusion.** The restriction is **not physically necessary** in either architecture, provided the controller issues a single-row access when a == b. That needs:
1. a controller change: the RTL rejects a == b, and it would have to map the command to the single-row micro-cycle with the correct `pair` value per architecture;
2. a transistor-level check of the I case with `pair` = 1 on a single row. The conversion has only been simulated with `pair` = 0 for single-row reads.

Until then the ISA restriction stays, and repeated operands are handled in software (§2).
