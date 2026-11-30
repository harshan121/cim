# First physical-design experiment: control-distribution test structure (SG13G2)

**Status:** plan only. No custom layout has been started (instruction). Labels as in `timing_closure_validation.md`, plus:
- **[PDK-doc]**: IHP process specification rev 1.2, layout rules, read from the local PDK (`libs.doc/doc`);
- **[PDK-ref]**: IHP SRAM macro GDS / LEF (`libs.ref/sg13g2_sram`).

## 1. Why this structure first

The schematic study showed that **interconnect, not devices, decides the wide-array question**:
- at 256 columns the existing tree passes with the schematic wire model;
- it fails with plausible extra wire C: the pulse narrows below the 290 ps SS minimum at C × 1.5, and collapses at C × 2.5 [M-red].

The wire model used so far is an estimate: 0.44 Ω/µm, 0.15 fF/µm, 2.4 µm column pitch.

The PDK bounds it [PDK-doc, A, `scripts/v21/ctrl/wire21.py`]:

| Quantity | Model | PDK-bounded range | Verdict |
|---|---|---|---|
| Column pitch | 2.4 µm | **2.81 µm** (IHP 6T bitcell pitch, measured from the macro GDS [PDK-ref]) | +17 % wire length per column |
| R per µm (Metal2–5) | 0.44 Ω/µm | 0.15 (0.6 µm wide) … 0.72 Ω/µm (min width, max sheet resistance, −56 nm CD) | **R is bounded: ×0.4 … ×1.9 (with pitch).** The ×3 and ×10 study cases are not physical for drawn wires. Vias and contacts are not included |
| C per µm | 0.15 fF/µm | 0.115 (isolated) … 0.41 (dense, quiet neighbours) … 0.59 fF/µm (dense, Miller 2) [A: Sakurai–Tamaru on the PDK stack] | **C is the open quantity: ×0.9 … ×4.6.** The process spec gives area capacitance only (68 aF/µm² between layers), no lateral coupling |

So the test structure must above all **measure C (and R including vias) of the control trunk and branches in a realistic column environment.**

A full SRAM macro is not needed for that. The control nets see:
- the column pitch;
- the crossing and parallel routing of the array (bitlines, wordlines, power);
- their own loads.

All three can be reproduced in a slice.

## 2. Test structure ("CTS-256")

| Block | Content | Purpose |
|---|---|---|
| Global driver | G1 two-stage chain (NMOS 1.2 / 6.4 µm, PMOS ratio as `cbuf`), from the `scal21 gle_g16` netlist | the driver that must survive the extracted wire |
| Trunk | 256 column pitches = 719 µm (2.81 µm pitch), 16 taps. **Three variants side by side:** (a) min-width Metal3, dense neighbours; (b) 0.6 µm Metal3, 0.6 µm space; (c) as (b), with grounded shields | brackets the C range of §1; (b) and (c) are design candidates |
| Column environment | under / over the trunk, at the real pitch: vertical Metal2 bitline pairs (dummy, grounded or toggled), horizontal Metal1 / Metal3 power and wordline tracks at array density | realistic crossing and coupling capacitance, without the array |
| Local branches | 16 × (local `cbuf` 2.4 + 16-column branch, 45 µm, Metal2) | branch R / C, local slew |
| Loads | **real `dff` flip-flops (the RES register) in groups 0, 7 and 15** (near / middle / far, 3 × 16), each with a 10 fF Q load. Other groups: gate-capacitance dummies equal to the `dff` clock pin (≈ 4.1 fF, measured) | endpoint coverage and real clock-pin loading where the measurement is taken; avoids 256 flip-flop layouts |
| Probes | near / middle / far leaf nodes and one Q per probed group brought to pads or to an on-chip sampler, for post-silicon use; for the simulation-only phase, named nets | delay, width, slew, skew |

**Size [E]:** about 720 µm × 60 µm per trunk variant, about 0.15 mm² for all three. Device count: about 1000 transistors.

**Why it validates the wire ranges without a macro.**
- The trunk and branch R / C depend only on the routing layer, width, spacing and the layers above and below.
- The structure reproduces all of them at the array pitch and density.
- What it does **not** capture:
  - substrate and well coupling under real cells (small for Metal3, since there is a Metal1 / Metal2 shield);
  - power-grid IR drop under full activity;
  - the coupling of the real switching bitlines.

  The last can be bounded by toggling the dummy bitlines in the post-layout simulation.

## 3. Flow (layout → DRC → LVS → extraction → simulation)

| Step | Tool | Status here | Note |
|---|---|---|---|
| Layout | KLayout 0.30.0 (installed); scripted generation (`pya`) of the regular trunk, taps and environment; the `dff` and `cbuf` cells drawn once by hand | KLayout available | a script generator keeps the three variants consistent and the column pitch exact |
| DRC | IHP KLayout DRC deck (`libs.tech/klayout`) | **not present.** The local PDK is a sparse checkout without `libs.tech/klayout` | add it to the checkout: a read-only fetch; it does not change the models. **Needs approval**, since the instruction is not to modify the PDK installation |
| LVS | IHP KLayout LVS deck (same directory) against a schematic netlist exported from the `scal21` generator | not present (as above) | – |
| Extraction | Candidates, to be verified before use [H]: (1) KLayout-based PEX for SG13G2; (2) Magic with an SG13G2 technology file; (3) OpenRCX with SG13G2 rules (from the OpenROAD flow) | none installed | until one is installed and **checked against a hand calculation on a straight wire**, use the analytical bound (`wire21.py`) |
| Simulation | ngspice-47 + PSP103 (installed), the extracted netlist in place of the `scal21` RC segments, SS / TT / FF | ready | same endpoint-coverage checks as `scal21` |

**Acceptance of the extraction itself:**
- a straight 100 µm min-width Metal3 line must extract to R = sheet R × L / W within 5 %;
- C must lie between the isolated and dense bounds of `wire21.py`.

Otherwise the extraction setup is wrong, not the design.

## 4. Experiment definition

| Field | Content |
|---|---|
| Hypothesis | With extracted interconnect, the G1 tree at 256 columns delivers a pulse ≥ 290 ps (SS) at every endpoint, with tree delay ≤ 1.3 × the schematic value. The existing tree fails at the dense trunk variant (a) |
| Controlled variables | driver and load netlists identical to `scal21`; only the RC network is replaced by extraction |
| Measured | per endpoint: switching coverage, delay near / middle / far, width, slew, skew; trunk and branch R and C per µm (from the extracted netlist); energy per pulse |
| Success | all endpoints switch; width ≥ 290 ps at SS; extracted C per µm inside the `wire21` range; model within 10 % after re-calibration of the wire term only |
| Failure | width < 290 ps at SS on the designed variants (b) and (c). Then repeaters or segmentation (`rep4_g16` / `ctrgle_g16`) are required, and the bank decision changes |
| Cost | layout of a regular, scripted structure plus two hand-drawn cells: days. Simulations: minutes (reduced-circuit size) |

## 5. What is deferred

- The column-unit layout (I+ and B2): area and the RES-net capacitance. It is the next physical milestone after CTS-256, and it settles the density comparison.
- The wordline at 128 / 256 columns (driver sizing, WL RC). The same scripted environment can host a wordline test track [E: at 2.81 µm pitch, 256 cells give R ≈ 340 Ω and C ≈ 300 fF (wire plus two access gates per cell), i.e. a distributed RC ≈ 50 ps for a min-width Metal3 WL. The driver, not the wire, dominates: it sees about 4× the 64-column load].
- Full-macro layout, IR-drop analysis and Monte Carlo.
