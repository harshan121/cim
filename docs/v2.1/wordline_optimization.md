# V2.1 wordline-driver simplification

**Context.**
- **I_ref** uses `wldrv_dual` (15 T: input inverter, mode inverter, 2 NAND2, two 3.0 µm PMOS (VDD and VWL), 1.5 µm NMOS) on **both** wordlines of every row, although VWL = VDD.
- **The validated controller toggles `wmode`** between write and compute on every command, which costs wordline energy in the reference flow (`reference_reproduction.md` §4).

**Candidate.** `wldrv2` (4 T): an inverter (0.3 / 0.6 µm) driving a final inverter (1.5 / 3.0 µm), active-high input from the row gate.

**Study** (`scripts/v21/wl21.py` → `results/v2.1/wl21.json`):
- one driver;
- C = 16 / 64 explicit `sram6t_split` cells on a distributed RC line;
- every cell with its own precharged 16-row bitline;
- ideal 30 ps input edge;
- TT, SS 1.08 V −40 °C, FF 1.32 V 125 °C.

| Driver (64 columns) | T | Far t50 rise SS (ps) | Far t50 fall SS (ps) | Far 10–90 rise SS (ps) | Settled V | Energy SS / TT / FF (fJ) | Input C (fF) | Far disturbance SS / FF (V) |
|---|---|---|---|---|---|---|---|---|
| wldrv_dual 3.0 / 1.5 | 15 | 191 | 162 | 159 | 1.080 | 70.5 / 88.9 / 110.9 | 5.4 | 0.082 / 0.145 |
| **wldrv2 3.0 / 1.5** | **4** | 224 | 228 | 165 | 1.080 | **64.5 / 81.0 / 100.9** | **1.7** | 0.082 / 0.144 |
| wldrv2 1.5 / 0.75 | 4 | 224 | 247 | 272 | 1.080 | 56.3 / 70.7 / 87.1 | 1.7 | 0.068 / 0.120 |
| wldrv2 4.5 / 2.25 (first stage 0.6 / 1.2) | 4 | 175 | 176 | 116 | 1.080 | 74.3 / 93.2 / 116.3 | 3.4 | 0.090 / 0.159 |

**Selected: wldrv2 3.0 / 1.5.**
- **Area:** −11 T per wordline, i.e. −22 T per split-WL row.
- **Driver energy:** −9 %.
- **Input load:** −68 %, which lowers row-gate energy.
- **Cost:** +33 ps (rise) and +66 ps (fall) at the far end at SS. The rise delay comes out of the development window (+0.40 ns of margin at 64 rows). A later fall shortens the gap before the next precharge; that is covered by REL + GAP (8 ticks = 0.4 ns).

The smaller driver has 272 ps edges at 64 columns (rejected). The larger one is faster but costs energy without need.

**Write success and PVT robustness** with wldrv2 are verified in the instantiated arrays, which use wldrv2 everywhere (`scalability.md`). **Architecture A keeps `wldrv_dual`**: its compute wordline needs the 0.75 × VDD level.
