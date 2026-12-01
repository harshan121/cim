"""E4: true idle-bank standby power, per block, I+ vs B2 (reduced circuit; one real column + N cells + N row drivers).

  python3 scripts/v22/stby22.py   -> results/v2.2/e4_standby.json

Idle state (no clocks): WL driver inputs low (all wordlines off), SAE low (StrongARM in reset), registers holding
data, write path disabled (web = 1), column logic static. Two bitline states: precharge held ON (bitlines clamped to
VDD; the worst case for bitline leakage) and precharge OFF (bitlines floating; they settle where the cell leakage puts
them). Cells hold random data (seed 3, 50 % ones).
Per-block rails: Vcell (cells), Vpre (precharge), Vsa (sense amps), Vlog (LUT / operand mux / result select),
Vcar (carry), Vlat (RES / CAR / TAG / B2 OPA registers), Vwc / Vddw (write path), Vwl (row drivers: 2 per row for
I+, 1 for B2), Vref (I+: pin current into the 64-tap chain with its decaps; the generator itself is NOT modelled).
Measurement: average current per rail over the last 2 ns of a 6 ns transient (after the initial-condition
transients settle), times its voltage. A bank = 64 x (column) + rows x (row drivers) + Vref chain (I+).
Not modelled (stated in the report): row decoders, control buffers / trees, the Vref generator, IO.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts"), os.path.join(REPO, "scripts", "v2")]
import simlib as S                     # noqa: E402
import col22 as C                       # noqa: E402
from common import run_eval            # noqa: E402

OUT = os.path.join(REPO, "results", "v2.2")
RAILS = ["Vcell", "Vpre", "Vsa", "Vlog", "Vcar", "Vlat", "Vwc", "Vddw", "Vwl", "Vref"]
T_END = 6e-9


def job(arch, n, corner, pre_on):
    vdd, temp = C.CORNERS[corner]
    rng = np.random.default_rng(3)
    data = rng.integers(0, 2, n)
    L = [f"V{r[1:]} {r[1:].lower()} 0 {vdd}" for r in RAILS if r != "Vref"]
    L = [f"Vcell vcell 0 {vdd}", f"Vpre vpre 0 {vdd}", f"Vsa vsa 0 {vdd}", f"Vlog vlog 0 {vdd}", f"Vcar vcar 0 {vdd}",
         f"Vlat vlat 0 {vdd}", f"Vwc vwc 0 {vdd}", f"Vddw vddw 0 {vdd}", f"Vwl vwl 0 {vdd}", "Vz z 0 0",
         f"Vone one 0 {vdd}", f"Vpchb pchb 0 {0 if pre_on else vdd}"]
    ic = []
    for r in range(n):
        if arch == "iplus":
            for s in ("l", "r"):
                L.append(f"XWD{s}{r} z wl{s}{r} vwl 0 wldrv2 wp=3.0u wn=1.5u")
            L.append(f"XC{r} bl_{r} blb_{r} wll{r} wlr{r} q{r} qb{r} vcell 0 sram6t_split wpd=0.30u wpu=0.15u wax=0.15u l=0.13u")
        else:
            L.append(f"XWD{r} z wl{r} vwl 0 wldrv2 wp=3.0u wn=1.5u")
            L.append(f"XC{r} bl_{r} blb_{r} wl{r} q{r} qb{r} vcell 0 sram6t wpd=0.30u wpu=0.15u wax=0.15u l=0.13u")
        ic += [f"v(q{r})={vdd * data[r]}", f"v(qb{r})={vdd * (1 - data[r])}"]
    for ln in ("bl", "blb"):
        prev = ln
        for r in range(n):
            L += [f"R{ln}{r} {prev} {ln}_{r} 0.53", f"C{ln}{r} {ln}_{r} 0 0.18f"]
            prev = f"{ln}_{r}"
    ic += [f"v(bl)={vdd}", f"v(blb)={vdd}"]
    if arch == "iplus":
        L.append("XU bl blb pchb z z vref_c z z z z z z z one z z one "
                 "z z z z z z z one z one one f r res car tag wen "
                 "vpre vsa vlog vcar vlog vlog vlat vwc vddw 0 col_i21fb")
        L += [f"Vref vref_src 0 {round(0.70 * vdd, 4)}", "Rvpin vref_src vt0 200"]
        for k in range(64):
            L.append(f"XVT{k} vt{k} vt{k + 1} 0 vref_tap rseg=20")
        L.append("Rvc vt64 vref_c 0.001")
    else:
        L.append("XU bl blb pchb z z z z z z z z one z z one z "
                 "z z z z z z z one z one one f r res car tag wen "
                 "vpre vsa vlog vcar vlog vlog vlat vwc vddw 0 col_conv21")
        L.append("Vref vref_src 0 0")
    L.append(".ic " + " ".join(ic))
    vec = [f"i({r})" for r in RAILS]
    libs = C.LIBS + ["v21/column_v21.spice"]
    return dict(body="\n".join(L), analysis=f"tran 20p {T_END}", vectors=vec, tag="c22sb", corner=corner, temp=temp,
                libs=libs), {"arch": arch, "n": n, "corner": corner, "pre_on": pre_on, "vdd": vdd}


def reduce(w, info):
    t = w["time"]
    m = t >= T_END - 2e-9
    vdd = info["vdd"]
    p = {}
    for r in RAILS:
        v = round(0.70 * vdd, 4) if r == "Vref" else vdd
        p[r] = float(-np.trapezoid(w[f"i({r})"][m], t[m]) / (t[m][-1] - t[m][0]) * v * 1e6)   # uW, delivered
    return {**{k: v for k, v in info.items()}, "power_uW": p, "total_uW": sum(p.values())}


def main():
    cases = [(a, n, c, pre) for a in ("iplus", "b2") for n in (64, 128, 256) for c in ("tt", "ff")
             for pre in (True, False)]
    jobs = [job(*x) for x in cases]
    res = run_eval([j for j, _ in jobs], lambda i, w: reduce(w, jobs[i][1]), partial=os.path.join(OUT, "partial_e4.json"))
    # per bank: 64 columns share one set of row drivers and one Vref chain; the column-sim rails (cells, column unit)
    # are per column, the Vwl rail is per bank, Vref per bank
    for r in res:
        p = r["power_uW"]
        per_col = {k: v for k, v in p.items() if k not in ("Vwl", "Vref")}
        r["bank_uW"] = {**{k: 64 * v for k, v in per_col.items()}, "Vwl": p["Vwl"], "Vref": p["Vref"]}
        r["bank_total_uW"] = sum(r["bank_uW"].values())
        r["bank_cells_uW"] = r["bank_uW"]["Vcell"]
        r["bank_periphery_uW"] = r["bank_total_uW"] - r["bank_cells_uW"]
    json.dump({"doc": __doc__, "results": res}, open(os.path.join(OUT, "e4_standby.json"), "w"), indent=1, default=float)
    for r in res:
        print(r["arch"], r["n"], r["corner"], "pre_on" if r["pre_on"] else "pre_off", f"bank {r['bank_total_uW']:.2f} uW",
              {k: round(v, 3) for k, v in r["bank_uW"].items()})


if __name__ == "__main__":
    main()
