"""Area audit of the selected architecture I (and A for reference). ANALYTICAL ESTIMATES built from
physical library data; no layout exists, nothing here is a layout area.

Sources (characterization/sg13g2_sram_cells.json, results/v2/audit/sram_macros.json, Liberty):
  bitcell        foundry BITKIT 16x2 tile incl. taps: 112.01 um2 / 32 = 3.50 um2 per cell (GDS bbox).
                 The split-WL cell has no layout: 1.00x (second WL in a free upper metal) to
                 1.20x (one extra track of cell height) - estimate.
  column logic   transistors x 2.87 um2/T (foundry COLCTRL2 bbox / CDL devices, GDS)
                 cross-check: SG13G2 standard-cell equivalents (Liberty cell area)
  bitline periph precharge + bitline write drivers x 3.27 um2/T (foundry BLDRV)
  row periphery  wordline drivers x 5.72 um2/T (foundry ROWDEC8); row gates as SG13G2 NAND cells (Liberty)
  predecoders    SG13G2 inv / nand cells (Liberty);  control buffers x 2.87 um2/T (sized for 4 columns, as simulated)
  Vref taps      2 x 2 um decap + 1 um2 routing per column (estimate)
  controller     synthesized rtl/cim_ctrl.sv cell area (13 005 / 27 622 / 68 690 um2 at
                 16x4 / 64x64 / 256x256, log-interpolated in cells) - RTL synthesis, no P&R
  routing        +20 % on all peripheral logic and +0 % on the tiled array (ANALYTICAL ASSUMPTION;
                 standard-cell rows typically reach 70-85 % utilization)
Electrical validation: 16 x 4 macro (64-column wordline load); rows up to 128 only as a single
representative column (splitcol rows); wordline width up to 256 (splitwl_scale); larger
configurations are EXTRAPOLATED.

  python3 audit_area.py -> characterization/audit_area_breakdown.csv
"""
import csv
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import count_devices as CD                       # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
CHAR = os.path.join(REPO, "characterization")
TILE = 112.01 / 32
D_COL, D_BL, D_ROW = 2.87, 3.27, 5.72
CTRL = [(16 * 4, 13005), (64 * 64, 27622), (256 * 256, 68690)]
ROUTE = 0.20
STD = {"inv": 5.4432, "inv_2": 7.2576, "nand2": 7.2576, "nor2": 7.2576, "aoi21": 9.072, "xor2": 14.5152,
       "mux2": 18.144, "mux4": 38.1024, "dff": 48.9888, "ebufn_2": 18.144}
# standard-cell equivalent of one column_unit_v2r (logic only; SA / precharge have no std equivalent)
STD_COL = {"operand_conv": 4 * STD["nand2"] + 2 * STD["inv_2"],
           "full_adder": STD["nor2"] + STD["xor2"] + STD["aoi21"] + STD["inv"],
           "function_select": 3 * STD["inv"] + 2 * STD["mux4"] + STD["mux2"] + STD["inv_2"],
           "latches": 3 * STD["dff"] + STD["inv"] + STD["nor2"],
           "write_control": 2 * STD["mux2"] + STD["nand2"] + STD["inv"],
           "write_drivers": STD["inv"] + 2 * STD["ebufn_2"]}
CONFIGS = [(16, 4), (32, 32), (64, 64), (128, 64), (128, 128), (128, 256)]


def T(name):
    return CD.count(name)[0]


def ctrl_area(cells):
    xs = [math.log(c) for c, _ in CTRL]
    ys = [a for _, a in CTRL]
    x = math.log(cells)
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1] + (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) * (x - xs[-1])
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            return ys[i] + (ys[i + 1] - ys[i]) * (x - xs[i]) / (xs[i + 1] - xs[i])


def groups(rows):
    nb = max(1, (rows - 1).bit_length())
    return [min(2, nb - k) for k in range(0, nb, 2)]


def column_blocks(arch):
    sa = T("sense_amp")
    b = {"precharge": (T("precharge"), D_BL), "sense_amps": (2 * sa, D_COL),
         "full_adder": (T("full_adder_r" if arch == "I" else "full_adder"), D_COL),
         "function_select": (T("funcsel"), D_COL),
         "latches": (T("result_latch") + T("carry_latch") + T("tag_latch"), D_COL),
         "write_control": (T("write_driver_masked") - T("write_driver"), D_COL),
         "write_drivers": (T("write_driver"), D_BL)}
    if arch == "I":
        b["operand_conv"] = (4 * T("nand2") + 2 * T("inv"), D_COL)
    return b


def area(arch, R, C, cell_factor):
    g = groups(R)
    # rowsel4e (> 64 rows) does not exist in the netlists: two 5-input NANDs + NAND2 (estimate)
    rowsel = {1: T("rowsel1e"), 2: T("rowsel2e"), 3: T("rowsel3e")}.get(len(g), 4 * (2 * (len(g) + 1)) + 4)
    # row gates in standard-cell equivalents: two (k+1)-input NANDs + one NAND2
    nand_k = {2: STD["nand2"], 3: 9.072, 4: 10.8864, 5: 10.8864 + 5.4432}[len(g) + 1]
    rowgate_um2 = 2 * nand_k + STD["nand2"]
    wl_per_row = 2 if arch == "I" else 1
    row_T = wl_per_row * (rowsel + T("wldrv_dual"))
    row_um2 = wl_per_row * (rowgate_um2 + T("wldrv_dual") * D_ROW)
    pdec_T = 2 * sum(T("pdec2") if k == 2 else T("pdec1") for k in g)
    pdec_um2 = 2 * sum((2 * STD["inv"] + 4 * 9.072 + 4 * STD["inv"]) if k == 2 else
                       (STD["inv"] + 2 * STD["nand2"] + 2 * STD["inv"]) for k in g)
    ctl_T = T("cbufi") + 16 * T("cbuf") + 2 * T("cbuf") + ((2 * T("cbuf") + T("nand2") + T("inv")) if arch == "I" else 0)
    out = {"cells": R * C * TILE * cell_factor}
    for k, (n, d) in column_blocks(arch).items():
        out["col_" + k] = C * n * d * (1 + ROUTE)
    out["vref_taps"] = C * 5.0
    out["row_periphery"] = R * row_um2 * (1 + ROUTE)
    out["predecoders"] = pdec_um2 * (1 + ROUTE)
    out["control_buffers"] = ctl_T * D_COL * (1 + ROUTE)
    out["controller"] = ctrl_area(R * C) * (1 + ROUTE)
    T_tot = R * C * 6 + C * sum(n for n, _ in column_blocks(arch).values()) + C + R * row_T + pdec_T + ctl_T
    return out, T_tot, row_T


def main():
    rows = []
    for arch in ("I", "A"):
        for R, C in CONFIGS:
            for lab, cf in (("low", 1.0), ("high", 1.2)) if arch == "I" else (("tile", 1.0),):
                a, Tt, rT = area(arch, R, C, cf)
                tot = sum(a.values())
                col_logic = sum(v for k, v in a.items() if k.startswith("col_"))
                valid = ("macro 16x4 (64-col WL)" if (R, C) == (16, 4) else
                         "rows: column screen; width: WL screen; macro not simulated" if R <= 128 and C <= 256 else "")
                if arch == "I" and R > 64:
                    valid += "; generator supports <= 64 rows (3 predecode groups)"
                r = {"arch": arch, "rows": R, "cols": C, "cell_estimate": lab, "transistors": Tt,
                     "row_periphery_T_per_row": rT, "total_um2": round(tot), "um2_per_bit": round(tot / (R * C), 2),
                     "bits_per_mm2": round(R * C / tot * 1e6), "array_efficiency": round(a["cells"] / tot, 3),
                     "column_logic_um2": round(col_logic), "column_logic_share": round(col_logic / tot, 3),
                     "electrical_status": "validated (macro)" if (R, C) == (16, 4) else "NOT electrically validated: " + valid,
                     "evidence": "analytical estimate from physical library data"}
                for k, v in a.items():
                    r[k + "_um2"] = round(v, 1)
                    r[k + "_share"] = round(v / tot, 3)
                rows.append(r)
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(CHAR, "audit_area_breakdown.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    col = {k: (n, round(n * d, 1)) for k, (n, d) in column_blocks("I").items()}
    print("column unit r (T, um2 foundry density, no routing):", col, "sum",
          round(sum(v[1] for v in col.values()), 1))
    print("std-cell equivalent logic (um2):", {k: round(v, 1) for k, v in STD_COL.items()},
          round(sum(STD_COL.values()), 1))
    for r in rows:
        print(r["arch"], r["rows"], r["cols"], r["cell_estimate"], r["total_um2"], "um2", r["um2_per_bit"], "um2/b",
              "eff", r["array_efficiency"], "collogic", r["column_logic_share"], "ctrl", r["controller_share"])


if __name__ == "__main__":
    main()
