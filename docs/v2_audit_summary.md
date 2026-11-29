# V2 circuit, energy, performance and architectural-advantage audit: summary

**Scope.** Engineering review of the validated selected design, architecture I (`cim-v2-arch-i` @ `f072842`), on branch `cim-v2-circuit-audit`.
- The circuit was **not** modified.
- No Monte Carlo was run.
- Python (63/63) and RTL (10/10) regressions pass.

**Detail documents:**
- [v2_circuit_audit.md](v2_circuit_audit.md): circuit and component review, classification;
- [v2_energy_area_audit.md](v2_energy_area_audit.md): energy split, area;
- [v2_conventional_comparison.md](v2_conventional_comparison.md): baselines B0–B6, kernels;
- [v2_scalability_audit.md](v2_scalability_audit.md): rows, wordline width, control-line width;
- [v2_bottleneck_analysis.md](v2_bottleneck_analysis.md): ranked bottlenecks.

**Generated tables** (`characterization/`):

| File | Content |
|---|---|
| `audit_primitive_costs.csv` | every ISA operation: structure, latency, energy; extrapolated to 64 / 128 columns |
| `audit_primitive_energy_tt.csv` | per-operation component energies (TT) |
| `audit_energy_breakdown.csv` | every command of every instrumented run, per component |
| `audit_area_breakdown.csv` | six configurations, I and A |
| `audit_conventional_baselines.csv` | baseline definitions and ingredient data |
| `audit_kernel_comparison.csv` | kernels × precision × architecture |
| `audit_break_even.csv` | break-even studies |
| `audit_scalability.csv` | rows, wordline width, macro width |

## Evidence labels

| Label | Meaning | Used for |
|---|---|---|
| TL-measured | transistor-level ngspice, SG13G2 PSP, estimated wires | the CIM macro and its component split; the split-WL width study; the macro width study; the synthesized conventional ALUs |
| RTL synthesis | Yosys / abc + SG13G2 Liberty, cell area only | ALU and controller areas |
| Library data | PDK Liberty / datasheet / GDS | foundry SRAM macros, standard-cell areas, bitcell tile, foundry periphery densities |
| Analytical | estimate | areas of non-laid-out blocks, routing, bus wires, conventional cycle time, control-line load beyond 4 columns, same-methodology SRAM (B6) and lean ALU (B6-lean), pitch matching |
| Extrapolation | beyond what was simulated | CIM energy at 64 / 128 columns; any configuration other than 16 × 4 |
| Hypothesis | unverified | 64 × 64 – 128 × 64 being feasible after a control-buffer redesign |

## Answers

**1. What does the current circuit actually compute?**
- **The array.** One 6T subarray delivers two different rows to every column in one access: row a through BL via the left access device, row b through BLB via the right one. The bitlines **do not compute**: each carries exactly one cell's value, read single-ended against Vref.
- **The column datapath.** Each column has a 1-bit digital datapath: AND / NOR (operand conversion), XOR / XNOR / OR / NAND, a full adder with a carry flip-flop, and RES / TAG flip-flops. It also has a masked write driver.
- **Classification.** Architecture I is tightly coupled, pitch-matched, bit-serial **near-memory digital processing with simultaneous dual-row operand access**. It is not bitline computing; architecture A is.

**2. Which components consume the most energy?**
- **On the measured 16 × 4 macro:** control-line buffers 23–26 %, wordlines 16–20 % and row decode 14–17 %. That is fixed overhead of 52–61 % (TL-measured).
- **In a 64-column array** (add with writeback, extrapolated):
  - column datapath 43 % (latches 15, full adder 14, function select 7, conversion 6);
  - control-line load 19 % (analytical);
  - SAs 12 %;
  - write drivers 11 %;
  - precharge 7 %;
  - wordline + decode 3.6 %;
  - cells < 1 %.

**3. Which components occupy the most area?** At 128 × 64 (analytical): column logic 29 %, controller 28 %, row periphery 24 % and bitcells 18 %. At 128 × 256: column logic 46 %, cells 28 %, controller 17 %, rows 9 %. The column unit (213 T, ≈ 620 µm²) is the dominant scalable cost.

**4. Why is architecture I more energy-intensive than architecture A?** I drives **two** full-VDD wordlines through **two** row gates for every access, including single-row reads and writes; A drives one 0.75 × VDD line. I also has the 20 T operand conversion. On the 16 × 4 macro for ADD_BIT (TL-measured):

| Component | I − A (fJ) |
|---|---|
| Wordlines | +111 |
| Row decode | +48 |
| Conversion | +42 |
| Control buffers | +35 |
| Cells | **−89**: A's two-row contention current |

**Per column the two are almost equal** (ADD 117.7 against 128.1 fJ; WRITEBACK 135 against 119 fJ). At 64 columns the kernel difference is about 4 %. The previously reported "16–19 % more" applies only to the 4-column macro.

**5. Does simultaneous operand sensing provide a measurable advantage?** Yes, but a modest one. A two-operand sense costs about the same as one READ (4.0 ns; 79–133 fJ per column, against 161 fJ for a READ). A single-port conventional array needs two reads (96 fJ/bit, 2 × 3.1 ns, same methodology).

That gives **about 1.5× lower operand-fetch latency at about equal energy**. It holds only for operands in different rows of the same column. Against banking (B2) or dual-port SRAM (B3) the advantage reduces to the area or placement cost of the second bank or port.

**6. Does the architecture outperform conventional SRAM with wide-bus SIMD ALUs?**
- **Energy against the foundry-macro baselines:** yes, 5–10×. But this is **mostly methodology**: a foundry read is 775 fJ/bit (Liberty) against 47.8 fJ/bit for a same-methodology read.
- **Energy against a same-methodology SRAM with the SIMD ALU at the sense amplifiers:**
  - B6, ALU with registers: I is 7–17 % better on XOR / ADD / multiply and 46 % better on masked add, but 9–100 % worse on chained Boolean, accumulate, subtract and compare;
  - B6-lean, no ALU registers: I is **about 2× worse on everything**.
- **Latency:** no. A 128-bit or wider bus beats one I subarray, by 4–14× at 512 bits.
- **Throughput per mm²:** I is 11–52 % better on XOR, ADD and masked add, and 27–55 % worse on subtract, compare, multiply, chained Boolean and accumulate.

**7. Does that advantage persist against dual-port, banked and tightly coupled designs?**
- **Latency and throughput:** no. B2 / B3 at 512 bits are 9–14× faster per vector.
- **Throughput per mm²:** I's lead over the best of them is 11–52 % on single-command-per-bit kernels only.
- **Energy:** against the tightly coupled same-methodology design (B6 / B6-lean), the advantage is small or negative (above).

**8. Which existing operations benefit most?**
- **Masked add** (TAG-predicated; I needs no read of the old value or mask): 46 % less energy than B6, highest throughput per mm².
- **Single-command-per-bit two-operand operations** on full-width vectors: XOR / XNOR / AND / OR / ADD, with data already resident in bit-plane layout and all columns used.

**9. Which existing operations are inefficient?**
- **Subtract and compare:** NOT + writeback per bit, about 2× B6.
- **Chained Boolean expressions:** a writeback + re-sense per intermediate.
- **Accumulation with reuse:** the accumulator is re-sensed every iteration.
- **Multiply:** O(W²) commands; better than B6 in energy but 2× lower throughput per mm² than B6 / B5.
- **Any word-oriented I/O:** transposition is a 2.2× penalty.
- **Partially used vectors:** energy ∝ 1/utilization.

**10. What limits computational throughput?**
- Bit-serial execution: 2W + 1 commands per W-bit add at 6.1 ns per bit.
- One command at a time, with no pipelining.
- A mandatory writeback per result bit (34 % of the time).
- The SS full-adder path setting t_sa = 1.4 ns.
- The control-line drive, which today limits the validated width to 4 columns.

**11. What limits physical scalability?**
- **Control-line buffers:** sized for 4 columns. The macro **fails at 16 columns** at SS, and SAE never reaches VDD at 64–128 columns (TL-measured, estimated loads).
- **Development window:** 128 rows has 60 ps margin at SS; 256 rows fails.
- **Generator:** limited to ≤ 64 rows.
- **Pitch matching:** the 213 T column unit at bitline pitch is unverified (analytical).
- **Wordline:** **not** the limit. The split wordline settles to VDD at 256 columns, with 360 ps far-end delay at SS (TL-measured).

**12. What are the largest opportunities for improvement?** Identified, not implemented:
1. Size SAE / strobe / select drivers and repeaters for the real fanout (feasibility).
2. Stop the column datapath switching when its result is not used (up to about 30 % of energy).
3. Let RES (and an inverted operand) feed the next command: 33–50 % fewer commands on chains; subtract and compare halved.
4. Gate unused column groups, so energy scales with utilization.
5. Overlap precharge with the previous command's capture (up to about 30 % per command).
6. Drop the redundant dual-level wordline stage and the second driver for single-row access (area and 16 × 4 energy).
7. Share a column unit among 2–4 bitline pairs if layout shows that pitch matching fails.

**13. Which missing measurements prevent a reliable conclusion?**
- Control-buffer / clock-tree design and energy at 64–128 columns.
- Layout and extraction: split-WL cell, column unit, bitline / wordline / control RC. The 128-row margin is below the ±50 % capacitance uncertainty.
- Controller and timing-generator energy.
- Vref and supply generation, and IR drop.
- A same-methodology transistor-level conventional SRAM with a lean ALU. B6 / B6-lean are analytical from measured parts, and they decide the energy question.
- Statistical sense and latch margins (Monte Carlo, not authorized).

**14. Is the existing architecture a sufficiently promising foundation for further research?** Conditionally yes, as a research vehicle for programmable bit-serial near-memory computing. It is not yet demonstrated to beat a well-designed conventional SRAM with a tightly coupled SIMD ALU.

In its favour:
- Its array-level mechanism (two rows per access, one cell per bitline, full-VDD wordline, 0.20 V disturbance, deterministic 45-PVT pass) is sound and genuinely cheaper than a second port or bank.
- It is clearly better in energy than designs built from the foundry SRAM macros.

Against it, at equal methodology:
- its per-bit-op datapath energy (about 146 fJ) is about 5× that of a combinational bit-parallel adder (about 31 fJ/bit);
- bit-serial latency loses to any 128-bit or wider bus;
- storage density is 2–3.5× worse than foundry SRAM.

The decisive next steps are circuit-level, not architectural:
- **(a)** make the control lines drive a real 64–128-column subarray and re-validate;
- **(b)** remove unnecessary column switching;
- **(c)** compare against a transistor-level same-methodology SRAM + lean ALU.

If (a)–(c) do not bring the datapath energy below that baseline, the architecture's value is limited to latency on narrow-bus systems and masked / predicated updates.

## Documentation reconciliation (§13 of the audit brief)

| Document | Correction | Kind |
|---|---|---|
| `docs/v2_architecture.md` | status note: the document describes architecture A; I is selected; §4 / §7 / §10 values superseded | outdated description |
| `docs/v2_asic_path.md` | controller **was** synthesized (13 005 / 27 622 / 68 690 µm²); architecture-I addendum: 213 T column, two drivers per row, no VWL pin, layout risks | outdated description |
| `docs/v2_design_decisions.md` | (a) "I wordline not simulated beyond 4 columns" → 64-column lumped in the macro; 256 explicit cells in the audit. (b) 128 rows "meets t_dev" → +60 ps at SS with the measured window. (c) Energy "16–19 % more" → 4-column macro only; per column about equal. (d) New limitation: control-line buffers fail at ≥ 16 columns. (e) The recommended 128 × 64 subarray is not supported until the buffers are redesigned. | calculation / statement errors |
| `docs/v2_pre_mc_report.md` | the same corrections in §1 / §4 / §5 | as above |
| `characterization/v2_kernel_comparison.csv` | energies are 16 × 4 macro values (4 columns + 64-column wordline) combined with a 64-lane throughput, an inconsistent normalization. Superseded by `audit_kernel_comparison.csv`. | calculation error |
| `characterization/v2_area_energy.csv` | the row periphery used the ROWDEC8 density for NAND row gates (overestimate); no routing allowance. Superseded by `audit_area_breakdown.csv`. | calculation error |
| `characterization/v2_scalability.csv` | I rows status compared t149 with the nominal 1.30 ns; I column status "not screened" is outdated. Superseded by `audit_scalability.csv`. | calculation / outdated |
| `characterization/v2_architecture_comparison.csv` | I row: "rows_per_bitline_selected_timing 128" → 128 marginal, 64 with margin; the width limit (4 columns validated) is added in the summary, the CSV is kept as the historical selection record | outdated |

Historical results and failing runs are preserved unchanged (`validate_*_I2*.json`, `run1_vref050/`).
