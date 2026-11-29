"""Synthesis of the conventional baseline datapaths (rtl/audit/conv_alu.sv) with the SG13G2
standard cells (Yosys + abc, typ 1.20 V 25 C Liberty). Reports Liberty cell area, cell and
flip-flop count, and writes the gate-level netlists for the transistor-level energy runs
(conv_energy.py). RTL synthesis data: cell area only, no placement / routing.

  python3 conv_synth.py -> results/v2/audit/conv_synth.json, build/audit/<module>_W<w>.v
"""
import json
import os
import re
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
BUILD = os.path.join(REPO, "build", "audit")
OUT = os.path.join(REPO, "results", "v2", "audit")
LIB = os.path.join(BUILD, "sg13g2_typ.lib")
YOSYS = shutil.which("yosys") or shutil.which("yowasp-yosys") or os.path.expanduser("~/eda/yowasp/bin/yowasp-yosys")
CONFIGS = [("conv_alu", w) for w in (1, 4, 8, 16, 32)] + [("conv_add", w) for w in (4, 8, 16, 32)] + \
          [("conv_xor", w) for w in (8, 32)] + [("conv_bitserial", None)]


def synth(mod, w):
    tag = f"{mod}_W{w}" if w else mod
    ys = os.path.join(BUILD, tag + ".ys")
    net = os.path.join(BUILD, tag + ".v")
    chp = f"chparam -set W {w} {mod}\n" if w else ""
    with open(ys, "w") as f:
        f.write(f"read_liberty -lib {LIB}\nread_verilog -sv {REPO}/rtl/audit/conv_alu.sv\n{chp}"
                f"synth -top {mod} -flatten\ndfflibmap -liberty {LIB}\nabc -liberty {LIB}\nopt_clean\n"
                f"stat -liberty {LIB}\nwrite_verilog -noattr -noexpr {net}\n")
    log = os.path.join(BUILD, tag + ".log")
    p = subprocess.run([YOSYS, "-q", "-s", ys, "-l", log], capture_output=True, text=True)
    t = open(log).read()
    area = re.findall(r"Chip area for (?:top )?module .*?: ([0-9.]+)", t)
    final = t[t.rindex("Printing statistics"):]
    cells = re.findall(r"^\s+(\d+)\s+[0-9.E+]+\s+(sg13g2_\S+)", final, re.M)
    hist = {}
    for n, c in cells:
        hist[c] = hist.get(c, 0) + int(n)
    return tag, {"module": mod, "W": w, "ok": p.returncode == 0, "cell_area_um2": float(area[-1]) if area else None,
                 "cells": sum(hist.values()), "flip_flops": sum(n for c, n in hist.items() if "_df" in c),
                 "histogram": hist, "netlist": os.path.relpath(net, REPO)}


def main():
    os.makedirs(OUT, exist_ok=True)
    res = dict(synth(m, w) for m, w in CONFIGS)
    with open(os.path.join(OUT, "conv_synth.json"), "w") as f:
        json.dump({"liberty": "sg13g2_stdcell_typ_1p20V_25C.lib", "tool": "yosys + abc", "configs": res}, f, indent=1)
    for k, v in res.items():
        print(f"{k:20s} ok={v['ok']} area {v['cell_area_um2']} um2 cells {v['cells']} ff {v['flip_flops']}")


if __name__ == "__main__":
    main()
