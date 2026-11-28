"""Static 6T cell stability (DC, nominal devices, no Monte Carlo).

Per cell sizing and PVT point:
  hold SNM     butterfly of the two half cells (spice/cells/sram_6t.spice sram6t_half), WL = 0
  read SNM     same with both bitlines at VDD and WL at the given level (0.75 x VDD = V2
               read/compute level; 1.0 x VDD = a conventional full-swing read)
  write trip   with WL at VDD and BLB held at VDD, the BL level at which a cell holding
               q = 1 flips (higher = easier to write)
  leakage      hold-state supply current of one cell, bitlines at VDD, WL = 0
SNM: largest square in the smaller butterfly lobe (45-degree rotation method). Static SNM is
not the compute-time transient disturbance (that is measured by envelope.py / macro runs).

  python3 cellstab.py   -> results/v2/premc/cellstab.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, RESULTS, run_eval        # noqa: E402

OUT = os.path.join(RESULTS, "premc")
LIBS = ["cells/sram_6t.spice"]
CELLS = {
    "project (PD .30 PU .15 AX .15)": dict(wpd=0.30, wpu=0.15, wax=0.15),
    "foundry (PD .30 PU .15 AX .30)": dict(wpd=0.30, wpu=0.15, wax=0.30),
    "AX .20": dict(wpd=0.30, wpu=0.15, wax=0.20),
    "AX .25": dict(wpd=0.30, wpu=0.15, wax=0.25),
    "PD .40 AX .30": dict(wpd=0.40, wpu=0.15, wax=0.30),
}
PVT = [("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125), ("fs", 1.32, 125), ("sf", 1.08, -40),
       ("fs", 1.08, -40), ("sf", 1.32, 125)]


def p(c):
    return f"wpd={c['wpd']}u wpu={c['wpu']}u wax={c['wax']}u l=0.13u"


def vtc_job(c, corner, vdd, temp, wl):
    body = "\n".join([f"Vdd vdd 0 {vdd}", f"Vwl wl 0 {wl}", f"Vbl bl 0 {vdd}", "Vin in 0 0",
                      f"XH in out bl wl vdd 0 sram6t_half {p(c)}"])
    return dict(body=body, analysis=f"dc Vin 0 {vdd} {vdd / 240}", vectors=["v(out)"], tag="vtc",
                corner=corner, temp=temp, libs=LIBS)


def write_job(c, corner, vdd, temp):
    # full cell holding q = 1; BL swept down, BLB at VDD, WL at VDD; q tracked
    body = "\n".join([f"Vdd vdd 0 {vdd}", f"Vwl wl 0 {vdd}", f"Vblb blb 0 {vdd}", f"Vbl bl 0 {vdd}",
                      f"XC bl blb wl q qb vdd 0 sram6t {p(c)}", f".nodeset v(q)={vdd} v(qb)=0"])
    return dict(body=body, analysis=f"dc Vbl {vdd} 0 {-vdd / 240}", vectors=["v(q)", "v(qb)"], tag="wtp",
                corner=corner, temp=temp, libs=LIBS)


def leak_job(c, corner, vdd, temp):
    body = "\n".join([f"Vdd vdd 0 {vdd}", "Vwl wl 0 0", f"Vbl bl 0 {vdd}", f"Vblb blb 0 {vdd}",
                      f"XC bl blb wl q qb vdd 0 sram6t {p(c)}", f".nodeset v(q)={vdd} v(qb)=0"])
    return dict(body=body, analysis="op", vectors=["i(Vdd)", "i(Vbl)", "i(Vblb)"], tag="lk",
                corner=corner, temp=temp, libs=LIBS)


def snm(x, f):
    """Symmetric butterfly: curve A (x, f(x)), curve B (f(y), y). Largest inscribed square."""
    r2 = np.sqrt(2)
    ua, va = (x - f) / r2, (x + f) / r2          # curve A rotated
    ub, vb = (f - x) / r2, (f + x) / r2          # curve B (mirror) rotated
    order = np.argsort(ub)
    ub, vb = ub[order], vb[order]
    u = np.linspace(max(ua.min(), ub.min()), min(ua.max(), ub.max()), 400)
    oa = np.argsort(ua)
    da = np.interp(u, ua[oa], va[oa]) - np.interp(u, ub, vb)
    lobe1 = (-da[u > 0]).max() if (u > 0).any() else 0      # A below B for u > 0
    lobe2 = da[u < 0].max() if (u < 0).any() else 0         # A above B for u < 0
    # for a symmetric cell both lobes are equal; the square side is diagonal / sqrt(2)
    return float(min(abs(lobe1), abs(lobe2)) / r2)


def main():
    jobs, meta = [], []
    for name, c in CELLS.items():
        for corner, vdd, temp in PVT:
            for kind, wl in (("hold", 0.0), ("read75", 0.75 * vdd), ("read100", vdd)):
                jobs.append(vtc_job(c, corner, vdd, temp, wl))
                meta.append((name, corner, vdd, temp, kind))
            jobs.append(write_job(c, corner, vdd, temp))
            meta.append((name, corner, vdd, temp, "write"))
            jobs.append(leak_job(c, corner, vdd, temp))
            meta.append((name, corner, vdd, temp, "leak"))

    def red(i, w):
        name, corner, vdd, temp, kind = meta[i]
        if kind == "write":
            vb, q = w[list(w)[0]], w["v(q)"]
            k = np.nonzero(q < vdd / 2)[0]
            return float(vb[k[0]]) if len(k) else None
        if kind == "leak":
            return float(abs(w["i(Vdd)"][0]) * 1e12)                 # pA
        x = w[list(w)[0]]
        return snm(x, w["v(out)"])
    vals = run_eval(jobs, red, chunk=64)
    out = {}
    for (name, corner, vdd, temp, kind), v in zip(meta, vals):
        d = out.setdefault(name, {}).setdefault(f"{corner} {vdd} {temp}", {})
        d[{"hold": "hold_snm_mV", "read75": "read_snm_wl075_mV", "read100": "read_snm_wl100_mV",
           "write": "write_trip_V", "leak": "hold_leakage_pA"}[kind]] = (v * 1e3 if kind in ("hold", "read75", "read100") else v)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "cellstab.json"), "w") as f:
        json.dump({"cells_um": CELLS, "results": out}, f, indent=1)
    for name, d in out.items():
        print(name)
        for k, v in d.items():
            print("  ", k, {a: (round(b, 1) if b is not None else None) for a, b in v.items()})


if __name__ == "__main__":
    main()
