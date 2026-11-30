# Scalable digital SRAM-CIM: literature and transferable techniques

## Evidence levels

| Label | Meaning |
|---|---|
| **[P]** | Read in the primary text, with the section given. |
| **[Ab]** | Abstract or index-level information only; details not verified. |
| **[–]** | Not accessed. Nothing is claimed beyond the existence and topic of the work. |

No numbers below are invented. Where a statement could not be checked against the primary text, it is marked.

Access record, 2026-11-30:

| Work | Access |
|---|---|
| Wang et al., JSSC 2020 | primary PDF (author copy, NSF PAR) |
| Jeloka et al., JSSC 2016 | abstract and index only |
| Amrutur & Horowitz, JSSC 1998 | abstract and index only |
| Compute Caches (HPCA 2017), Neural Cache (ISCA 2018), Duality Cache (ISCA 2019) | abstract and index only |
| Crow, OpenRAM delay-based control (thesis, 2023) | abstract only |
| SIMDRAM (arXiv 2105.12839) | title / topic only |

## 1. Directly relevant: a fabricated programmable bit-serial compute SRAM

**Wang, Wang, Eckert, Subramaniyan, Das, Blaauw, Sylvester, "A 28-nm Compute SRAM With Bit-Serial Logic/Arithmetic Operations for Programmable In-Memory Vector Computing", IEEE JSSC 55(1), 2020 [P]**

### Organization (Sec. II)
- "Each CRAM bank consists of four 128×256 arrays." A 16 kB bank has 256 horizontal compute bitlines (CBLs) that compute in parallel.
- "The computing logic is shared between the arrays on the left and right and takes 4.5% of the CRAM bank area."
- "The instruction decoder and controller in the middle of the bank, shared by all four arrays … occupy 5.2% of the bank area."

### Bit cell (Sec. III-A)
- 8T transposable cell: compute uses vertical compute wordlines and horizontal compute bitlines; normal access uses horizontal wordlines and vertical bitlines.
- 0.782 µm² with logic-rule devices; 0.543 µm² with push-rule devices, which is "3.5× larger than a standard 6T cell (0.157 µm²)".
- Two operands sit on the same compute bitline and are read by activating two compute wordlines together.
- A separate supply rail for the compute-wordline drivers allows wordline underdrive against read disturb.

### Compute cycle (Sec. III-B)
- One instruction per cycle: precharge, simultaneous activation of the two compute wordlines, pseudo-differential sense amplifiers at both ends, near-memory logic (NOR / XOR, sum, carry).
- Then "near the end of the cycle", writeback to the destination and the carry-latch update.
- A **Tag latch is the writeback-driver enable** (conditional execution).
- An N-bit add takes N + 1 cycles.

### Timing semantics (Sec. V)
- 475 MHz at 1.1 V, i.e. 2.1 ns per compute cycle including writeback.
- "The baseline memory clock frequency is 1.2× faster than the CRAM, because it does not have the write-back and latch-update phases in each cycle."
- **Writeback and latch update are budgeted inside one fixed clock cycle.** Completion of an instruction is the clock edge, and the latch-update phase has its own reserved time within the cycle.
- Not stated in the text I read: how the internal phases (precharge, wordline, SAE, latch update) are generated within the cycle, i.e. delay chains or replica. I extracted no figure-level timing.

### Relevance to us
- **Precedent for 256 parallel lanes per bank with one central controller.** Peripherals are shared between two arrays, the controller sits in the middle, and the overhead is 4.5% + 5.2% of bank area.
- **Precedent for the TAG-as-write-enable** and carry-latch organization we use.
- **Difference:** their two-operand access uses an 8T transposable cell (≈ 3.5× a push-rule 6T). Our split-wordline 6T avoids that cell-area cost. Its feasibility at the circuit level rests on R2 below and on our own simulations, not on this paper.
- **Contract:** the completion contract we lack is explicit in their design: the latch-update phase is part of the fixed cycle.

## 2. Split-wordline / push-rule 6T logic-in-memory

**Jeloka, Akesh, Sylvester, Blaauw, "A 28 nm Configurable Memory (TCAM/BCAM/SRAM) Using Push-Rule 6T Bit Cell Enabling Logic-in-Memory", IEEE JSSC 51(4), 2016 [Ab]**

- Abstract-level claims: a BCAM / TCAM using standard push-rule 6T cells (2–5× array area reduction compared with 10T / 16T CAM cells), reconfigurable as SRAM.
- The VLSI 2015 precursor reports a 64 × 64 (4 kb) BCAM at 370 MHz, 1 V, 0.6 fJ/search/bit.
- Not verified here: the split-wordline mechanism details, the logic-in-memory timing, and the worst-case operand patterns. Primary text needed.

**Relevance:** silicon precedent that 6T push-rule cells support multi-row activation for search and logic at 64 columns. Exactly how this transfers to our split-wordline two-operand read is unverified until the text is read.

## 3. In-cache bit-serial architectures (architecture level)

| Work | What it shows | Level |
|---|---|---|
| Aga et al., "Compute Caches", HPCA 2017 | bitline computing in cache sub-arrays (copy, zero, XOR, compare, search); operand locality: operands must share bitlines, so placement is constrained | [Ab] |
| Eckert et al., "Neural Cache", ISCA 2018 | bit-serial arithmetic on transposed data in cache SRAM arrays; reported overhead "7.5% for each 8KB array"; an 8T-based transpose unit; throughput claims vs CPU / GPU (arXiv and ISCA versions differ in the power figures) | [Ab] |
| Fujiki, Mahlke, Das, "Duality Cache", ISCA 2019 | SIMT programming model and compiler on in-cache bit-serial compute, including floating point | [Ab] |
| SIMDRAM (arXiv 2105.12839) | bit-serial SIMD in **DRAM** (multi-row activation in DRAM subarrays). Mechanism DRAM-specific; not transferable at circuit level | [–] |

**Relevance:**
- These establish the programming model: transposed layout, bit-serial SIMD, tag-conditional execution, and the need for operand alignment (our `benchmark_methodology.md` §3 transposition costs).
- They operate on **many small arrays in parallel**, not on one very wide array. That is the architectural form of subarray partitioning (§5, G5).
- None of the abstracts states the per-column peripheral timing contract.

## 4. Timing generation

### Amrutur & Horowitz, "A Replica Technique for Wordline and Sense Control in Low-Power SRAMs", JSSC 33(8), 1998 [Ab]
- Replica bitlines and replica cells generate the wordline-off and sense-enable timing, tracking the bitline delay across supply and threshold variation.
- Two chips: bitline-capacitance ratioing (1.2 µm, 8 kB) and cell-current ratioing (0.35 µm, 2 kB).
- **Solves:** sense timing that tracks cell current and bitline capacitance.
- **Does not address:** peripheral register timing (logic, clock distribution, clk → Q). A replica bitline would not track the failure we observed, which is distribution plus register delay.

### OpenRAM; Crow, "Delay-Based SRAM Control Logic in OpenRAM", 2023 [Ab]
- OpenRAM's default control uses replica-bitline timing. The thesis adds an inverter-delay-chain option, to simplify porting to new PDKs.
- Patent literature found in the same search states the usual trade-off: a replica bitline tracks PVT better than an inverter chain. Delay chains are used to set margins.
- Not verified: OpenRAM's exact phase generation. The repository source would need to be read.

**Relevance:**
- Our command phases are currently generated by an ideal tick sequencer. A physical design needs a phase generator.
- For **sense** timing, a replica path (bitline-tracking) is the established solution.
- For **local-transfer / register** timing, the relevant delay is buffer + flip-flop. A delay chain built from the same buffers and the same flip-flop type tracks it by construction (same devices, same PVT). This is a design inference, not a literature claim.

## 5. Physical organization and sizing (established methods)

| Method | Source | Use here |
|---|---|---|
| Logical effort, stage effort ≈ 3–4, stage count ln F / ln f | Sutherland / Sproull / Harris (textbook); Amrutur & Horowitz decoder work [–] | applied with **measured** C_in and FO4 (`char21`) |
| Hierarchical / divided wordline and partitioning | Amrutur & Horowitz, "Speed and Power Scaling of SRAMs" (JSSC 2000) [–] | subarray partitioning (G5) |
| Elmore delay, buffer insertion, Van Ginneken | Wu & Guthaus SRAM wordline buffer insertion [–] | the wire RC in our model is < 1 % of the delay, so repeater insertion is not the lever today (`physical_scaling_model.md`) |
| Pulsed latches, shared pulse generators | Lee / Paik / Shin, ICCAD 2008 [–] | our registers are edge-triggered master-slave, not pulsed latches; pulse width matters only for min high / low (≥ 120 ps at SS, measured) |

## 6. Translation into design alternatives

| Technique | Problem it solves | Applicable to split-WL 6T I+? | Overhead | Silicon evidence | Change required |
|---|---|---|---|---|---|
| Fixed cycle with a reserved latch-update phase (Wang 2020) | completion is a defined event | yes: command contract (G0 / C0) | none in area; latency = budgeted phase | yes [P] | schedule: launch earlier, explicit post-capture phase |
| Central controller, peripherals shared between two arrays (Wang 2020) | controller and peripheral area amortized; each array half-width | partly: sharing column logic between two half-arrays requires time-multiplexing or a mirrored column pair | mux / wiring | yes [P] | G5 / G7 study |
| Many small arrays in parallel (Neural / Duality Cache) | limits per-array control fan-out and bitline / wordline length | yes | per-array decoders, peripherals, controller copies or a shared controller with a broadcast | architecture studies on cache arrays [Ab] | G5 |
| Replica-bitline sense timing (Amrutur 1998) | PVT-tracking SAE | yes, for sensing; not for the register-transfer failure | replica column | yes (1998 chips) [Ab] | future (C8) |
| Delay-chain phase generation (OpenRAM option) | physical phase generator | yes | one chain per phase (per macro or per group) | OpenRAM-generated macros (not verified here) | G3 / C6 |
| Logical-effort retapering | delay of high-fan-out nets | yes | small | standard practice | G1 (measured: limited gain, see `physical_scaling_model.md`) |
| Repeaters / buffer insertion | long-wire RC | not needed at 64–256 columns with the present wire model | – | – | re-evaluate with extracted parasitics |
