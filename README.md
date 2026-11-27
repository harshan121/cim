# Reconfigurable Compute-in-Memory — V0

A small Python functional model of a programmable digital compute-in-memory bank. It is bit-accurate but not cycle-accurate. It uses only the standard library (Python ≥ 3.8).

## Research objective

The long-term aim is to find computational primitives shared by neural networks, general arithmetic, graph processing, neuromorphic computing, and classical simulation of quantum systems, and to design a CIM architecture that exploits them. **V0 covers only the basic CIM bank.** It has no processor, ISA, compiler, RTL or energy model.

## Layout

```
cim/
  array.py     binary R×C storage; row read/write, masked write, debug access
  bitline.py   abstract sensing contract: k ≤ max_sources rows → (AND, NOR) per column
  column.py    per-column logic (Boolean functions, full adder) and RES/CAR/TAG latches
  isa.py       internal instruction records, constructors, read/write effects table
  bank.py      CIMBank: executes instructions, counters, JSON trace
  encoding.py  bit-plane encode/decode (unsigned, two's complement); independent of the CIM model
  kernels.py   Kernel A (Boolean), B (bit-serial add), C (masked update)
examples/demo.py
tests/test_core.py, tests/test_arith.py
docs/architecture.md   block diagram, capability classification, cell dependence
docs/research.md       references and how each one is used
docs/spice_plan.md     pending SG13G2 6T two-row sensing experiment
```

## Model

- **Array**: `rows × cols` 1-bit cells, all zero at start. The default is 8×8 with `max_sources = 2`. Only `WRITE`, `WRITE_RESULT`, `MASKED_WRITE_RESULT`, `COPY` (its write phase) and `RESET` change stored bits.
- **Bitline**: sensing the selected rows returns `s_and` (wired-AND on BL) and `s_nor` (wired-NOR on BLB) for each column. A single-row sense gives `A` and `¬A`. This is an **assumed functional contract**, not a simulated circuit.
- **Column unit**: each column has a result latch, a carry latch and a tag latch. It derives AND/OR/NOR/NAND/XOR/XNOR/NOT/PASS from `s_and` and `s_nor`. The full adder is `SUM = XOR⊕CIN` and `COUT = s_and ∨ (XOR ∧ CIN)`. Columns never communicate.
- **Numbers**: one column holds one lane, and row `base + k` holds bit k (LSB first).

## Instructions (`cim/isa.py`)

| Instruction | Reads | Writes | Notes |
|---|---|---|---|
| `READ(r)` | M[r] | RES | single-row sense |
| `WRITE(r, data, mask=None)` | host data | M[r] | masked if `mask` is given |
| `COPY(s, d)` | M[s] | RES, M[d] | READ followed by WRITE_RESULT, both counted |
| `LOGIC(fn, a, b)` | M[a], M[b] | RES | fn ∈ AND OR NOR NAND XOR XNOR; a ≠ b |
| `LOGIC("PASS", a)`, `NOT(a)` | M[a] | RES | single-row evaluation |
| `ADD_BIT(a, b)` | M[a], M[b], CAR | RES, CAR | one full-adder step per column |
| `CLEAR_CARRY()` | — | CAR | |
| `SET_TAG(r)` | M[r] | TAG | |
| `CLEAR_TAG()`, `SET_ALL_TAGS()` | — | TAG | |
| `WRITE_RESULT(d)` | RES | M[d] | local writeback |
| `MASKED_WRITE_RESULT(d)` | RES, TAG | M[d] where TAG = 1 | |
| `RESET()` | — | all memory and latches | counters are kept |

Invalid rows, non-binary data, wrong lengths, unknown functions, the same source row twice, and arguments that do not belong to the instruction all raise errors. State is left unchanged when that happens.

## Bit-serial addition

`kernels.add_unsigned(bank, a_base, b_base, dst_base, width)` runs `CLEAR_CARRY`, then for k = 0 … width−1 runs `ADD_BIT(a_base+k, b_base+k)` followed by `WRITE_RESULT(dst_base+k)`. That is 2·width + 1 instructions. The result is `(A+B) mod 2^width`. The carry latch keeps the final carry as a per-lane **overflow flag**. For an exact sum, store the operands zero-extended to width+1 planes. Encoders raise on out-of-range values unless `modular=True`.

## Counters and trace

`bank.counters` holds the counters defined in `cim/bank.COUNTER_DEFS`, each tagged *array*-level (one per array-wide operation) or *column*-level (summed over columns). A two-row evaluation counts as 1 evaluation and 2 source-wordline activations. **These counts are not clock cycles or energy.** `CIMBank(trace=True)` records each instruction's sources, destination, RES/CAR/TAG and changed bits `[row, col, old, new]`. `bank.trace_json()` exports the trace.

## Run

```bash
python3 examples/demo.py                       # all three kernels
python3 examples/demo.py --trace-json t.json   # also writes the 4-bit addition trace
python3 -m unittest discover -s tests -v       # tests
```

## Known limitations

- No cycle timing, energy, area or latency model.
- No cross-column operations: no reduction, popcount, shift network or transpose.
- No multiplication, MAC or signed-overflow detection.
- One bank only, with no interconnect.
- The only way to write the carry latch to memory is through the result latch.
- Counters are architectural event counts only.

## Unverified circuit assumptions

1. Two wordlines can be asserted together without disturbing stored data.
2. BL gives a reliable AND and BLB a reliable NOR of the selected cells, sensed in a single access.
3. The column latches can write back into the same array locally.

None of these has been checked at transistor level. See [docs/spice_plan.md](docs/spice_plan.md) (pending: no simulator or PDK is installed yet).
