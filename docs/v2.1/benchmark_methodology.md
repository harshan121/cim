# V2.1 benchmark methodology

## 1. Matched conditions

| Condition | Value |
|---|---|
| Technology / models | IHP SG13G2, PSP103.6 (PDK commit `e73adb4`), deterministic |
| Supply / corner / temperature | the same point for every architecture compared (TT 1.2 V 27 °C unless stated) |
| Storage capacity | the same physical array (rows × columns) for I and B2; the same bit-cell devices (PD 0.30, PU 0.15, AX 0.15 µm) |
| Simultaneously processed values | one lane per column, all columns |
| Numerical precision, outputs | identical results, checked on the functional model for every architecture (`correct` column) |
| Data layout | bit-plane (vertical) resident; word-oriented arrival evaluated separately (§3) |
| Initial / final memory state | inputs in rows, results written back to rows (CAR results stay in CAR) |
| Operand / result retention | physical: B2 holds operand A in a real flip-flop (OPA); I holds results in RES |
| Control overhead | the same sequencer phase structure; the same control-buffer design per array width; ideal stimulus at the first buffer stage for both |
| Physical loading | the same wire parasitics (`characterization/parasitics.json`), the same wordline-driver type and sizing, the same precharge and SA devices |
| Timing | each architecture at its own minimum validated timing (B2: t_dev 14 and t_sa 25 at SS; I+: t_dev 26, t_sa 28); `conventional_baseline.md` |

## 2. Cost sources

| Item | Source | Label |
|---|---|---|
| per-command energy by component, latency (I_ref, I_lut, I+, B2) | V2.1 harness, instantiated arrays, TT (`characterization/v21_primitive_costs.csv`) | transistor-level measured |
| command stream | V2.1 functional model + kernels / graph mapper | functional (Python) |
| controller, timing generator, Vref / supply generation | not simulated (ideal sources) | **excluded**, stated |
| B1 (word SRAM + shared bit-parallel ALU) | B2 measured row read / write + measured synthesized registered ALU (V2 audit) | analytical from measured parts |
| B3 (banked conventional) | 2 × B2 measured read energy in one access time | analytical from measured parts |
| transpose buffer for word-oriented data | not modelled | stated |

**Never mixed silently.** Each row of a benchmark table carries its label. A comparison that involves B1 or B3 is marked partially analytical.

**Energy is reported by component:**
- cells, SA, precharge, row periphery (wordline drivers + row gates + predecoders);
- column computation (logic + carry + result select + operand mux);
- local state (latches), writeback, control distribution;
- controller: excluded;
- reference: the Vref pin;
- data-layout conversion.

## 3. Data-layout scenarios

| Scenario | Meaning |
|---|---|
| **resident** | operands already stored as bit-planes (one row per bit, one lane per column) |
| **word** | operands arrive as W-bit words. Converting one field of C lanes needs W row writes (after a transpose buffer, not modelled); reading a result field out needs W row reads. The extra commands are priced with the measured WRITE / READ costs (`word_layout_extra_*` columns). |

## 4. Reporting

For every workload and architecture:
- commands and their kinds;
- energy per vector and per lane;
- latency (no overlap between commands: the sequencer issues one command at a time, as the controller does);
- throughput (lanes per ns);
- the extra cost of the word layout.

Sustained throughput equals the latency-limited rate, because commands do not overlap. A banked or pipelined organization is discussed in `architecture_selection.md`, but not assumed.
