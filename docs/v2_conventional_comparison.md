# Architecture I against conventional SRAM + ALU designs

This is a microbenchmark comparison on the existing ISA. It is **not** evidence of application-level performance. Deterministic, TT 1.2 V 27 °C. Evidence labels are defined in [v2_circuit_audit.md](v2_circuit_audit.md).

Reproduce with:

```
python3 scripts/v2/audit/sram_macros.py      # foundry SRAM Liberty / datasheet -> results/v2/audit/sram_macros.json
python3 scripts/v2/audit/conv_synth.py       # SG13G2 synthesis of the baseline datapaths (rtl/audit/conv_alu.sv)
python3 scripts/v2/audit/conv_energy.py      # transistor-level energy of the synthesized netlists
python3 scripts/v2/audit/audit_compare.py    # -> characterization/audit_conventional_baselines.csv, audit_kernel_comparison.csv
python3 scripts/v2/audit/audit_breakeven.py  # -> characterization/audit_break_even.csv
```

## 1. Ingredients and their evidence

| Ingredient | Value | Evidence |
|---|---|---|
| Foundry SRAM, 1P 256 × 64 | 93 181 µm² (5.69 µm²/bit); read 49.6 pJ, write 63.4 pJ per 64-bit access (775 / 991 fJ/bit); clk-to-Q 3.11 ns | library data (Liberty typ, datasheet) |
| Foundry SRAM, 1P 1024 × 32 / 2P 256 × 32 | 140 183 / 96 267 µm²; read 48.3 / 26.0 pJ per access | library data |
| Conventional cycle | clk-to-Q + 0.5 ns = 3.6 ns (256 × 64) | analytical |
| Registered 8 / 32-bit SIMD ALU lane | AND / OR / XOR / ADD / SUB / GE / SELECT: 1.36–1.52 pJ (8-bit), 5.50–6.35 pJ (32-bit) per op, plus 0.13 / 0.48 pJ clock and input-pin correction; 3 010 / 11 706 µm² | TL-measured synthesized netlists (0 functional errors) + analytical pin correction; RTL synthesis area |
| Dedicated 8 / 32-bit adder (registered) | 0.92 / 3.97 pJ; 1 537 / 6 345 µm² | TL-measured; RTL synthesis |
| Bit-serial lane (FA + carry flip-flop) | 113 fJ per bit-cycle; 258 µm² | TL-measured; RTL synthesis |
| Bus wire | 0.15 fF/µm, activity 0.5: 10.8 fJ/bit at 200 µm | analytical |
| Same-methodology 6T SRAM (B6) | read 47.8 fJ/bit, write 62.7 fJ/bit, cycle 3.1 ns. Built from I's measured precharge, cells, one SA and one flip-flop per bit, plus wordline, decode and control over a 64-bit row. | analytical from TL-measured components |
| B6-lean ALU (no operand / result registers) | 8-bit add 248 fJ, 8-bit xor 134 fJ: the measured dedicated datapath minus 1.5 × its flip-flops' measured idle energy | analytical from TL-measured |
| Architecture I per command | component split, extrapolated to C columns ([v2_energy_area_audit.md](v2_energy_area_audit.md) §3) | TL-measured + extrapolation |

**The methodology gap is large and must be read correctly.** A foundry macro read costs 775 fJ/bit. The same-methodology read, using I's own schematic components, costs 47.8 fJ/bit: **16× less**.

The foundry figure includes:
- column multiplexing (c2);
- BIST multiplexers;
- output drivers;
- full decoders;
- extracted parasitics;
- characterization guard-bands.

The CIM figures include none of these: schematic level, estimated wires, ideal timing and supplies. **Comparisons against B0–B5 therefore overstate I's energy advantage.** B6 and B6-lean use the same methodology and are the fair baselines for energy.

## 2. Baselines (`characterization/audit_conventional_baselines.csv`)

| ID | Organization | Operand handling |
|---|---|---|
| B0 | 1P 1024 × 32 + scalar 32-bit ALU | one element per access; registers hold operands |
| B1 | 1P, B-bit bus (k × 64-bit macros in lockstep) + B-bit SIMD ALU | registers within a kernel; inputs re-read per use |
| B2 | three banks (A, B, Y), B-bit + SIMD ALU | 2 reads + 1 write per cycle, pipelined |
| B3 | 2P 256 × 32 + SIMD ALU | 2 accesses per cycle |
| B4 | 1P, bit-plane layout, B bit-serial ALU lanes (architecture-F style) | memory-to-memory per primitive (carry state only) |
| B5 | B1 + operand and intermediate reuse across iterations | operands reused stay in registers |
| B6 | same-methodology 128 × C array, SIMD ALU (with registers) directly at the sense amplifiers; no bus | as B1 |
| B6-lean | B6 without ALU registers (SA latches feed the adder; the result goes to the write drivers) | as B1 |

Architectures **A** and **F** are included through A's measured costs and B4 respectively. The conventional designs keep operands in registers, use bit-parallel arithmetic, and get no imposed extra accesses.

## 3. Kernel results at 64 lanes (`characterization/audit_kernel_comparison.csv`)

Each cell gives energy per element / vector latency / throughput per mm² (elements per ns per mm²). I and A use a 128 × 64 subarray. B1–B5 use a 512-bit bus except where noted.

| Kernel | I | A | B1 (64-bit) | B2 (512) | B3 (512) | B6 (64) |
|---|---|---|---|---|---|---|
| XOR 8-bit | 2.81 pJ / 49 ns / 8.1 | 2.68 / 54 / 8.7 | 22.7 / 87 / 5.8 | 22.7 / 4 / 7.1 | 23.7 / 5 / 6.6 | 3.07 / 74 / 6.2 |
| ADD 8-bit | 2.82 / 50 / 7.9 | 2.72 / 55 / 8.4 | 22.6 / 87 / 5.8 | 22.6 / 4 / 7.1 | 23.6 / 5 / 6.6 | 3.03 / 74 / 6.2 |
| ADD 32-bit | 11.0 / 197 / 2.0 | 10.6 / 216 / 2.2 | 90.8 / 347 / 1.5 | 90.8 / 14 / 1.8 | 94.9 / 22 / 1.6 | 12.4 / 298 / 1.6 |
| SUB 8-bit | 5.99 / 102 / 3.9 | 5.50 / 112 / 4.2 | 22.7 / 87 / 5.8 | 22.7 / 4 / 7.1 | 23.7 / 5 / 6.6 | 3.06 / 74 / 6.2 |
| Compare ≥ 8-bit | 5.01 / 91 / 4.4 | 4.64 / 102 / 4.6 | 15.4 / 61 / 8.2 | 15.4 / 4 / 7.1 | 16.1 / 4 / 9.3 | 2.49 / 53 / 8.8 |
| Multiply 8 × 8 | 25.6 / 490 / 0.8 | 24.5 / 537 / 0.9 | 57.2 / 462 / 1.1 | 57.2 / 58 / 0.4 | 58.6 / 57 / 0.6 | 30.0 / 397 / 1.2 |
| Masked add 8-bit | 2.82 / 54 / 7.3 | 2.73 / 60 / 7.8 | 31.6 / 119 / 4.2 | 31.6 / 7 / 3.5 | 32.9 / 7 / 4.8 | 5.22 / 102 / 4.5 |
| (a·b) ⊕ (c+e), 8-bit | 8.14 / 146 / 2.7 | 7.79 / 161 / 2.9 | 39.0 / 144 / 3.5 | 39.0 / 11 / 2.4 | 40.7 / 11 / 3.3 | 7.45 / 124 / 3.7 |
| Accumulate, 8 iterations, 8-bit | 22.6 / 403 / 1.0 | 21.7 / 442 / 1.1 | 79.6 / 289 / 1.7 | 79.6 / 29 / 0.9 | 82.7 / 29 / 1.2 | 18.0 / 248 / 1.9 |

**Equivalent semantics.** Every kernel reads its operands from memory and writes its result to memory, with the same output width.
- Conventional subtract and compare are single ALU operations.
- On I, subtract needs a NOT + writeback per bit (4 commands per bit); compare needs 3 commands per bit.
- The conventional multiply is shift-and-add in registers.
- On I, multiply is the kernel library's TAG-predicated bit-serial routine.

**Readings:**
1. **Energy.** Against the foundry-based baselines, I uses 5–10× less energy, but most of this is the methodology gap (§1). Against B6 (same methodology, with registers), I is:
   - 7–17 % better on XOR, ADD and multiply;
   - 46 % better on masked add (B6 must read the old value and the mask);
   - 9 % worse on the 3-input expression;
   - 25 % worse on accumulate;
   - about 2× worse on subtract and compare.

   **Against B6-lean, I uses about 2× more energy on every kernel** (`audit_break_even.csv`, precision study).
2. **Latency.** I is faster than every narrow (32–64-bit) single-port design, and 1.5× faster than B6 on one-command-per-bit kernels.

   A 128-bit or wider bus, banking (B2) or dual-port (B3) is **4–14× faster** than one I subarray. Bit-parallel arithmetic finishes a 32-bit add in one cycle; I needs 32 add + 32 writeback commands (197 ns).
3. **Throughput per mm².** I is 11–52 % above the best baseline on XOR, ADD and masked add. It is 27–55 % below on subtract, compare, multiply, the 3-input expression and accumulate.

## 4. Simultaneous operand sensing and the wide-bus question

**What is measured.** One I two-row command senses two different rows of one 6T subarray in one access. The 16 × 4 macro energy is the same order as one single-row READ:
- AND: 1253 fJ, column-dependent 79 fJ per column;
- XOR: 1063 fJ, 133 fJ per column;
- READ: 1231 fJ, 161 fJ per column.

The time is the same as a READ (4.0 ns).

**Against a conventional single-port array** (same methodology): two operands take 2 reads = 96 fJ/bit and 2 × 3.1 ns. I's operand access costs:
- **energy:** 79–133 fJ per lane plus amortized row overhead;
- **latency:** one access (4.0 ns).

That is **about 1.5× lower operand-fetch latency at roughly equal energy**. It is a real, measurable advantage, but a modest one. It also requires the two operands to sit in the same column, in two different rows of the same subarray (vertical bit-plane layout).

**Against banking and dual porting.**
- **B2** (operands in different banks) and **B3** (dual-port) also deliver two operands per cycle.
- B3 costs about 2× the area per bit (11.75 µm²/bit for 2P 256 × 32, against 6.04 µm²/bit for 1P 256 × 32).
- B2 costs a constraint: operands must be in different banks.

I's advantage over them is therefore **the cost of the second port or bank**, not the ability itself. Per bit of storage, I (19.7 µm²/bit at 128 × 64) is denser than 2P macros at small sizes (25.7 µm²/bit for 2P 64 × 32) but less dense than 1P macros (5–6 µm²/bit).

**Wide bus.** The foundry baselines' throughput per mm² is flat in bus width B, because area and bandwidth both scale with the number of macros. The latency falls as 1/B (`audit_break_even.csv`, bus_width):

| Bus width B | Conventional latency against I (8-bit add, 64 lanes) |
|---|---|
| 32 | I faster |
| 64 | I faster than single-port; slower than banked / dual-port |
| 128 and up | all conventional organizations faster |
| 512 (B2) | 3.6 ns against 50 ns |

**No wide-bus break-even exists for latency** beyond 128 bits. For energy, the foundry baselines never reach I. The same-methodology lean baseline is already below I at any bus width.

## 5. Where conventional designs are better

| Situation | Better choice | Why |
|---|---|---|
| Latency of a single W-bit operation | any bit-parallel design | I is bit-serial: W commands of 4.0 ns plus W writebacks |
| Subtract, compare, any operation with inverted operands | B6 / B6-lean | I has no inverted-operand ADD: NOT + writeback per bit |
| Chained expressions, accumulation with reuse | B5, B6 | I must write every intermediate back (RES cannot be an operand) |
| Energy at equal methodology | B6-lean | I's per-column datapath (conversion + full adder + 7:1 mux + three flip-flops) switches about 146 fJ per bit-op, against about 31 fJ per bit for a combinational bit-parallel adder |
| Storage density | 1P macros (4–6 µm²/bit) | I: 12.7–19.7 µm²/bit |
| Word-oriented data | all | I needs bit-plane layout: 2W row writes + W row reads per transposition. That is a 2.2× energy penalty on an 8-bit add if data arrive word-wise. |
| Low column utilization | all | every I column senses and computes on every command; energy per useful lane grows as 1/u |
