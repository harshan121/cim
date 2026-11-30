"""Capacitance test structures for the control-wire C range (SG13G2), scripted GDS (KLayout Python module).

  <kpex venv>/bin/python scripts/v21/pex/capstruct21.py <out_dir>   -> <out_dir>/<name>.gds + structures.json

Each structure is a straight victim line of length L in Metal3 (the trunk layer of the plan), with separately labelled
conductors so the extracted matrix gives ground and coupling capacitance SEPARATELY:
  VIC  victim (Metal3)            NL / NR  same-layer neighbours (Metal3)
  PB   Metal2 conductor(s) below  PT       Metal4 conductor(s) above
Structures (layer numbers: SG13G2 map, Metal2 10/0, Metal3 30/0, Metal4 50/0, labels datatype 25):
  S1_iso       min-width (0.20 um) victim, nothing else (substrate only): reference for the solver setup
  S2_plane     min-width victim over a solid Metal2 plate (PB): the one-plane case of wire21
  S3_dense     min-width victim, min-space (0.21 um) neighbours, solid Metal2 plate below and Metal4 plate above:
               the "dense, quiet neighbours" bound of wire21
  S4_trunk     0.6 um victim, 0.6 um space neighbours, plates above and below: the designed trunk of wire21
  S5_column    min-width victim over the array environment instead of plates: vertical Metal2 bitline pairs at the
               IHP column pitch (2.81 um; 0.2 um lines, 0.21 um space inside a pair) and horizontal Metal4 lines at the
               IHP row pitch (1.07 um, 0.2 um wide) above; min-space Metal3 neighbours
  S3_dense_L2  S3 with twice the length: end-effect / per-length convergence check
Plates and environment extend 5 um beyond the victim ends and laterally, so the per-length values are interior values
after subtracting the end effect (S3 vs S3_L2).
"""
import json
import os
import sys

import klayout.db as kdb

L_UM = 50.0
M2, M3, M4 = (10, 0), (30, 0), (50, 0)
TXT = {M2: (10, 25), M3: (30, 25), M4: (50, 25)}
PITCH_COL, PITCH_ROW = 2.81, 1.07


def box(cell, ly, layer, x0, y0, x1, y1):
    cell.shapes(ly.layer(*layer)).insert(kdb.DBox(x0, y0, x1, y1))


def label(cell, ly, layer, text, x, y):
    cell.shapes(ly.layer(*TXT[layer])).insert(kdb.DText(text, x, y))


def structure(name, w, s, L, neighbours, below, above):
    ly = kdb.Layout()
    ly.dbu = 0.001
    top = ly.create_cell(name)
    ext = 5.0
    # victim along x, centred at y = 0
    box(top, ly, M3, 0, -w / 2, L, w / 2)
    label(top, ly, M3, "VIC", L / 2, 0)
    if neighbours:
        for nm, sgn in (("NL", 1), ("NR", -1)):
            yc = sgn * (w + s)
            box(top, ly, M3, 0, yc - w / 2, L, yc + w / 2)
            label(top, ly, M3, nm, L / 2, yc)
    span = 3 * (w + s) + ext
    if below == "plate":
        box(top, ly, M2, -ext, -span, L + ext, span)
        label(top, ly, M2, "PB", -ext + 0.5, 0)
    elif below == "bitlines":
        x = -ext
        k = 0
        while x < L + ext:
            for dx in (0.0, 0.41):                       # a pair: 0.2 um lines, 0.21 um space
                box(top, ly, M2, x + dx, -span, x + dx + 0.2, span)
            k += 1
            x += PITCH_COL
        # all bitlines connected along one edge so they form one conductor PB (grounded in the solve)
        box(top, ly, M2, -ext, -span - 0.6, L + ext + PITCH_COL, -span)
        label(top, ly, M2, "PB", -ext + 0.1, -span - 0.3)
    if above == "plate":
        box(top, ly, M4, -ext, -span, L + ext, span)
        label(top, ly, M4, "PT", -ext + 0.5, 0)
    elif above == "rows":
        y = -span
        while y < span:
            box(top, ly, M4, -ext, y, L + ext, y + 0.2)
            y += PITCH_ROW
        box(top, ly, M4, -ext - 0.6, -span, -ext, span)
        label(top, ly, M4, "PT", -ext - 0.3, 0)
    return ly, top


STRUCTS = {
    "S1_iso": dict(w=0.20, s=0.21, L=L_UM, neighbours=False, below=None, above=None),
    "S2_plane": dict(w=0.20, s=0.21, L=L_UM, neighbours=False, below="plate", above=None),
    "S3_dense": dict(w=0.20, s=0.21, L=L_UM, neighbours=True, below="plate", above="plate"),
    "S3_dense_L2": dict(w=0.20, s=0.21, L=2 * L_UM, neighbours=True, below="plate", above="plate"),
    "S4_trunk": dict(w=0.60, s=0.60, L=L_UM, neighbours=True, below="plate", above="plate"),
    "S5_column": dict(w=0.20, s=0.21, L=L_UM, neighbours=True, below="bitlines", above="rows"),
}


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    meta = {}
    for name, kw in STRUCTS.items():
        ly, top = structure(name, **kw)
        p = os.path.join(out, f"{name}.gds")
        ly.write(p)
        meta[name] = {**kw, "gds": p}
    json.dump({"doc": __doc__, "structures": meta}, open(os.path.join(out, "structures.json"), "w"), indent=1)
    print("\n".join(f"{k}: {v['gds']}" for k, v in meta.items()))


if __name__ == "__main__":
    main()
