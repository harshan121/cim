# V2.3 sense-amplifier literature: verified references and what we take from them

**Status, 2026-12-02.**

**How each item was checked.** Every bibliographic record below was checked against the Crossref record of its DOI (`api.crossref.org/works/<doi>`). Each abstract was checked against the OpenAlex record (`api.openalex.org/works/doi:<doi>`).

**Full texts.** We read the full text of X-SRAM only (arXiv 1712.05096, read in the V2 review, [v2_research.md](../v2_research.md)). Every other paper is paywalled. The one open-access paper (Kandagatla et al., IOP) could not be fetched: the publisher returned an error page on 2026-12-02.

**Figure numbers.** The figure numbers in the brief (Chen TCSI Figs. 7–11 and 15–18, Wang Fig. 9) could not be checked against the papers. We do not quote circuit details from figures we have not seen.

**Consequences for the implementation:**
- every V2.3 circuit that follows a paper's concept is labelled **paper-inspired (our own circuit)**, not a reproduction;
- a performance value is quoted only where an abstract states it;
- values that appear only in the brief are marked **[brief, unverified]**.

## 1. Verified bibliography

| ID | Reference | Verified record | Source read |
|---|---|---|---|
| C1 | J. Chen, W. Zhao, Y. Wang, Y. Ha, "Analysis and Optimization Strategies Toward Reliable and High-Speed 6T Compute SRAM" | IEEE TCAS-I, vol. 68, no. 4, pp. 1520–1531, Apr. 2021. DOI 10.1109/TCSI.2021.3054972 | abstract |
| C2 | J. Chen, W. Zhao, Y. Wang, Y. Ha, "Analysis and Design of Reconfigurable Sense Amplifier for Compute SRAM With High-Speed Compute and Normal Read Access" | IEEE TCAS-II, vol. 68, no. 12, pp. 3503–3507, Dec. 2021. DOI 10.1109/TCSII.2021.3123512 | abstract |
| C3 | J. Chen, W. Zhao, Y. Wang, Y. Ha, "Analysis and Optimization of Sense Amplifier for Compute SRAM", APCCAS 2021 | no Crossref record found; the conference PDF holds the abstract only (V2 review) | abstract |
| X | A. Agrawal, A. Jaiswal, C. Lee, K. Roy, "X-SRAM: Enabling In-Memory Boolean Computations in CMOS Static Random Access Memories" | IEEE TCAS-I, vol. 65, no. 12, pp. 4219–4232, Dec. 2018. DOI 10.1109/TCSI.2018.2848999; arXiv 1712.05096 (Dec. 2017) | full text (arXiv) |
| J | S. Jeloka, N. B. Akesh, D. Sylvester, D. Blaauw, "A 28 nm Configurable Memory (TCAM/BCAM/SRAM) Using Push-Rule 6T Bit Cell Enabling Logic-in-Memory" | IEEE JSSC, vol. 51, no. 4, pp. 1009–1021, Apr. 2016. DOI 10.1109/JSSC.2016.2515510 | abstract |
| W | Y. Wang, S. Zhang, Y. Li, J. Chen, W. Zhao, Y. Ha, "A Reliable and High-Speed 6T Compute-SRAM Design With Dual-Split-VDD Assist and Bitline Leakage Compensation" | IEEE TVLSI, vol. 31, no. 5, pp. 684–695, May 2023. DOI 10.1109/TVLSI.2023.3243027 | abstract |
| K | P. Kaur, A. Kaur, "A Fully Reconfigurable Low Offset Asymmetric Sense Amplifier Implementing Multiple Logic Gates for In-Memory Computing" | IEEE TCAS-I, vol. 73, no. 6, pp. 3813–3824, Jun. 2026. DOI 10.1109/TCSI.2025.3644033 | abstract |
| KD | R. K. Kandagatla, E. Aare, S. R. P S, J. C. N. V, V. V. Madhuri, C. H. Chowdary, "Design of energy efficient and low voltage reconfigurable sense amplifier for compute SRAM with high-speed compute and read access" | Engineering Research Express, vol. 8, no. 15, art. 155329, 2026 (issued 2026-08-01). DOI 10.1088/2631-8695/ae924b | abstract (full text unreachable) |
| RZ | B. Razavi, "The StrongARM Latch [A Circuit for All Seasons]" | IEEE Solid-State Circuits Magazine, vol. 7, no. 2, pp. 12–17, 2015. DOI 10.1109/MSSC.2015.2418155 | record; standard textbook content |
| SC | D. Schinkel, E. Mensink, E. Klumperink, E. van Tuijl, B. Nauta, "A Double-Tail Latch-Type Voltage Sense Amplifier with 18ps Setup+Hold Time" | ISSCC 2007 Dig. Tech. Papers, pp. 314–605. DOI 10.1109/ISSCC.2007.373420 | record; standard textbook content |

**Brief corrections:**
- The Kaur and Kaur paper appeared in TCAS-I vol. 73 (2026); its DOI carries a 2025 suffix.
- Wang et al. is a TVLSI **2023** paper in 28 nm CMOS.

## 2. What each source states (abstract wording) and what it means for us

### C1: Chen et al., TCAS-I 2021 (primary)

**Stated** in the abstract:
- **The problem.** With several wordlines accessed simultaneously, "a short-circuit path will likely incur dynamic read disturbance and generate extra direct current".
- **The disturbance finding.** The disturbance "can be efficiently avoided by maintaining the bitline voltage at a high level".
- **The sense amplifier.** A reconfigurable SA "able to achieve fast and reliable sensing when the bitline voltage level is high for the compute access".
- **The wordline control.** An "adaptive wordline control scheme that keeps the bitline voltage at a high level".
- **The result.** Validated in 55 nm CMOS and "19% faster than the state-of-the-art design using an advanced 28nm FDSOI technology".

**Not verified:**
- 935 MHz peak, 4 Kb, ≈ 0.012 mm², 2,000-point Monte Carlo [brief, unverified];
- figure numbers;
- the transistor-level circuit.

**Relevance to us.** C1's disturbance mechanism is the conventional two-cells-on-one-line fight (both access devices of a mixed pair on the same bitline). Our split-wordline I+ cell connects **one** cell to each line. A disturbance mechanism of that kind therefore does not arise, and the V2.2 measured disturb is 0.107 V at 16 × 64 SS (full array).

What transfers is the sensing side, which we test directly in Phase A:
- the bitline must stay high;
- the window is bounded early and late;
- the mixed operands must resolve deterministically;
- the WL is terminated adaptively.

### C2: Chen et al., TCAS-II 2021 (R-SA)

**Stated** in the abstract:
- Neither the symmetric single-ended SA (SS-SA) nor the asymmetric differential SA (AD-SA) "can support a high-speed compute access and normal read access at the same time".
- "AD-SA requires a smaller bitline voltage difference than that of SS-SA, but it is still relatively large."
- The R-SA "can dynamically reconfigure its circuits in a compute access or in normal read access".
- Against the state of the art, access delay falls by 17 % (compute) and 45 % (normal read) and access energy by 9 %, in an 8 Kb compute SRAM in 55 nm.

**Relevance.**
- Our S0 (I+) is an SS-SA.
- Our S1 is an AD-SA.
- Our S2 is an R-SA: balanced input pair for read, an extra parallel input finger switched in for compute. It is **paper-inspired**, because the C2 circuit itself was not available.

### C3: Chen et al., APCCAS 2021

The abstract (V2 review) states that "the asymmetric differential SA performs faster than the symmetric single-ended SA" (55 nm). It also proposes a new precharge scheme, whose details are not available.

### X: Agrawal et al., X-SRAM (full text read)

**What the paper does:**
- In 6T, X-SRAM avoids simultaneous two-row activation because of "short-circuit paths".
- It uses sequential pulses that discharge each line to about VDD/2.
- The lines are read by two skewed differential SAs. The skew comes from "transistor sizing, threshold voltage, body bias"; no value is given.
- The mixed cases need "V_diff close to 0 V to allow the asymmetry in the SA to determine the output".

**Limits:** schematic results only, in 45 nm PTM, with a 30 mV σVt Monte Carlo. Global variation is assumed to be handled "by proper calibrations". The decoupled-read 8T and 8⁺T bitcells' stability results do not transfer to our 6T cells.

**Relevance.** X-SRAM is the starting point for S1: a fixed skew by input-pair width, two oppositely skewed amplifiers for AND and NOR, and XOR = NOR(AND, NOR).

### J: Jeloka et al., JSSC 2016

**Stated:**
- Push-rule 6T cells serve as BCAM / TCAM and SRAM.
- The memory computes "AND" and "NOR" on two or more stored words.
- A 64 × 64 (4 kb) BCAM runs at 370 MHz at 1 V with 0.6 fJ/search/bit.
- A 64-bit logical operation runs at 787 MHz at 1 V, in 28 nm FDSOI.

**Relevance.** S5 lineage: single-ended compute sensing combined with balanced differential read. Our I+ already shares one SA pair between compute (single-ended against Vref) and read (V2.1 `read_single`: one port, single-ended). S5's own question is therefore whether the **read** path should become balanced-differential. We answer it in the S2 / S5 comparison.

### W: Wang et al., TVLSI 2023

**Stated:**
- A dual-split-VDD (DSV) assist against compute-access disturbance.
- A "leakage-compensated asymmetrical differential sense amplifier (LCAD-SA)".
- A DSV-assisted column-wise write.
- 28 nm CMOS, **1.18 GHz** peak operating frequency, 2.36× throughput over the state of the art.

**Relevance:**
- The DSV assist is not reproduced: our split-WL cell has no two-cells-on-one-line disturbance to assist.
- Pseudo-reference sensing uses the non-sensed line as the reference. In our split-WL architecture this applies **natively** to single-row accesses: OPR and READ use the right port only, so BL stays precharged and is a natural pseudo-reference for BLB (S6).
- Leakage compensation is evaluated only against measured leakage. V2 found at least 13,000 unselected cells per cell current. In Phase A the 10-class leak droop is measured directly; see [v23_differential_waveform_feasibility.md](v23_differential_waveform_feasibility.md).

### K: Kaur and Kaur, TCAS-I 2026

**Stated:**
- A low-offset asymmetric SA (LO-ASA) uses "a single capacitor to reduce the offset introduced by the input transistors".
- The resulting SA "becomes asymmetric" and implements NOR / OR / AND / NAND / XNOR / XOR.
- One LO-ASA per column in a 128 × 128 SRAM, UMC 65 nm, 1.2 V.
- Worst-case offset σ: 12.2 mV for a conventional current-latch SA, 9.1 mV for the LO-ASA, from 1,000 Monte Carlo runs.
- Yields of 99.7 / 100 / 99.6 % (NOR/OR, AND/NAND, XNOR/XOR).
- PDP of 5.2 / 9.5 / 26 fJ.

**Relevance.**
- The ≈ 25 % σ reduction comes with **one SA per column**, so XOR needs more than one evaluation; that is our reading of the abstract (it names XNOR/XOR with one LO-ASA per column).
- Our AND + NOR in parallel would need two compensated SAs per column, each with a capacitor and an auto-zero phase. The auto-zero phase lengthens the sense cycle unless it overlaps precharge.
- S4 is therefore conditional: it is pursued only if Phase E shows random offset is the limiting term (§8 of the results report).

### KD: Kandagatla et al., Eng. Res. Express 2026

**Stated:**
- An R-SA "with output offset cancellation", in 45 nm.
- The technique "equalizes the sense amplifier outputs during the precharge phase, effectively suppressing mismatch-induced offset".
- Compute delay 259 → 200 ps, read delay 218 → 170 ps.
- Energy −46 % (compute) and −65 % (read).
- Minimum bitline difference 140 → 40 mV (compute) and 100 → 35 mV (read).

**Assessment, as asked by the brief.** Equalizing the **outputs** during reset removes residual output-node imbalance: memory of the previous decision, or hysteresis.

It cannot cancel input-referred **transistor** mismatch. In a StrongARM the input-pair ΔVth appears as an input-referred offset whatever the reset state, because offset correction needs the mismatch stored somewhere: a capacitor, a trim, or a calibration. Unless the paper's "equalization" stores a sample of that mismatch, which the abstract does not describe, the claimed drop in minimum bitline difference is not a mismatch cancellation.

We test this directly:
- **V2 already measured the V1 StrongARM hysteresis at 0 mV** ([v2_research.md](../v2_research.md), output-equalization row). Output equalization therefore has nothing to remove in our SA.
- The S3 output-equalization variant is characterized with mismatch Monte Carlo ([v23_reconfigurable_sa_results.md](v23_reconfigurable_sa_results.md) §5).

### RZ, SC: comparator fundamentals

**StrongARM (Razavi):**
- Regeneration time constant τ ≈ C/gm of the cross-coupled pair.
- Input-referred offset is dominated by the input pair (ΔVth plus β-mismatch × Vov/2) and partly by the latch.
- Kickback: the drain swing of the input pair couples through Cgd to the inputs, which here are the bitlines.
- The input common mode must keep the input pair in saturation at the start of evaluation, so an NMOS input pair needs VCM well above Vtn.
- Intentional skew through a W ratio r gives a static threshold of about (√r − 1)·Vov. Vov depends on VCM and on the corner, so **the skew moves with common mode and PVT**. V2 measured this in SG13G2 (`results/v2/premc/sa_skew.json`, §3 below).

**Double-tail (Schinkel):**
- The input stage and the latch have separate tails: the input pair integrates on the fi nodes, and a separate latch tail regenerates.
- This gives lower kickback (the input pair's drains do not swing rail-to-rail through the latch) and operation at low supply.
- The cost is one more clock phase (the inverted clock for the latch tail) and more devices.

**Relevance:** S7 is a candidate if kickback onto a held bitline turns out to limit S1 / S2.

## 3. Prior SG13G2 evidence in this repository (reused, not re-simulated)

**V2 skewed StrongARM, isolated amplifier** (`scripts/v2/sa_skew.py`, `results/v2/premc/sa_skew.json`):
- nominal devices;
- static decision threshold T against input common mode, 0.15–1.05 V;
- NMOS-input and PMOS-input variants;
- input-width ratios 1 / 1.5 / 2 / 3 / 4.

Measured T (mV) of the NMOS-input variant:

| ratio | CM 0.45 | 0.60 | 0.75 | 0.90 | 1.05 V | corner |
|---|---|---|---|---|---|---|
| 1 : 1.5 | 35 | 25 | 35 | 45 | 55 | SS |
| 1 : 2 | 45 | 55 | 55 | 65 | 85 | SS |
| 1 : 2 | 55 | 45 | 65 | 75 | 95 | TT |
| 1 : 2 | 55 | 65 | 85 | 95 | 115 | FF |
| 1 : 3 | 75 | 75 | 75 | 95 | 115 | SS |
| 1 : 4 | 90 | 85 | 85 | 105 | 125 | SS |

**At CM 0.15–0.30 V the threshold is erratic,** taking values between −55 and +95 mV. The PMOS-input variant fails above CM 0.75 V at SS (T up to 475 mV, or unresolved).

**Consequences:**
1. With the NMOS input, the intended threshold moves by about **±30 mV** over the PVT and common-mode range that compute sensing visits. That is part of the guard and a large one.
2. The **PMOS-input** skew is not usable near VDD, which is where our lines start.

**V2 decision.** Asymmetric differential sensing was rejected for the conventional two-row cell (architecture A), on an envelope analysis: about 110 mV tolerable against about 145 mV needed. It was **not** evaluated for the split-wordline cell (I), which V2 then selected.

The split-wordline cell changes the signal picture, as shown in Phase A:
- one cell per line;
- the 10 class has both lines undischarged, so D ≈ 0 exactly;
- single-row accesses offer a natural pseudo-reference line.

## 4. Fair comparison with the reported CSRAMs

| | C1 Chen 2021 | W Wang 2023 | J Jeloka 2016 | This work (I+ / V2.3 candidates) |
|---|---|---|---|---|
| Technology | 55 nm CMOS | 28 nm CMOS | 28 nm FDSOI | IHP SG13G2 130 nm (LV thin-oxide devices only, no LVT/HVT choice) |
| Supply | not in abstract | not in abstract | 1 V | 1.08 / 1.2 / 1.32 V (SS / TT / FF) |
| Reported speed | "19 % faster" than a 28 nm FDSOI design; 935 MHz [brief, unverified] | 1.18 GHz peak operating frequency | 370 MHz BCAM, 787 MHz logic | ≈ 250 MHz primitive (4.0 ns sense command, 16 × 64, SS, full-array simulation) |
| Operation | Boolean compute read plus normal read | in-memory logic, search, write | BCAM / TCAM search, AND / NOR | programmable 2-input Boolean (all 16 functions), bit-serial add / sub / compare, RES / CAR / TAG, masked writeback |
| Bitcell | 6T, simultaneous multi-row | 6T plus dual-split-VDD assist | push-rule 6T | 6T with split wordline (one access device per WL) |
| Evidence | silicon? (abstract: "validated … experimental results") | implemented in 28 nm (abstract) | silicon | schematic SPICE: reduced columns, then full arrays (16 × 64, 32 × 64), no layout, no silicon |

**Technology scaling.** Normalizing by FO4 delay, roughly proportional to feature size at constant voltage headroom, 55 nm → 130 nm is about 2.4× and 28 nm → 130 nm about 4.6×.

At equal architecture:
- Chen's 935 MHz [unverified] would correspond to about 390 MHz;
- Wang's 1.18 GHz to about 255 MHz.

These normalizations are indicative only. The macros differ in array size, function, timing method (adaptive WL against our fixed ticks) and evidence level (silicon against schematic).
