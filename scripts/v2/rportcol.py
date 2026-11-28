"""Architectures J (read-isolated 8T) and K (dual read port 10T): representative read column.

A precharged read bitline (RBL) with N two-transistor read ports (M8: gate RWL, M7: gate =
storage node), distributed RC (same per-row values as the 6T bitline - an assumption: the
real RBL is a separate track), readout inverter. The 6T storage core is the project cell.
Port polarity: M7 gate on qb -> RBL discharges when Q = 0, so RBL = AND of the selected
rows (wired); gate on q -> RBL = NOR. One port polarity gives one function per access.

Cases per bitline length N and PVT:
  one     one selected port at the far end discharges (Q = 0), every unselected row
          leaks worst-case (its M7 on, M8 off)
  none    selected rows all Q = 1 (RBL must stay high), unselected rows leak worst-case
  two     two selected rows discharge (fastest)
Read-port device sizes: M7 = M8 = 0.30/0.13 um (assumed; the PDK SRAM has no 8T cell).

  python3 rportcol.py -> results/v2/premc/rport.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, RESULTS, run_eval            # noqa: E402
import arraygen as G                               # noqa: E402

SEG = G.SEG
OUT = os.path.join(RESULTS, "premc")
LIBS = ["cells/sram_6t.spice", "compute/boolean_logic.spice"]
T_PRE, T_EN, T_RD = 0.4e-9, 0.5e-9, 2.0e-9
WRP = 0.30


def job(n, case, o):
    vdd = o.vdd
    L = [f"Vdd vdd 0 {vdd}", f"Vpch pch 0 PWL(0 0 {T_PRE} 0 {T_PRE + 20e-12} {vdd})",
         f"Vrwl rwl 0 PWL(0 0 {T_EN} 0 {T_EN + 20e-12} {vdd} {T_EN + T_RD} {vdd} {T_EN + T_RD + 20e-12} 0)",
         "XP rbl pch vdd vdd sg13_lv_pmos w=0.6u l=0.13u mm_ok=0", "XI rbl rout vdd 0 inv", "Co rout 0 2f"]
    sel = {"one": {n - 1: 0}, "none": {n - 1: 1, 0: 1}, "two": {0: 0, n - 1: 0}}[case]
    prev = "rbl"
    ic = [f"v(rbl)={vdd}"]
    cell = f"wpd={o.wpd} wpu={o.wpu} wax={o.wax} l={o.l}"
    for r in range(n):
        L += [f"R{r} {prev} rbl_{r} {SEG['bl_r_ohm_per_row']}", f"C{r} rbl_{r} 0 {SEG['bl_c_fF_per_row'] * 1e-15}"]
        prev = f"rbl_{r}"
        q = sel.get(r, 0)                       # unselected: Q = 0 -> qb = 1 -> M7 on (worst leakage)
        rw = "rwl" if r in sel else "0"
        L += [f"XC{r} wbl{r} wblb{r} 0 q{r} qb{r} vdd 0 sram6t {cell}", f"Vw{r} wbl{r} 0 {vdd}", f"Vwb{r} wblb{r} 0 {vdd}",
              f"XM8_{r} rbl_{r} {rw} m{r} 0 sg13_lv_nmos w={WRP}u l=0.13u mm_ok=0",
              f"XM7_{r} m{r} qb{r} 0 0 sg13_lv_nmos w={WRP}u l=0.13u mm_ok=0"]
        ic += [f"v(q{r})={vdd * q}", f"v(qb{r})={vdd * (1 - q)}"]
    L.append(".ic " + " ".join(ic))
    vec = ["v(rbl)", "v(rout)", "i(Vdd)"] + [f"v(q{r})" for r in sel] + [f"v(qb{r})" for r in sel]
    return dict(body="\n".join(L), analysis=f"tran 5p {T_EN + T_RD + 0.5e-9}", vectors=vec, tag="rport",
                corner=o.corner, temp=o.temp, libs=LIBS), {"n": n, "case": case, "o": o, "sel": sel}


def reduce(w, info):
    o = info["o"]
    t = w["time"]
    rbl, rout = w["v(rbl)"], w["v(rout)"]
    vm = o.vdd / 2
    tc = S.cross(t, rbl, vm, False, after=T_EN)
    dist = 0.0
    for r, q in info["sel"].items():
        x = w[f"v(q{r})"] if q == 0 else o.vdd - w[f"v(q{r})"]
        dist = max(dist, float(np.max(np.abs(x[t > T_EN]))))
    return {"n": info["n"], "case": info["case"], "corner": o.corner, "vdd": o.vdd, "temp": o.temp,
            "t_cross_half_vdd_ns": None if tc is None else (tc - T_EN) * 1e9,
            "rbl_at_end_V": float(S.at(t, rbl, T_EN + T_RD)), "rbl_min_V": float(rbl[t > T_EN].min()),
            "storage_disturb_V": dist, "inv_out_end_V": float(S.at(t, rout, T_EN + T_RD))}


def main():
    pvt = [("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125), ("fs", 1.32, 125), ("sf", 1.08, -40)]
    pts = [job(n, case, G.Opts(corner=c, vdd=v, temp=t)) for n in (16, 32, 64, 128, 256)
           for case in ("one", "none", "two") for c, v, t in pvt]
    res = run_eval([j for j, _ in pts], lambda i, w: reduce(w, pts[i][1]), chunk=8,
                   partial=os.path.join(OUT, "partial_rport.json"))
    with open(os.path.join(OUT, "rport.json"), "w") as f:
        json.dump(res, f, indent=1)
    for r in res:
        print(r)


if __name__ == "__main__":
    main()
