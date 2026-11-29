"""Transistor-level energy of the synthesized conventional baselines (deterministic, TT 1.2 V 27 C).

The Yosys gate-level netlists (conv_synth.py) are simulated in ngspice with the transistor
netlists of the SG13G2 standard cells (PDK CDL, commit e73adb4, fetched to build/audit) and the
same PSP models as the CIM macro. Schematic level: no wire / routing capacitance (each
register output and primary output is loaded with 2 fF); the clock and inputs are ideal
sources with 30 ps edges, period 5 ns (far above the critical path at TT, so the energy is that
of complete settling, as in the CIM measurements).

Per cycle the energy delivered by VDD is integrated from one rising clock edge to the next.
Each operation type runs N random-operand cycles (new random a, b, m every cycle); "idle" =
clock running with constant inputs (register clocking floor).

  python3 conv_energy.py -> results/v2/audit/conv_energy.json
"""
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from common import S, RESULTS, run_eval           # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
BUILD = os.path.join(REPO, "build", "audit")
OUT = os.path.join(RESULTS, "audit")
CDL = os.path.join(BUILD, "sg13g2_stdcell.cdl")
LIBX = os.path.join(BUILD, "sg13g2_stdcell_x.spice")
PER, E = 5e-9, 30e-12
N = 10
OPS = {"AND": 0, "OR": 1, "XOR": 2, "ADD": 3, "SUB": 4, "GE": 5, "SELECT": 6}


def convert_cdl():
    """CDL MOSFET lines (M...) -> subckt instances (X...) of the PSP wrappers; pin order kept."""
    out, pins = [], {}
    for ln in open(CDL):
        s = ln.strip()
        if s.upper().startswith(".SUBCKT"):
            tok = s.split()
            pins[tok[1]] = tok[2:]
            out.append(s)
        elif s.upper().startswith(".ENDS"):
            out.append(".ends")
        elif s.startswith("M"):
            out.append("X" + s)
        elif s.startswith(("*", "+")) or not s:
            continue
        else:
            out.append(s)
    with open(LIBX, "w") as f:
        f.write("\n".join(out) + "\n")
    return pins


def parse_netlist(path):
    txt = open(path).read()
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
    alias = {}

    def nm(x):
        x = x.strip().lstrip("\\")
        if x in ("1'h1", "1'b1"):                   # Verilog constants (e.g. tied RESET_B) -> rails
            return "vdd"
        if x in ("1'h0", "1'b0"):
            return "0"
        x = re.sub(r"\[(\d+)\]", r"_\1", x)
        return x.replace(".", "_")

    def find(x):
        while x in alias:
            x = alias[x]
        return x
    for a, b in re.findall(r"assign\s+(\S+)\s*=\s*(\S+?)\s*;", txt):
        if b in ("1'h0", "1'b0"):
            alias[nm(a)] = "0"
        elif b in ("1'h1", "1'b1"):
            alias[nm(a)] = "vdd"
        else:
            alias[nm(a)] = nm(b)
    inst = []
    for cell, name, conns in re.findall(r"(sg13g2_\w+)\s+(\S+)\s*\((.*?)\);", txt, re.S):
        c = {p: nm(n) for p, n in re.findall(r"\.(\w+)\(([^()]*)\)", conns)}
        inst.append((cell, nm(name), c))
    ports = {}
    for kind, rng, names in re.findall(r"(input|output)\s+(\[\d+:\d+\])?\s*([^;]+);", txt):
        for n in names.split(","):
            n = n.strip()
            w = int(rng[1:].split(":")[0]) + 1 if rng else 1
            ports[n] = (kind, w)
    return inst, ports, find


def bits(name, w):
    return [f"{name}_{i}" for i in range(w)] if w > 1 else [name]


def job(mod, w, pins, op=None, seed=1):
    tag = f"{mod}_W{w}" if w else mod
    inst, ports, find = parse_netlist(os.path.join(BUILD, tag + ".v"))
    rnd = np.random.default_rng(seed)
    vdd = 1.2
    L = [f"Vdd vdd 0 {vdd}"]
    for k, (cell, name, c) in enumerate(inst):
        order = pins[cell]
        nets = []
        for p in order:
            if p == "VDD":
                nets.append("vdd")
            elif p == "VSS":
                nets.append("0")
            elif p == "RESET_B":
                nets.append(find(c[p]) if p in c else "vdd")
            else:
                nets.append(find(c.get(p, f"nc_{k}_{p}")))
        L.append(f"X{name.replace('$', '_')} {' '.join(nets)} {cell}")
    ncyc = N + 2
    tclk = [(0, 0)]
    for k in range(ncyc):
        t0 = k * PER
        tclk += [(t0 + PER / 2 - E / 2, 0), (t0 + PER / 2 + E / 2, vdd), (t0 + PER - E / 2, vdd), (t0 + PER + E / 2, 0)]
    L.append(f"Vclk clk 0 {S.pwl(tclk)}")
    loads, vecs, outs = [], {}, []
    for p, (kind, pw) in ports.items():
        if p == "clk":
            continue
        for i, b in enumerate(bits(p, pw)):
            if kind == "output":
                loads.append(f"C_{b} {find(b)} 0 2f")
                outs.append(find(b))
                continue
            if p == "clr":
                v = [0] * ncyc
            elif p == "op_add":
                v = [1] * ncyc
            elif p == "op":
                code = OPS.get(op, 0)
                v = [(code >> i) & 1] * ncyc
            elif op == "idle":
                v = [int(rnd.integers(0, 2))] * ncyc
            else:
                v = [int(x) for x in rnd.integers(0, 2, ncyc)]
            vecs.setdefault(p, []).append(v)
            pts = [(0, vdd * v[0])]
            for k in range(1, ncyc):
                tc = k * PER + 0.1e-9                     # inputs change 0.1 ns after the falling clock edge
                pts += [(tc, vdd * v[k - 1]), (tc + E, vdd * v[k])]
            L.append(f"Vi_{b} {find(b)} 0 {S.pwl(pts)}")
    L += loads
    return (dict(body="\n".join(L), analysis=f"tran 20p {ncyc * PER}", vectors=["i(Vdd)", "v(clk)"] + [f"v({o})" for o in outs], tag="conv",
                 corner="tt", temp=27, libs=[LIBX]),
            {"module": mod, "W": w, "op": op, "cells": len(inst), "vecs": vecs, "outs": outs})


def word(vecs, p, k):
    return sum(b[k] << i for i, b in enumerate(vecs[p]))


def expected(info, k):
    v, W, op = info["vecs"], info["W"], info["op"]
    if info["module"] == "conv_bitserial":
        return None
    a, b = word(v, "a_in", k), word(v, "b_in", k)
    msk = (1 << W) - 1
    if info["module"] == "conv_add":
        return (a + b) & msk
    if info["module"] == "conv_xor":
        return a ^ b
    m = word(v, "m_in", k)
    return {"AND": a & b, "OR": a | b, "XOR": a ^ b, "ADD": (a + b) & msk, "SUB": (a - b) & msk,
            "GE": int(a >= b), "SELECT": (a & m) | (b & ~m & msk), "idle": None}[op]


def reduce(w, info):
    t, i = w["time"], w["i(Vdd)"]
    bad = 0
    for k in range(0, N):
        ex = expected(info, k)
        if ex is None:
            continue
        ts = (k + 2) * PER + PER / 2 - 0.2e-9
        got = sum(int(S.at(t, w[f"v({o})"], ts) > 0.6) << j for j, o in enumerate(info["outs"]))
        bad += int(got != ex)
    e = []
    for k in range(2, N + 2):                          # skip the first two cycles (register fill)
        t0 = k * PER + PER / 2 - E / 2
        e.append(S.energy(t, i, 1.2, t0, t0 + PER) * 1e15)
    info = {k: v for k, v in info.items() if k not in ("vecs", "outs")}
    return {**info, "functional_errors": bad, "energy_fJ_per_cycle_mean": float(np.mean(e)), "energy_fJ_per_cycle_max": float(np.max(e)),
            "energy_fJ_per_cycle_min": float(np.min(e)), "cycles": len(e)}


def main():
    pins = convert_cdl()
    pts = []
    for w in (8, 32):
        for op in list(OPS) + ["idle"]:
            pts.append(job("conv_alu", w, pins, op))
    for w in (8, 32):
        pts.append(job("conv_add", w, pins, "ADD"))
        pts.append(job("conv_xor", w, pins, "XOR"))
    pts.append(job("conv_add", 16, pins, "ADD"))
    pts.append(job("conv_add", 4, pins, "ADD"))
    pts.append(job("conv_alu", 1, pins, "ADD"))
    pts.append(job("conv_bitserial", None, pins, "bitserial"))
    if len(sys.argv) > 1 and sys.argv[1] == "smoke":
        pts = pts[:1]
    res = run_eval([j for j, _ in pts], lambda k, w: reduce(w, pts[k][1]), chunk=2,
                   partial=os.path.join(OUT, "partial_conv_energy.json") if len(pts) > 1 else None)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "conv_energy.json" if len(pts) > 1 else "conv_energy_smoke.json"), "w") as f:
        json.dump(res, f, indent=1)
    for r in res:
        print(f"{r['module']:15s} W={r['W']} {r['op']:9s} err {r['functional_errors']} cells {r['cells']:4d} E/cycle {r['energy_fJ_per_cycle_mean']:8.1f} fJ "
              f"[{r['energy_fJ_per_cycle_min']:.0f}..{r['energy_fJ_per_cycle_max']:.0f}]")


if __name__ == "__main__":
    main()
