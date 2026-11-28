# Research references

Bibliographic details were checked against public sources on 2026-11-27, except where marked *to confirm*. Each "relevance" note says only what V0 takes from the work. V0 does not reproduce any of these architectures.

1. **Neural Cache: Bit-Serial In-Cache Acceleration of Deep Neural Networks.** C. Eckert, X. Wang, J. Wang, A. Subramaniyan, R. Iyer, D. Sylvester, D. Blaauw, R. Das. ISCA 2018.
   *Relevance:* operands stored transposed (vertical bit planes), bit-serial arithmetic in SRAM sub-arrays, one carry and one tag latch per bitline, and a logical shift done by address mapping. These are the basis of V0's array layout and column unit.

2. **A 28-nm Compute SRAM With Bit-Serial Logic/Arithmetic Operations for Programmable In-Memory Vector Computing.** J. Wang et al. (Univ. of Michigan). IEEE JSSC, vol. 55, no. 1, 2020.
   *Relevance:* silicon evidence for activating two wordlines to get AND/NOR on BL/BLB, with peripheral logic deriving the other functions and a full adder. V0's sensing contract is modelled on this. Its 8T/transposable cell choice is one reason V0 does not assume 6T.

3. **Colonnade: A Reconfigurable SRAM-Based Digital Bit-Serial Compute-in-Memory Macro for Processing Neural Networks.** H. Kim, T. Yoo, T. T.-H. Kim, B. Kim. IEEE JSSC, vol. 56, no. 7, 2021.
   *Relevance:* configurable operand precision in a digital bit-serial macro. V0 makes width a kernel parameter rather than a fixed feature of the hardware.

4. **PIMSAB: A Processing-In-Memory System with Spatially-Aware Communication and Bit-Serial-Aware Computation.** A. Arora, J. Weng, S. Ma, T. Nowatzki, L. K. John. arXiv:2311.11384 (2023). A journal version appeared in ACM TACO (2025); its full author list is *to confirm*.
   *Relevance:* shows that reduction and inter-array communication costs dominate unless modelled explicitly. V0 therefore leaves out cross-column operations and does not count them as free.

5. **CiMLoop: A Flexible, Accurate, and Fast Compute-in-Memory Modeling Tool.** T. Andrulis, J. S. Emer, V. Sze. ISPASS 2024.
   *Relevance:* keeps the architecture separate from circuit-level energy and area models. V0's counters are action counts that could later feed such a model. They are not energy or cycle numbers.

6. **A flexible digital compute-in-memory chip for edge intelligence (FLEXI).** A. Yan et al. (Tsinghua Univ.). *Nature* 649, 1165–1171 (2026). doi:10.1038/s41586-025-09931-x.
   *Relevance:* a dynamically reconfigurable digital CIM architecture (on LTPS flexible substrates). It supports V0's choice to keep one programmable functional layer independent of the device technology.

7. **FlexSpIM: An Event-Based Digital Compute-In-Memory Accelerator with Flexible Operand Resolution.** N. Chauvaux, A. Kneip, C. Posch, K. Makinwa, C. Frenkel. arXiv:2410.23082; ISCAS 2025 (doi:10.1109/ISCAS56072.2025.11043507). Extended version: arXiv:2609.08446.
   *Relevance:* operand resolution chosen at bit granularity inside a 6T CIM array, and stateful (membrane-potential) updates in memory. These are future targets for V0's configurable-width planes and masked in-place updates.

8. **Improved Simulation of Stabilizer Circuits.** S. Aaronson, D. Gottesman. Phys. Rev. A 70, 052328 (2004).
   *Relevance (future only):* the stabilizer tableau is a GF(2) bit matrix updated by row XORs, plus phase bookkeeping. This maps onto XOR, writeback and masking, but it also needs row-to-row data movement that V0 lacks.

9. **A 28 nm Configurable Memory (TCAM/BCAM/SRAM) Using Push-Rule 6T Bit Cell Enabling Logic-in-Memory.** S. Jeloka, N. B. Akesh, D. Sylvester, D. Blaauw. IEEE JSSC, vol. 51, no. 4, 2016 (*details to confirm*).
   *Relevance (V1):* an early demonstration of logic from activating two rows on 6T cells, using wordline underdrive to limit read disturbance. V1 uses the same knob (VWL) and characterizes it on SG13G2.

10. **IHP SG13G2 Open PDK.** IHP-Open-PDK (github.com/IHP-GmbH/IHP-Open-PDK), PSP 103.6 compact models, and the SG13G2 process specification.
   *Relevance (V1):* the device models, corners, mismatch models and operating limits behind every V1 simulation (docs/spice_env.md).

11. **BLADE: An in-Cache Computing Architecture for Edge Devices.** W. A. Simon, Y. M. Qureshi, M. Rios, A. Levisse, M. Zapater, D. Atienza. IEEE Transactions on Computers, 2020 (*volume and pages to confirm*).
   *Relevance (V2):* short local bitlines, each with its own compute periphery, to limit bitline capacitance and disturbance in 6T bitline computing. V2 uses this idea only as a scaling strategy (16-row local segments). It does not implement the cache hierarchy.

12. **Consecutive short wordline activation for 6T bitline computing** (EPFL ESL group, same authors as 11; *exact publication to confirm*).
   *Relevance (V2):* the "activate the source rows one after another" alternative. V2 compares it with simultaneous underdriven activation on the same macro (`scripts/v2/alt_compare.py`).

## Principles adopted in V0

Bit-serial computation; vertical bit planes; programmable Boolean functions derived from two sensed signals; per-column carry and tag latches; computation between stored operands; local writeback; configurable precision; reduction and communication costs made explicit; functional model kept separate from physical implementation.
