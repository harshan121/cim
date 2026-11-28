# V2 physical-architecture study: literature review

This review covers the references named in the physical-architecture brief (R1–R12) and the additional papers from the preceding brief (A1–A5). For each one it states:
- what could actually be read;
- the evidence type;
- the mechanisms relevant to a two-row computational 6T SRAM in IHP SG13G2;
- where each mechanism is tested in this project.

**Access rule.** A paper is credited only with what was read. Most full texts are behind IEEE Xplore and were not available. Where only a bibliographic record or an abstract was read, the entry says so, and no circuit is reconstructed from it. That covers the Chen R-SA circuits of R1/R2: the variants studied here are our own designs, inspired by the concepts named in titles and abstracts.

**No numbers transferred.** No timing, voltage or energy value from any paper enters the SG13G2 models.

Evidence-type key:
- **Si**: fabricated silicon, measured.
- **PL**: post-layout simulation.
- **Sch**: schematic simulation.
- **Th**: theoretical proposal.
- **?**: the type could not be determined from what was read.

## 1. Summary table

| Ref | Paper | Read | Evidence |
|---|---|---|---|
| R1 | Chen et al., "Analysis and Optimization Strategies Toward Reliable and High-Speed 6T Compute SRAM", TCAS-I 2021, doi:10.1109/TCSI.2021.3054972 | nothing (no abstract retrieved) | ? |
| R2 | Chen, Zhao, Wang, Ha, "Analysis and Design of Reconfigurable Sense Amplifier for Compute SRAM With High-Speed Compute and Normal Read Access", TCAS-II 68(12):3503–3507, 2021, doi:10.1109/TCSII.2021.3123512 | bibliographic record | ? |
| R3 | Kandagatla et al., "Design of Energy Efficient and Low Voltage Reconfigurable Sense Amplifier for Compute SRAM With High-Speed Compute and Read Access", 2026, doi:10.1088/2631-8695/ae924b | **not found** by search | ? |
| R4 | Fragasse, Dupaix, Tantawy, James, Khalil, "Sense Amplifier Offset Cancellation and Replica Timing Calibration for High-Speed SRAMs", LASCAS 2018 (and the TCAS-I 66(6) 2019 journal analysis, doi:10.1109/TCSI.2019.2902102) | bibliographic records | ? |
| R5 | Wang et al., "A Reliable and High-Speed 6T Compute-SRAM Design With Dual-Split-VDD Assist and Bitline Leakage Compensation", TVLSI, doi:10.1109/TVLSI.2023.3243027 | table-of-contents listing (year/issue not confirmed) | ? |
| R6 | Jeloka, Akesh, Sylvester, Blaauw, "A 28 nm Configurable Memory (TCAM/BCAM/SRAM) Using Push-Rule 6T Bit Cell Enabling Logic-in-Memory", JSSC 51(4), 2016 | abstract-level record | Si (28 nm FDSOI, per abstract) |
| R7 | Wang, Wang, Eckert, Subramaniyan, Das, Blaauw, Sylvester, "A 28-nm Compute SRAM With Bit-Serial Logic/Arithmetic Operations for Programmable In-Memory Vector Computing", JSSC 55(1):76–86, 2020 | search excerpts; the open-access PDF fetch was rate-limited (HTTP 429) | Si (28 nm test chip, per excerpts) |
| R8 | Sridharan, Angizi, Cherupally, Zhang, Seo, Fan, "A 1.23-GHz 16-kb Programmable and Generic Processing-in-SRAM Accelerator in 65nm", ESSCIRC 2022, doi:10.1109/ESSCIRC55480.2022.9911440 | **full text** (NSF PAR) | Si (65 nm, 10 chips) + PL Monte Carlo of sense margins |
| R9 | Oh, Lin, Seok, "D6CIM ... Digital 6T-SRAM-Based Compute-in-Memory Macro Supporting 1-to-8b Fixed-Point Arithmetic in 28-nm CMOS", ESSCIRC 2023 (TCAS-I 73(7) 2026 journal version) | **full text** of the ESSCIRC version (NSF PAR) | Si (28 nm) + Monte Carlo (simulation) of upset margin |
| R10 | "A 28-nm 16-Kb SRAM Computing-in-Memory Macro With Dual Bitline Computing for Boolean Logic Operation and BWN MAC Operation", 2026 | **not found** by search | ? |
| R11 | "Split WL 6T SRAM-Based Bit Serial Computing-in-Memory Macro With High Signal Margin and High Throughput" | **not found**; only split-WL patents surfaced | ? |
| R12 | "8-Bit Precision 6T SRAM Compute-in-Memory Macro Using Global Bitline-Combining Scheme for Edge AI Chips" | **not found** under this title; a related NTHU paper was found ("...Segmented-Bitline Charge-Sharing Scheme for AI Edge Chips", abstract) | Si (28 nm 384 kb macro, per abstract), for the related paper only |
| A1 | Agrawal, Jaiswal, Lee, Roy, "X-SRAM", arXiv:1712.05096v2 / TCAS-I 2018 | **full text** (arXiv HTML) | Sch (45 nm PTM, 10 fF bitlines assumed, 30 mV σVt MC) |
| A2 | Chen, Zhao, Wang, Ha, "Analysis and Optimization of Sense Amplifier for Compute SRAM", APCCAS 2021 | abstract (the conference PDF holds only the abstract) | ? (55 nm, 8 Kb, "experimental results") |
| A3 | Biswas et al., CICC 2022 (6T CIM with reconfigurable SAR ADCs) | listing | ? |
| A4 | "Reconfigurable In-Memory Computing Using Standard 6T SRAM for BCAM, TCAM, Similarity Indexing, and Logic-in-Memory", JETCAS 2026 | abstract (aggregator) | ? |
| A5 | "A Low-Offset Sense Amplifier with Self-Adaptive Calibration and Dynamic Body-Biased Mitigation...", Micromachines 17(5):591, 2026 | search fragments (publisher refused automated access) | ? |

## 2. Papers read in full

### R8: processing-in-SRAM accelerator (65 nm, read-isolated 8T)

Mechanism (quotations from the text):
- **Charge sharing on the read bitline.** "The proposed PSRAM leverages the charge-sharing feature of the 8T SRAM cell on Read Bit-Line (RBL) ... to implement 2-input and 3-input Boolean logic between two or three selected rows in a single memory read cycle."
- **Discharge rate encodes the data.** "the discharged voltage value will be different if sampled at a preset frequency and VDD".
- **Three-reference logic sense amp.** A "re-configurable logic-SA" has "three sub-SAs with voltage references (VRef1 < VRef2 < VRef3)". These give OR3, MAJ and AND3. XOR3 comes from a 2:1 multiplexer controlled by MAJ, and the full adder comes from MAJ and XOR3.

Evidence:
- **Silicon.** A 128×128 macro in TSMC 65 nm. "off-chip voltage references are provided (VRef) to the SAs". "10 chips are tested", with the measured error-free Vref ranges reported per VDD (Table I).
- **Post-layout simulation.** The RBL sense margins were first checked with post-layout Monte Carlo in Spectre.

**Stated limitation.** "at lower voltages the maximum operating frequency is limited by the reduction of VRef ranges." The working reference window shrinks with supply, and the references are external.

**Relevance.** This is silicon evidence for the mechanism behind our SS failure. A fixed reference window narrows at low VDD, and the sampling instant is fixed by the clock. Read isolation (8T) removes the disturbance constraint we fight in 6T, at the cost of a larger cell and a single-ended read port. It stays our last fallback.

### R9: D6CIM (28 nm, digital 6T)

Organization (quotations from the ESSCIRC text):
- **Array.** A "128×128 6T SRAM array". "Each column contains eight sub-columns, each having 16 6T bitcells sharing a pair of LBL and LBLb. The LBLs are connected to a pair of global bitlines (GBL) via switches."
- **Split wordline.** "The even-numbered bitcells have WL1 (WL2) for the left (right) access transistors; the odd-numbered bitcells have WL2 (WL1) for the left (right)".
- **Static dual-wordline access.** It reads two cells per sub-column, one through LBL and one through LBLb, and "performs no precharge and uses low-swing signals on LBLs" (swing limited to VDD − Vth by the access device).
- **Readout.** Readout is single-ended into NOR gates, whose "PN ratio" is skewed "using high and low Vth (HVT, LVT) devices".
- **Upset risk.** "may increase the chance of read-upset since previous access can discharge LBLs to 0V". The authors argue it is acceptable because the access is single-ended and "each bitcell sees short LBL, shared by only 16 bitcells". They report an upset-margin Monte Carlo that stays positive "under the 12-σ worst case" (simulation).

**Evidence.** Silicon measurements (energy, compute density and weight density at 0.6 and 1.1 V) plus Monte Carlo simulation of the upset margin and the multiply delay.

**Relevance (architecture, not numbers).**
1. **16-cell local bitlines with global switches** are a physically demonstrated organization. This is candidate G and the segmented organization.
2. **Single-ended logic readout with threshold-skewed gates** replaces a reference-based sense amplifier on short bitlines. We test the SG13G2 equivalent with inverter readout, whose switching threshold we measured across PVT.
3. **Split wordlines,** one access device per wordline, turn "two-row" access into one cell per bitline. Each operand is then read single-ended without a two-cell fight on one bitline. In 6T this changes the cell wiring: two wordlines per row, with the same transistors but different area and routing. It is fallback step 6, not adopted.
4. **No MAC datapath.** D6CIM's adder trees and multiplication are application-specific and are not reproduced.

### A1: X-SRAM (45 nm PTM, schematic simulation)

The full text was read; quotations and the methodology are in the previous revision of this review.

- **Simultaneous activation.** X-SRAM avoids it in 6T because of "short-circuit paths". It uses sequential pulses that discharge each line to about VDD/2, read by two skewed differential sense amplifiers. The skew comes from "transistor sizing, threshold voltage, body bias". No value is given.
- **Mixed cases.** These need "V_diff close to 0 V to allow the asymmetry in the SA to determine the output".
- **Evidence and calibration.** Schematic only, with 30 mV σVt Monte Carlo. Global variation is assumed to be handled "by proper calibrations".

**Relevance.** The source of candidate B (asymmetric differential) and of the SEQ/STAG schedules (E2). We test simultaneous activation in SG13G2 instead of assuming it fails.

## 3. Papers known from records or abstracts only

**R1, R2, R3: Chen reconfigurable sensing line.**
- Only titles and bibliographic data were read (R3 was not found at all).
- The concepts named in the brief (SS-SA, AD-SA, R-SA, gated regeneration, bitline-connected internal-node precharge, output equalization) could not be checked against the papers.
- The April and December 2021 circuits could not be distinguished, because neither text was available.

The candidates are implemented as **our own** circuits and labelled that way:
- **SS-SA:** the V1 StrongARM.
- **AD-SA:** a StrongARM with deliberately unequal input-pair widths, in NMOS and PMOS-input variants (`spice/periphery/sense_amp_skew.spice`).
- **"R-SA":** symmetric for reads and skewed for compute, evaluated from the measured skew data. It is not a reproduction of Chen et al.

**A2 (APCCAS abstract).** "the asymmetric differential SA performs faster than the symmetric single-ended SA" (55 nm). The authors also propose a new precharge scheme. We test the speed claim in SG13G2 instead of adopting it.

**R4: Fragasse et al.** Bibliographic records only. Capacitive offset cancellation and replica timing are standard techniques. Our study evaluates:
- an idealized replica-timed sense enable from the measured envelopes;
- offset correction only conditionally.

**R5: dual-split-VDD and leakage compensation.** A listing only. Leakage compensation is evaluated only through the measured ratio of worst-case unselected leakage to selected-cell current on long bitlines (scalability screen).

**R6: Jeloka et al.** The abstract describes push-rule 6T cells used as CAM and SRAM, plus logic-in-memory, in 28 nm FDSOI silicon (a 64×64 BCAM at 370 MHz, 1 V). Later work cites it as the origin of bitline computing. This is the lineage of our candidate A, unmodified 6T with multi-row activation.

**R7: Wang et al. (Michigan compute SRAM).** From excerpts only:
- an 8T transposable bitcell with bit-serial arithmetic for 1–64-bit operands;
- a 28 nm IoT test chip with 8 banks of 16 kB.

This supports the bit-serial, banked, transposed organization that our ISA already assumes. Note that it uses 8T cells, not 6T.

**R10, R11, R12.** Not found under the given titles. Split-wordline 6T cells for bit-serial in-memory computing appear in patents. One states that the split wordline removes "the need for pulsed word lines or word-line under-drive to prevent read disturb". For R12, a related paper describes segmented local bitlines and global-bitline switches. That organization is covered by R9's full text, so nothing is attributed to R10–R12.

**A4 (JETCAS abstract).** A standard 6T array with modified periphery supports CAM, similarity and bitwise logic. It supports keeping the foundry-style cell.

**A5 (fragments).** Calibration and dynamic body bias. Independent NMOS body bias needs isolated p-wells, which this study has not verified for SG13G2, so body-bias schemes are excluded.

## 4. Mechanisms tested in this study

| Mechanism | Source | Where it is tested |
|---|---|---|
| Reduced-voltage simultaneous activation | R6 lineage, V1/V2 | E1, E4, full transient (candidate A) |
| Narrow pulse / early WL termination | R1 topic, A1 partial discharge | E1 latest-safe time, E2 pulse widths, E6 |
| Staggered / sequential pulses | A1 | E2 |
| Asymmetric differential sensing | A1, A2, R2 (concept) | E5 envelope analysis, `sa_skew.py` circuit sweep |
| Reconfigurable read/compute sensing | R2, R3 (concept) | analysis from the skew data; area/energy |
| Output equalization | R3 (concept) | analysis: V1 hysteresis = 0 mV (`sa_study`) |
| Shared single SA, two phases | brief | analytical cost + bitline retention from envelopes |
| Two-read local digital computation | R7, R9 | E7 envelopes + full-transient read costs |
| Short-bitline digital readout | R9 | inverter VM vs PVT + envelopes (candidate G) |
| Replica timing | R4 | idealized replica analysis on the 45-PVT envelopes |
| Leakage compensation | R5 | leakage / cell-current ratio on long bitlines |
| Read-isolated 8T | R7, R8 | fallback only |

Sources consulted (November 2026):
- full texts: the arXiv 1712.05096 HTML; the NSF PAR PDFs 10389143 (R8) and 10526026 (R9);
- abstracts and records: the APCCAS 2021 conference PDF; dblp/researchr records for R1, R2, R4, R6 and R9; NSF PAR and cvtisr records for R7; the computer.org listing for R5; aggregator abstracts for A4 and R12-related; MDPI fragments for A5.
