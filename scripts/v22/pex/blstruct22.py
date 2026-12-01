"""Bitline-environment capacitance structures from the IHP SRAM bitcell geometry (V2.2 experiment E1).

  <kpex venv>/bin/python scripts/v22/pex/blstruct22.py <out_dir>   -> <out_dir>/<name>.gds + bl_structures.json

Geometry, taken from RM_IHPSG13_1P_BITKIT_CELL in libs.ref/sg13g2_sram (RM_IHPSG13_1P_256x32_c2_bm_bist.gds), read
with KLayout this session:
  column pitch 2.81 um (BITKIT_16x2 instances at x = 1.405, 4.215), row pitch 1.07 um (BITKIT_2x1 at y = 0, 1.07)
  Metal2, vertical, 0.20 um wide, relative to the column centre: VSS -1.0, BLT (BL) -0.5, VDD 0.0, BLC (BLB) +0.5,
  VSS +1.0  -> every bitline has a supply line at 0.30 um spacing on both sides (shielded)
  Metal3 wordline strap, 0.20 um wide, one per row, across the cell
Structures (three columns: L = left neighbour, C = victim column, R = right neighbour; N rows long):
  BLF_<N>   foundry topology (supply shields present)
  BLU_<N>   same bitlines with the supply lines REMOVED (pessimistic bound: unshielded 0.5 um bitline pitch
            inside a column, 1.81 um to the neighbour column)
Labels (datatype 25): BL, BLB (victim), LBL, LBLB, RBL, RBLB (neighbours), supplies S0..S14 (each a separate
conductor, summed as ground in the reduction), WL (all Metal3 straps joined by a Metal3 spine outside the array).
Not modelled: Metal1 storage nodes and poly below the bitlines (they add ground / data-dependent C), the Metal2
wordline landing stubs at +/-1.405 um, vias. Junction capacitance of the access devices is in the transistor models.
"""
import json
import os
import sys

import klayout.db as kdb

M2, M3 = (10, 0), (30, 0)
TXT = {M2: (10, 25), M3: (30, 25)}
PCOL, PROW, W = 2.81, 1.07, 0.20
LINES = [(-1.0, "S"), (-0.5, "BL"), (0.0, "S"), (0.5, "BLB"), (1.0, "S")]


def build(name, nrows, shields):
    ly = kdb.Layout()
    ly.dbu = 0.001
    top = ly.create_cell(name)
    L = nrows * PROW
    k = 0
    for ci, pre in ((-1, "L"), (0, ""), (1, "R")):
        for x, kind in LINES:
            xc = ci * PCOL + x
            if kind == "S":
                if not shields:
                    continue
                lab = f"S{k}"
                k += 1
            else:
                lab = pre + kind
            top.shapes(ly.layer(*M2)).insert(kdb.DBox(xc - W / 2, 0, xc + W / 2, L))
            top.shapes(ly.layer(*TXT[M2])).insert(kdb.DText(lab, xc, L / 2))
    x0, x1 = -1.5 * PCOL, 1.5 * PCOL
    for r in range(nrows):
        y = (r + 0.5) * PROW
        top.shapes(ly.layer(*M3)).insert(kdb.DBox(x0, y - W / 2, x1, y + W / 2))
    top.shapes(ly.layer(*M3)).insert(kdb.DBox(x1, 0, x1 + 0.4, L))           # spine joining all straps
    top.shapes(ly.layer(*TXT[M3])).insert(kdb.DText("WL", x1 + 0.2, L / 2))
    return ly


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    meta = {}
    for n in (16, 32):
        for nm, sh in (("BLF", True), ("BLU", False)):
            name = f"{nm}_{n}"
            ly = build(name, n, sh)
            p = os.path.join(out, name + ".gds")
            ly.write(p)
            meta[name] = {"rows": n, "length_um": n * PROW, "shields": sh, "gds": p}
    json.dump({"doc": __doc__, "structures": meta}, open(os.path.join(out, "bl_structures.json"), "w"), indent=1)
    print("\n".join(meta))


if __name__ == "__main__":
    main()
