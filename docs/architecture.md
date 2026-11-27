# V0 architecture

A single abstract digital CIM bank. The model is functional and bit-accurate. It is not cycle-accurate and assumes no transistor topology.

## Block diagram

```
              WRITE (host data, optional mask)
                       │
   ┌───────────────────▼───────────────────────────────┐
   │  Memory array  R rows × C columns, 1-bit cells     │  cim/array.py
   │  row = bit plane, column = numeric lane            │
   │  WL0 ─ ■ ■ ■ ■ ... ■                               │
   │  WL1 ─ ■ ■ ■ ■ ... ■   ≤ max_sources WLs sensed    │
   │  ...                   together (default 2)        │
   └──┬─────┬─────┬──────────────┬─────────▲───────────┘
      │BL/BLB (one pair per column)        │ local writeback
   ┌──▼─────▼─────▼──────────────▼──┐      │ (WRITE_RESULT /
   │  Bitline sensing  (abstract)    │      │  MASKED_WRITE_RESULT)
   │  s_and = AND(sel), s_nor = NOR  │ cim/bitline.py
   └──┬─────┬─────┬──────────────┬──┘      │
   ┌──▼──┐┌─▼──┐┌─▼──┐       ┌───▼──┐      │
   │col 0││col1││col2│  ...  │colC-1│ cim/column.py
   │logic││    ││    │       │      │      │
   │ FA  ││    ││    │       │      │      │
   │RES  ││RES ││RES │       │RES   │──────┘ RES → row (where TAG=1 if masked)
   │CAR  ││CAR ││CAR │       │CAR   │  CAR → own FA next bit-plane
   │TAG  ││TAG ││TAG │       │TAG   │  TAG → write enable of own column
   └─────┘└────┘└────┘       └──────┘
        no wires between columns (no reduction, no shift network)
```

## Data flow of one compute step

1. **Sense**: one or two rows go to `bitline.sense`, which returns `s_and` and `s_nor` for each column. Memory is not modified.
2. **Column logic**: each column computes a Boolean function or a full-add step from its own `s_and`, `s_nor` and `CAR`. The output goes into `RES`; for addition, `CAR` is updated too.
3. **Writeback**: a separate instruction writes `RES` into a destination row, either to every column or only where `TAG = 1`.

Compute and writeback are separate instructions, so each can be costed on its own later.

## Derived functions (cim/column.py)

| Function | From sensed signals |
|---|---|
| AND | s_and |
| NOR | s_nor |
| OR | ¬s_nor |
| NAND | ¬s_and |
| XOR | ¬s_and ∧ ¬s_nor |
| XNOR | s_and ∨ s_nor |
| PASS / NOT (1 row) | s_and / s_nor |
| SUM | XOR ⊕ CAR |
| CARRY_OUT | s_and ∨ (XOR ∧ CAR) |

## Capability classification

| Capability | Status |
|---|---|
| Parameterizable R×C binary array, row read/write, masked row write | Functionally implemented |
| Two-row AND/NOR sensing in the model | Functionally implemented |
| Per-column RES/CAR/TAG latches, Boolean ops, full adder | Functionally implemented |
| Explicit local writeback, masked by tag | Functionally implemented |
| Bit-serial unsigned add (any width), masked accumulate | Functionally implemented |
| Bit-plane encode/decode (unsigned, two's complement) | Functionally implemented |
| Counters and JSON trace | Functionally implemented |
| Two wordlines can be asserted together without disturbing either cell | Architecturally assumed (V1: holds for 6T with WL underdrive, simulation only) |
| BL behaves as wired-AND and BLB as wired-NOR of the selected cells | Architecturally assumed |
| The result latch can drive a row write in the same bank (local writeback path) | Architecturally assumed (V1: demonstrated in simulation, incl. tag masking) |
| Reliable 2-row sensing and data retention on SG13G2 6T | Verified in V1 at schematic level in a characterized region (docs/v1_circuit.md); layout and yield pending |
| Behaviour with read-isolated 8T, 9T, 10T dual-read, or transposable cells | Planned extension |
| Cross-column reduction, shift, transpose | Planned extension (no hardware in V0) |
| Energy and latency model | Planned extension |

## What depends on the physical cell

| Architectural capability | 6T + peripheral | Multi-row 6T | 8T read-isolated | 9T / 10T CIM | Transposable |
|---|---|---|---|---|---|
| Single-row read | yes | yes | yes | yes | yes |
| Two-row AND/NOR without disturbance | no (read and compute in the periphery) | risky: read disturb | likely safer: decoupled read port | intended use | depends |
| AND and NOR in one access | two reads | if BL and BLB are both sensed | single-ended read port: may need two accesses or a complementary bit | 10T dual-read: yes | depends |
| Column-direction (transpose) access | no | no | no | no | yes |

The model has one `max_sources` parameter and one sensing contract. A different cell is modelled by changing `bitline.py` or adding constraints, not by rewriting the column units.

## Data movement

- Columns are independent. V0 has **no cross-column interconnect**.
- A numeric shift by k bit positions can be done by changing **plane addresses** (use row `base + k`). This costs nothing.
- Physically moving bits between rows takes counted `COPY` instructions (a read plus a write).
- Moving data across columns, popcount, parity and reductions are **not implemented**. Python may compute them as reference values, but they are never reported as CIM operations.

## Overflow

`add_unsigned` at width w writes `(A+B) mod 2^w`. The carry out of the MSB stays in the column's carry latch as a per-lane overflow flag. For an exact sum, store the operands zero-extended to w+1 planes. Signed (two's-complement) addition gives the correct wrapped result with the same kernel; signed overflow detection is not implemented.
