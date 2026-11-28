# Reconfigurable Compute-in-Memory — V0 + V1 + V2

- **V0**: a small Python functional model of a programmable digital compute-in-memory bank. It is bit-accurate but not cycle-accurate, uses only the standard library (Python ≥ 3.8), and is the golden reference.
- **V1**: a transistor-level SPICE implementation of one CIM processing column in IHP SG13G2 (6T SRAM), driven by V0 instruction lists and checked against V0. See [docs/v1_circuit.md](docs/v1_circuit.md) for the design and results, [docs/spice_env.md](docs/spice_env.md) for the tool setup, and [results/REPORT.md](results/REPORT.md) for the generated numbers.
- **V2**: a reusable, programmable CIM simulation module at three consistent levels: a Python golden model with a minimum primitive ISA and a kernel library, a synthesizable SystemVerilog controller plus a behavioral macro, and a parameterized SG13G2 transistor-level macro driven by the controller's own control trace. Design: [docs/v2_architecture.md](docs/v2_architecture.md). ASIC path: [docs/v2_asic_path.md](docs/v2_asic_path.md). Generated results: [results/v2/V2_REPORT.md](results/v2/V2_REPORT.md).

## V2: the three simulation levels

| Level | Where | What it is | Run |
|---|---|---|---|
| A. Python functional | `cim/v2/` (`isa.py`, `machine.py`, `kernels.py`, `cost.py`) | bit-accurate, cycle-counted golden model; any rows × cols, several banks; kernels from 1 to 32 bits; cost model from characterization tables | `make test` |
| B. SystemVerilog | `rtl/cim_ctrl.sv` (synthesizable), `rtl/cim_macro_beh.sv` (behavioral, not synthesizable), `rtl/cim_ctrl_sva.sv`, `rtl/tb/` | controller with a command/response interface and configurable phase timing; macro model with the physical control pins | `make test-rtl`, `make synth-check` |
| C. Transistor level | `spice/` blocks, `scripts/v2/arraygen.py`, `scripts/v2/macro_tb.py` | fully instantiated SG13G2 arrays (2×1 … 64×1, 16×4) with decoder, WL drivers, Vref taps and column units; stimulus = the RTL controller's trace | `make spice-quick`, `make spice-array`, `make spice-characterize`, `make spice-extended` |

Cross-level checks:
- `make compare-models`: V0 vs V2 Python, Python vs RTL (Verilator and Icarus), and Python vs RTL vs SPICE.
- `make characterize`: cost tables in `characterization/sg13g2_v2.json`, kernel estimates.
- `make report`: `results/v2/V2_REPORT.md`.

Most SPICE targets accept `CIM_LEVEL=quick|standard|extended` and `CIM_WORKERS` (default 8).

```python
from cim.v2 import Machine, kernels as K
m = Machine(rows=128, cols=128)            # one bank; Machine(banks=4) for lockstep banks
L = K.Layout(128)
a, b, p = L.alloc("a", 8, signed=True), L.alloc("b", 8, signed=True), L.alloc("p", 16, signed=True)
nb = L.alloc("nb", 8, signed=True)
L.init(m, 0)                               # constant rows via BROADCAST
K.load_lanes(m, a, range(-64, 64), 0); K.load_lanes(m, b, [3] * 128, 0)
K.multiply(m, L, a, b, p, nb, 0)           # shift-and-add with TAG predication, primitives only
print(K.read(m, p)[:4], m.stats["cycles"])
```

## V0 description (unchanged)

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
docs/spice_plan.md     original V0 plan for the 6T experiment (carried out in V1)
cim/characterization.py   V1: optional SPICE-derived cost model applied to V0 traces
spice/                 V1 netlists: cells/, periphery/, compute/, column/
scripts/               V1 harness (simlib, column_tb) and one script per experiment
characterization/      V1 measured per-operation costs (sg13g2_6t.json)
results/               V1 result JSON, plots/, REPORT.md (generated)
docs/v1_circuit.md     V1 circuit, operating point, results, classification
docs/spice_env.md      ngspice / PDK / OpenVAF versions and install steps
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
make test                 # 34 V0 tests + 3 cost-model tests (no SPICE)
make spice-check          # simulator + SG13G2 models
make spice-cell           # 6T hold / read / write, SNM
make spice-sweep          # sense-amp MC, operating region, op selection, Monte Carlo (~20 min)
make spice-cim            # two-row AND/NOR with real writes
make spice-column         # logic + latches, writeback, 4-bit addition
make spice-arith-exhaustive   # all 256 4-bit pairs at transistor level
make characterize         # per-op energy -> characterization/, kernel estimates
make report               # results/REPORT.md
make spice-all            # everything except the exhaustive run
```

V0 only:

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

V1 checked these at schematic level on SG13G2 6T, in a characterized operating region (wordline underdrive to 1.1 V, 0.45 ns pulse, Vref = VDD − 0.15 V). All four operand pairs were correct, with no corruption across PVT and 200 Monte Carlo samples, and local and masked writeback work. Layout parasitics, Vref generation and large-sample yield are still open. See [docs/v1_circuit.md](docs/v1_circuit.md).
