"""Foundry SRAM macro data (IHP sg13g2_sram, physical library data): area, read / write energy per
access, leakage and clock-to-output delay, from the Liberty files and datasheets of the PDK.

Read energy  = A_CLK internal power with A_MEN & !A_WEN & A_REN   (pJ per access, Liberty)
Write energy = A_CLK internal power with A_MEN &  A_WEN & !A_REN
(the dual-port macros give the same tables per port A / B). Data-pin and address-pin internal
power are listed separately in the Liberty files and are added as "pins" (per toggle, all pins
toggling once: an upper bound).

  python3 sram_macros.py -> results/v2/audit/sram_macros.json
"""
import glob
import json
import os
import re

PDK = os.path.expanduser("~/eda/IHP-Open-PDK/ihp-sg13g2/libs.ref/sg13g2_sram")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "results", "v2", "audit")


def clk_power(txt, port):
    i = txt.index(f"pin({port}_CLK)")
    j = txt.index("pin(", i + 10)
    blk = txt[i:j]
    out = {}
    for when, val in re.findall(r'when\s*:\s*"([^"]+)";\s*rise_power\("scalar"\)\{\s*values \(([0-9.eE+-]+)\)', blk):
        out[re.sub(r"\s+", "", when)] = float(val)
    return out


def pin_power(txt, port):
    """sum over data / address / control pins of the mean rise/fall internal power (pJ / toggle)."""
    tot = 0.0
    for pin in ("DIN", "BM", "ADDR"):
        m = re.search(rf"pin\({port}_{pin}\[[0-9]+:0\]\)\s*\{{(.*?)\n\s*pin\(", txt, re.S)
        if not m:
            continue
        vals = [float(v) for v in re.findall(r'values \("?([0-9.eE+-]+)', m.group(1))]
        width = int(re.search(rf"{port}_{pin}\[([0-9]+):0\]", txt).group(1)) + 1
        if vals:
            tot += width * max(vals)
    return tot


def main():
    res = []
    for lib in sorted(glob.glob(os.path.join(PDK, "lib", "*_typ_1p20V_25C.lib"))):
        name = os.path.basename(lib).replace("_typ_1p20V_25C.lib", "")
        txt = open(lib).read()
        m = re.match(r"RM_IHPSG13_(\d)P_(\d+)x(\d+)_c(\d)", name)
        ports, words, bits, mux = (int(x) for x in m.groups())
        area = float(re.search(r"\barea\s*:\s*([0-9.]+)", txt).group(1))
        leak = float(re.search(r"cell_leakage_power\s*:\s*([0-9.]+)", txt).group(1))
        p = clk_power(txt, "A")
        rd = p.get("A_MEN&!A_WEN&A_REN")
        wr = p.get("A_MEN&A_WEN&!A_REN")
        doc = open(os.path.join(PDK, "doc", name + ".txt"), encoding="latin-1").read()
        c2q = re.search(r"Clock to Data Out \| Delay\s+\| Rising\s+\|\s*([0-9.e+-]+)\s*\|\s*([0-9.e+-]+)\s*\|\s*([0-9.e+-]+)",
                        doc)
        hw = re.search(r"Area \(h x w\)\s*:\s*([0-9.]+) x ([0-9.]+)", doc)
        res.append({"macro": name, "ports": ports, "words": words, "bits": bits, "column_mux": mux,
                    "capacity_bits": words * bits, "area_um2": area,
                    "height_um": float(hw.group(1)), "width_um": float(hw.group(2)),
                    "um2_per_bit": round(area / (words * bits), 3),
                    "read_pJ_per_access": rd, "write_pJ_per_access": wr,
                    "read_fJ_per_bit": round(rd * 1e3 / bits, 1) if rd else None,
                    "write_fJ_per_bit": round(wr * 1e3 / bits, 1) if wr else None,
                    "pin_power_pJ_all_toggle_upper": round(pin_power(txt, "A"), 2),
                    "leakage_nW": leak,
                    "clk_to_q_ns_wc_bc_tc": [float(c2q.group(k)) for k in (1, 2, 3)] if c2q else None,
                    "source": "PDK Liberty typ 1.20 V 25 C + datasheet (physical library data)"})
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "sram_macros.json"), "w") as f:
        json.dump(res, f, indent=1)
    for r in res:
        print(f"{r['macro']:34s} {r['area_um2']:10.0f} um2 {r['um2_per_bit']:6.2f} um2/b  rd {r['read_pJ_per_access']:6.2f} pJ "
              f"({r['read_fJ_per_bit']:6.1f} fJ/b) wr {r['write_pJ_per_access']:6.2f} pJ  pins<= {r['pin_power_pJ_all_toggle_upper']:5.1f}"
              f"  c2q tc {r['clk_to_q_ns_wc_bc_tc'] and r['clk_to_q_ns_wc_bc_tc'][2]} ns")


if __name__ == "__main__":
    main()
