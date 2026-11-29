# V2 bottleneck analysis (architecture I as built)

This document is based on the measured component split ([v2_energy_area_audit.md](v2_energy_area_audit.md)), the scalability study ([v2_scalability_audit.md](v2_scalability_audit.md)) and the baseline comparison ([v2_conventional_comparison.md](v2_conventional_comparison.md)). It identifies optimization opportunities; **none were implemented**.

**Reference workload.** One bit of an 8-bit add with writeback (ADD_BIT + WRITEBACK) in a 128 × 64 subarray costs **341 fJ per lane** and **6.1 ns**. The figure is TL-measured per command and extrapolated to 64 columns. The control-line load term is an analytical estimate.

## 1. Ranked bottlenecks

The "benefit" column is the ideal effect if the cost were removed, an **analytical upper bound** with nothing else changed.

| # | Bottleneck | Contribution | Most affected | Level | Benefit if removed | Evidence needed |
|---|---|---|---|---|---|---|
| 1 | **Control-line drive for real array width** | **Electrical: macro fails at ≥ 16 columns with the existing buffers.** Energy: an estimated 19 % at 64 columns (43 fJ per column per sense command). | every command; capture timing | circuit (buffer sizing, repeater tree) | Function at 64–128 columns. With minimum-energy drivers, possibly most of the 19 %: the load is mostly gate capacitance, so only partly removable. | Buffer / clock-tree design + simulation at 64–128 columns; extracted control-line RC |
| 2 | **Bit-serial execution** | A W-bit add is 2W + 1 commands: 197 ns for 32 bits, against one cycle for a bit-parallel adder | every arithmetic kernel; latency | architectural | Not removable within the ISA. A W-bit op on I stays W × 6.1 ns per subarray. Throughput comes only from many columns or subarrays. | – |
| 3 | **Column datapath switching** (operand conversion 6 %, full adder 14 %, function select 7 %, latches 15 %) | **43 %** of the reference workload; about 146 fJ per bit-op, against about 31 fJ per bit for a combinational bit-parallel adder | every sense and write command | circuit | Up to about 30 % of energy if the logic switched only when its result is used. Known unnecessary toggling: the full adder and function select on non-arithmetic senses; the conversion on single-row commands; the SA reset driving all column logic through (0, 0) twice per command; master-latch tracking of f. | Gated / static-hold column logic, then re-simulation |
| 4 | **Intermediate writebacks** (RES not usable as an operand) | WRITEBACK is 170 fJ per lane and 2.1 ns, i.e. **50 % of the energy and 34 % of the time** of add-with-writeback. Multi-stage expressions need a writeback + re-sense per stage: a dependent chain of depth 3 costs 2.9× depth 1. | chained Boolean, subtract (NOT + WB per bit), compare, multiply, accumulate | architectural (ISA / datapath) | A dependent chain of d two-input operations needs 2d commands; with RES as an operand it would need d + 1 (33 % fewer at d = 3, approaching 50 %). Subtract would halve with an inverted-operand ADD. | ISA study; feedback path design |
| 5 | **Lack of local operand feedback / reuse** | accumulate: B6 is 25 % cheaper in energy, B5 2.2× higher throughput per mm²; I re-senses the accumulator every iteration | accumulate, multiply, reductions | architectural | A local register per column would remove one sensed operand per iteration | – |
| 6 | **Sense amplifiers** | 12 % | every sense | circuit | small (they are the necessary readout) | – |
| 7 | **Write drivers / bitline write** | 11 % (in the writebacks) | writeback-heavy kernels | circuit / architectural | reduced with fewer writebacks (#4) | – |
| 8 | **Peripheral transistor count / area** | 213 T per column (≈ 620 µm²); column logic 29–46 % of subarray area; array efficiency 18–28 % | density, cost | circuit | 3.5× worse density than foundry SRAM at 128 × 64. Sharing a column unit among 2–4 columns would cut column area by 50–75 % at a 2–4× throughput cost. | layout of a pitch-matched column unit |
| 9 | **Control overhead per command** (decoder, 2 row gates, 2 wordline drivers, buffers) | 52–61 % of the 16 × 4 macro energy; **3.6 % at 64 columns** (amortized) | small arrays | circuit | negligible at ≥ 64 columns | – |
| 10 | **No command pipelining** | each command waits for the previous response; PRE (0.6 ns) + REL / GAP (0.6 ns) of 4.0 ns are overhead | latency | architectural / controller | up to about 30 % shorter commands if precharge overlapped the previous command's capture | controller and timing study |
| 11 | **Row-access timing for long bitlines** | 128 rows: +60 ps margin at SS; 256 rows fail at t_dev 26 | capacity per subarray | circuit | more rows per column unit, i.e. better density | extracted bitline C; replica timing |
| 12 | **Data layout** (bit-plane) | word-wise data in / out costs 2W row writes + W row reads: a 2.2× energy and 2.3× latency penalty on an 8-bit add | any word-oriented workload | architectural | none inside the array; needs a transposition unit or resident data | – |
| 13 | **Underutilized columns** | energy per useful lane ∝ 1/u; break-even with B6 at u ≈ 0.93, with the foundry banked 512-bit design at u ≈ 0.125 | small or irregular vectors | architectural (masks gate writes only) | Column-group clock / sense gating would make energy ∝ u | – |
| 14 | **Wordline switching** | 1.9 % at 64 columns (two full-VDD lines per access); 21 % on the 16 × 4 macro | small arrays only | circuit | small at scale | – |
| 15 | **Bitline precharge / cells** | 7 % + 0.8 % | – | – | small: **the array is not the bottleneck** | – |
| 16 | **Instruction count** | 2W + 1 (add), 4W + 1 (sub), 3W + 3 (compare), O(W²) (multiply), 6 per bit for (a·b) ⊕ (c + e) | all kernels | architectural | follows from #2 and #4 | – |

## 2. Where the time goes

| Command | Time | Useful phase | Overhead |
|---|---|---|---|
| Two-row sense, 80 ticks | 4.0 ns | development 1.3 ns, of which **0.92 ns** is effective at SS; SA + capture 1.4 ns | precharge 0.6 ns; REL + GAP 0.4 ns + 0.2 ns accept / decode / response *(corrected in V2.1)*; decode inside t_dev |
| Write, about 43 ticks | 2.1 ns | write wordline 1.0 ns | precharge 0.6 ns; gaps 0.4 ns |

The write is required by the ISA, because RES has to be written back. The sense phase t_sa = 1.4 ns is set by the SS full-adder path: SA → conversion → x → sum → 7:1 mux → flip-flop setup.

## 3. Circuit-level versus architectural

| Kind | Items |
|---|---|
| **Circuit-level (fixable without changing the ISA)** | #1 control drive, #3 datapath switching, #6–#8, #11, #14 |
| **Architectural (ISA / organization)** | #2 bit-serial, #4 intermediate writebacks, #5 no feedback, #10 no pipelining, #12 layout, #13 utilization, #16 instruction count |

The architectural items dominate latency and throughput. Circuit items #1 and #3 dominate feasibility and energy.

## 4. Missing evidence (prevents firmer conclusions)

1. Control-line buffer / clock-tree design and its energy at 64–128 columns. Item #1 is currently an estimate, and its failure is the main open feasibility point.
2. Layout and extraction: split-WL cell, pitch-matched column unit, bitline / wordline / control-line RC.
3. Timing generator (50 ps phase tick) and controller energy per command.
4. Vref and supply generation with real IR drop.
5. Statistical sense margin and latch timing (Monte Carlo, not authorized here).
6. Larger macros: the generator is limited to 64 rows and to 4 explicit column units at transistor level.
