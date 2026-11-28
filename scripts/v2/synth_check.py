"""make synth-check: synthesize rtl/cim_ctrl.sv to IHP SG13G2 standard cells (Yosys).

Yosys is looked up as `yosys`, then `yowasp-yosys` (also in ~/eda/yowasp/bin). The
Liberty file is read from the PDK git repository (typical corner, 1.2 V, 25 C).
Results: results/v2/synth.json (cells, flip-flops, summed cell area). The area is the
sum of Liberty cell areas: no placement, routing or utilisation is included.
"""
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import REPO, S, save     # noqa: E402

YOSYS = shutil.which("yosys") or shutil.which("yowasp-yosys") or \
    os.path.expanduser("~/eda/yowasp/bin/yowasp-yosys")
LIBREL = "ihp-sg13g2/libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib"


def main():
    if not os.path.exists(YOSYS):
        print("SKIPPED: yosys not found")
        save("synth.json", {"status": "skipped: yosys not installed"})
        return 0
    d = os.path.join(REPO, "build", "synth")
    os.makedirs(d, exist_ok=True)
    lib = os.path.join(d, "sg13g2_typ.lib")
    if not os.path.exists(lib):
        txt = subprocess.run(["git", "-C", S.PDK_ROOT, "show", "HEAD:" + LIBREL], capture_output=True, text=True)
        with open(lib, "w") as f:
            f.write(txt.stdout)
    tmpl = open(os.path.join(REPO, "rtl", "synth", "synth.ys")).read()
    out = {"liberty": LIBREL, "yosys": YOSYS, "configs": {}}
    for rows, cols in ((16, 4), (64, 64), (256, 256)):
        ys = os.path.join(d, f"s{rows}x{cols}.ys")
        with open(ys, "w") as f:
            f.write(tmpl.replace("@RTL@", os.path.join(REPO, "rtl")).replace("@LIB@", lib)
                    .replace("@ROWS@", str(rows)).replace("@COLS@", str(cols)))
        log = os.path.join(d, f"s{rows}x{cols}.log")
        p = subprocess.run([YOSYS, "-q", "-s", ys, "-l", log], capture_output=True, text=True)
        t = open(log).read()
        area = re.findall(r"Chip area for module .*?: ([0-9.]+)", t)
        cells = re.findall(r"Number of cells:\s+(\d+)", t) or re.findall(r"^\s+(\d+)\s+\S+\s+cells$", t, re.M)
        ffs = sum(int(n) for n, c in re.findall(r"^\s+(\d+)\s+\S+\s+(sg13g2_df\S+)", t, re.M))
        out["configs"][f"{rows}x{cols}"] = {"ok": p.returncode == 0, "cell_area_um2": float(area[-1]) if area else None,
                                           "cells": int(cells[-1]) if cells else None, "flip_flops": ffs,
                                           "latches_inferred": "Latch inferred" in t}
        print(rows, cols, out["configs"][f"{rows}x{cols}"])
    save("synth.json", out)
    return 0 if all(c["ok"] for c in out["configs"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
