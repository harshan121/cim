# SPICE feasibility plan: two-row 6T sensing on SG13G2

**Status: carried out in V1.** The environment is set up in docs/spice_env.md, and the results are in docs/v1_circuit.md. This file is kept as the original V0 plan.

The Python model does not depend on this experiment's outcome.

## Question

Can two SG13G2 6T cells on one precharged BL/BLB pair, with both wordlines asserted at once, give AND on BL and NOR on BLB reliably, without flipping either stored bit?

## Minimal testbench

- Two 6T cells (smallest standard SG13G2 low-voltage devices), sharing BL and BLB.
- Precharge PMOS pair plus equaliser on BL/BLB. Lumped bitline capacitance `C_BL` models N cells per column.
- Ideal pulse sources for WL0/WL1 at amplitude `V_WL` and width `t_WL`.
- Sensing: first a single-ended threshold (inverter or comparator against a reference) on BL and on BLB. Then, optionally, a latch-type sense amplifier.

## Sweeps

| Variable | Range (initial) |
|---|---|
| Stored (A, B) | all four: 00, 01, 10, 11 |
| `V_WL` | nominal VDD down to about 0.5·VDD (wordline underdrive) |
| `t_WL` | short to long, until BL swing saturates |
| Precharge level | VDD, plus a reduced-precharge variant |
| `C_BL` | equivalent of 16 to 256 cells per column |
| Corners | every PDK corner available (TT/FF/SS/SF/FS), −40/27/125 °C, VDD ±10 % |
| Mismatch | Monte Carlo, if the PDK includes mismatch models |

## Measurements

1. ΔV on BL and BLB at the sense time for each of the four (A, B) cases. Sensing margin = worst separation between the "1" level and the "0" level of each signal.
2. Read disturbance: the lowest internal-node margin during evaluation. Worst case is (A,B) = (0,1)/(1,0), where the cell holding 1 sees a discharging bitline through its access device.
3. Retention: stored values after WL deassertion, plus a follow-up single-row read.
4. Pass criterion: in every corner, AND and NOR are correct for all four cases and both cells keep their data, at one (V_WL, t_WL) setting.

## If 6T fails

Keep the functional model unchanged. Next, evaluate read-isolated 8T (decoupled read port), 9T/10T dual-read cells, or WL-underdrive and pulsed schemes. Only `cim/bitline.py` and the capability table in `docs/architecture.md` should need changes.

## Link to the Python model

`CIMBank(trace=True).trace_json()` lists, per instruction, the source rows, the destination row, the latch values and every memory bit that changed. A future script can turn this into PWL wordline stimuli and expected bitline outputs.
