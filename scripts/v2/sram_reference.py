"""Physical reference data from the IHP SG13G2 open SRAM macros (libs.ref/sg13g2_sram).

Reads, for every 1-port macro of the PDK revision in use:
  LEF      macro size                                   -> "extracted" (foundry abstract)
  GDS      bitcell placement pitch, number of bitcells,
           rows per bitline (COLUMN_<n> structure)      -> "extracted" (foundry layout)
  CDL      bitcell transistor sizes                     -> "extracted" (foundry netlist)
  Liberty  clock-to-DOUT delay (min/max of the table),
           leakage, at typ / slow / fast                -> "foundry model" (not re-simulated)
Physical columns are bitcells / rows. Nothing here is a CIM measurement: these macros use
differential small-swing sensing and one wordline at a time; they are references for
pitch, organization, area efficiency and conventional read timing only.

Writes characterization/sg13g2_sram_reference.json.
"""
import glob
import json
import os
import re
import struct
import functools

PDK = os.path.expanduser(os.environ.get("PDK_ROOT", "~/eda/IHP-Open-PDK"))
LIB = os.path.join(PDK, "ihp-sg13g2", "libs.ref", "sg13g2_sram")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "characterization",
                   "sg13g2_sram_reference.json")


def gds_records(path):
    with open(path, "rb") as f:
        while True:
            h = f.read(4)
            if len(h) < 4:
                return
            n, rt, _ = struct.unpack(">HBB", h)
            if n < 4:                      # zero padding after ENDLIB
                return
            yield rt, f.read(n - 4)


def gds_scan(path):
    """Reference counts per structure and SREF origins (db units, 1 nm)."""
    cur, ref, refs, pos = None, None, {}, {}
    for rt, d in gds_records(path):
        if rt == 0x06:
            cur = d.rstrip(b"\0").decode()
        elif rt in (0x0A, 0x0B):
            ref = {"n": 1}
        elif rt == 0x12 and ref is not None:
            ref["name"] = d.rstrip(b"\0").decode()
        elif rt == 0x13 and ref is not None:
            c, r = struct.unpack(">hh", d)
            ref["n"] = c * r
        elif rt == 0x10 and ref is not None:
            ref["xy"] = struct.unpack(">%di" % (len(d) // 4), d)[:2]
        elif rt == 0x11 and ref is not None:
            refs.setdefault(cur, {}).setdefault(ref["name"], 0)
            refs[cur][ref["name"]] += ref["n"]
            pos.setdefault(cur, []).append((ref["name"], ref.get("xy")))
            ref = None
    return refs, pos


def bitcells(refs, top):
    @functools.lru_cache(None)
    def cnt(s):
        if s.endswith("BITKIT_CELL_2x1"):
            return 2
        return sum(n * cnt(c) for c, n in refs.get(s, {}).items())
    return cnt(top)


def lib_timing(path):
    s = open(path).read()
    blk = s[s.find("pin(A_DOUT"):]
    vals = []
    for key in ("cell_rise", "cell_fall"):
        m = re.search(key + r".*?values\s*\((.*?)\);", blk, re.S)
        if m:
            vals += [float(x) for x in re.findall(r"[0-9]+\.[0-9]+", m.group(1))]
    leak = re.search(r"cell_leakage_power\s*:\s*([0-9.]+)", s)
    return {"clk_to_dout_ns_min": min(vals) if vals else None, "clk_to_dout_ns_max": max(vals) if vals else None,
            "leakage_power_lib_units": float(leak.group(1)) if leak else None}


def cdl_bitcell(path):
    s = open(path).read()
    m = re.search(r"\.SUBCKT \S*1P_BITKIT_CELL .*?\.ENDS", s, re.S)
    dev = {}
    for line in m.group(0).splitlines():
        mm = re.match(r"(M\S+) (\S+) (\S+) (\S+) \S+ (sg13_lv_\w+) .*?w=([0-9.]+)(n|u) l=([0-9.]+)n", line)
        if mm:
            w = float(mm.group(6)) * (1e-3 if mm.group(7) == "n" else 1)
            dev[mm.group(1)] = {"d": mm.group(2), "g": mm.group(3), "s": mm.group(4), "model": mm.group(5),
                                "w_um": w, "l_um": float(mm.group(8)) * 1e-3}
    return dev


def main():
    out = {"source": "IHP-Open-PDK libs.ref/sg13g2_sram", "pdk_root": "$PDK_ROOT", "macros": []}
    try:
        import subprocess
        out["pdk_commit"] = subprocess.run(["git", "-C", PDK, "rev-parse", "HEAD"], capture_output=True,
                                           text=True).stdout.strip()
    except Exception:
        pass
    pitch = None
    for lef in sorted(glob.glob(os.path.join(LIB, "lef", "RM_IHPSG13_1P_*.lef"))):
        name = os.path.basename(lef)[:-4]
        m = re.match(r"RM_IHPSG13_1P_(\d+)x(\d+)_c(\d)", name)
        words, bits, mux = map(int, m.groups())
        sz = re.search(r"SIZE\s+([0-9.]+)\s+BY\s+([0-9.]+)", open(lef).read())
        w_um, h_um = float(sz.group(1)), float(sz.group(2))
        e = {"macro": name, "words": words, "bits": bits, "column_mux": mux,
             "width_um": w_um, "height_um": h_um, "area_um2": w_um * h_um, "provenance": "extracted (LEF)"}
        gds = os.path.join(LIB, "gds", name + ".gds")
        if os.path.exists(gds):
            refs, pos = gds_scan(gds)
            tops = [s for s in refs if not any(s in v for v in refs.values())]
            top = [t for t in tops if t == name] or tops
            n = bitcells(refs, top[0])
            col = [s for s in refs if re.search(r"_COLUMN_(\d+)$", s)]
            rows = int(re.search(r"_COLUMN_(\d+)$", col[0]).group(1)) if col else None
            e.update({"bitcells": n, "rows_per_bitline": rows, "physical_columns": n // rows if rows else None,
                      "cell_area_fraction": None, "gds_provenance": "extracted (GDS reference counts)"})
            if pitch is None:
                tile = [p for s, p in pos.items() if s.endswith("BITKIT_16x2_SRAM")]
                c2 = [p for s, p in pos.items() if s.endswith("BITKIT_CELL_2x1")]
                if tile and c2:
                    xs = sorted({xy[0] for nm, xy in tile[0] if nm.endswith("CELL_2x1")})
                    ys = sorted({xy[1] for nm, xy in c2[0] if nm.endswith("BITKIT_CELL")})
                    pitch = {"x_um_along_wordline": (xs[1] - xs[0]) / 1000, "y_um_along_bitline": (ys[1] - ys[0]) / 1000,
                             "provenance": "extracted (GDS placement pitch of BITKIT_CELL inside 16x2 tile)"}
        for corner in ("typ_1p20V_25C", "slow_1p08V_125C", "fast_1p32V_m55C"):
            f = os.path.join(LIB, "lib", f"{name}_{corner}.lib")
            if os.path.exists(f):
                e.setdefault("liberty", {})[corner] = lib_timing(f)
        out["macros"].append(e)
    out["bitcell_pitch"] = pitch
    if pitch:
        a = pitch["x_um_along_wordline"] * pitch["y_um_along_bitline"]
        out["bitcell_area_um2"] = a
        for e in out["macros"]:
            if e.get("bitcells"):
                e["cell_area_fraction"] = e["bitcells"] * a / e["area_um2"]
    cdl = sorted(glob.glob(os.path.join(LIB, "cdl", "RM_IHPSG13_1P_1024x64*.cdl")))
    if cdl:
        out["bitcell_devices"] = cdl_bitcell(cdl[0])
        out["bitcell_devices_provenance"] = "extracted (CDL) " + os.path.basename(cdl[0])
    out["notes"] = [
        "physical columns = bitcells / rows_per_bitline; logical words x bits differ (column mux, split arrays)",
        "conventional read: one wordline, differential sensing (BLT/BLC into an MSAFF-style sense amplifier); "
        "not evidence that two-row computation works in these macros",
        "clock-to-DOUT is the foundry Liberty model value over its slew/load table; not re-simulated here",
    ]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1)
    print(OUT)
    for e in out["macros"]:
        lt = e.get("liberty", {}).get("typ_1p20V_25C", {})
        print(f"{e['macro']:38s} rows/BL {e.get('rows_per_bitline')} cols {e.get('physical_columns')} "
              f"area {e['area_um2']:9.0f} um2 cell-frac {e.get('cell_area_fraction') or 0:.2f} "
              f"tCK->DOUT typ {lt.get('clk_to_dout_ns_min')}-{lt.get('clk_to_dout_ns_max')} ns")
    print("pitch", pitch, "cell", out.get("bitcell_area_um2"))


if __name__ == "__main__":
    main()
