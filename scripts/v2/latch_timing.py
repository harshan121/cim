"""Setup and hold time of the column result / carry / tag flip-flop (spice/compute/column_latches.spice
`dff`), deterministic over the 45 PVT points (no Monte Carlo).

The DUT is driven like it is in the macro: data from an inverter pair (the slew of the
function-select output), clock from the strobe buffer `cbuf` loaded with C_CK (the slew of the
buffered ck_res net of a 4-column macro, about 150 ps 20-80 % at SS / 1.08 V / -40 C).
Offsets are measured at the DUT pins between the 50 % crossings of d and ck.

  setup  cycle k: clock 1 captures not v (long setup), d -> v, clock 2 at offset s_k after the
         d edge; pass when q = v after clock 2.  t_su = smallest passing s (both polarities).
  hold   clock 1 captures not v, d -> v long before clock 2, d -> not v at offset h_k after
         clock 2; pass when q = v.  t_hold = smallest passing h (h < 0: d changes before ck).
One transient per PVT point and polarity holds all offsets (one per 2 ns cycle).

  python3 latch_timing.py   -> results/v2/premc/latch_timing.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, RESULTS, run_eval           # noqa: E402
import premc as P                                  # noqa: E402

OUT = os.path.join(RESULTS, "premc")
LIBS = ["compute/boolean_logic.spice", "compute/column_latches.spice", "periphery/ctrl_buffer.spice"]
PER = 2.0e-9
C_CK = 20e-15
SETUP = np.arange(-60e-12, 401e-12, 10e-12)
HOLD = np.arange(-200e-12, 201e-12, 10e-12)
E = 30e-12


def job(o_c, vdd, temp, kind, v):
    seq = SETUP if kind == "setup" else HOLD
    dpts, cpts = [(0, vdd * (1 - v))], [(0, 0)]
    for k, s in enumerate(seq):
        t0 = k * PER
        tc1 = t0 + 0.2e-9
        cpts += [(tc1, 0), (tc1 + E, vdd), (tc1 + 0.3e-9, vdd), (tc1 + 0.3e-9 + E, 0)]
        if kind == "setup":
            td = t0 + 1.0e-9
            tc2 = td + s
            dpts += [(t0 + 0.05e-9, vdd * (1 - v)), (td, vdd * (1 - v)), (td + E, vdd * v)]
        else:
            tc2 = t0 + 1.2e-9
            td = tc2 + s
            dpts += [(t0 + 0.05e-9, vdd * (1 - v)), (t0 + 0.6e-9, vdd * (1 - v)), (t0 + 0.6e-9 + E, vdd * v),
                     (td, vdd * v), (td + E, vdd * (1 - v))]
        cpts += [(tc2, 0), (tc2 + E, vdd), (tc2 + 0.3e-9, vdd), (tc2 + 0.3e-9 + E, 0)]
        dpts += [(t0 + PER - 0.05e-9, dpts[-1][1])]
    # the ideal sources are pre-skewed by the measured driver delays; offsets are re-measured at the pins
    L = [f"Vdd vdd 0 {vdd}", f"Vd di 0 {S.pwl(sorted(set(dpts)))}", f"Vc ci 0 {S.pwl(sorted(set(cpts)))}",
         "XD1 di dn vdd 0 inv", "XD2 dn d vdd 0 inv", "Cd d 0 4f",
         "XCB ci ck vdd 0 cbuf", f"Cck ck 0 {C_CK}", "XF d ck q vdd 0 dff", "Cq q 0 3f",
         f".ic v(q)={vdd * (1 - v)}"]
    return (dict(body="\n".join(L), analysis=f"tran 2p {len(seq) * PER}", vectors=["v(d)", "v(ck)", "v(q)"],
                 tag="lt", corner=o_c, temp=temp, libs=LIBS),
            {"corner": o_c, "vdd": vdd, "temp": temp, "kind": kind, "v": v})


def reduce(w, info):
    t, d, ck, q = w["time"], w["v(d)"], w["v(ck)"], w["v(q)"]
    vdd, v, kind = info["vdd"], info["v"], info["kind"]
    seq = SETUP if kind == "setup" else HOLD
    rows = []
    for k, s in enumerate(seq):
        t0 = k * PER
        # second clock rising edge of the cycle
        c1 = S.cross(t, ck, vdd / 2, True, after=t0 + 0.1e-9)
        c2 = S.cross(t, ck, vdd / 2, True, after=c1 + 0.4e-9)
        if kind == "setup":
            de = S.cross(t, d, vdd / 2, bool(v), after=t0 + 0.8e-9)
            off = c2 - de if de is not None and de < t0 + PER else None
        else:
            de = S.cross(t, d, vdd / 2, not v, after=t0 + 0.7e-9)
            off = de - c2 if de is not None and de < t0 + PER else None
        qv = S.at(t, q, t0 + PER - 0.1e-9) > vdd / 2
        rows.append({"nominal_ps": round(s * 1e12), "offset_ps": None if off is None else round(off * 1e12, 1),
                     "pass": bool(qv == bool(v))})
    ok = [r for r in rows if r["pass"] and r["offset_ps"] is not None]
    bad = [r for r in rows if not r["pass"] and r["offset_ps"] is not None]
    # requirement: smallest offset such that every larger offset passes
    req = None
    if ok:
        lim = max((r["offset_ps"] for r in bad), default=-1e9)
        cand = [r["offset_ps"] for r in ok if r["offset_ps"] > lim]
        req = min(cand) if cand else None
    i = int(np.searchsorted(t, 0.2e-9))
    slew = None
    a, b = S.cross(t, ck, 0.2 * vdd, True, after=0.1e-9), S.cross(t, ck, 0.8 * vdd, True, after=0.1e-9)
    if a is not None and b is not None:
        slew = round((b - a) * 1e12, 1)
    return {**info, "required_ps": req, "ck_slew_20_80_ps": slew, "rows": rows}


def main():
    pts = [job(c, v, t, kind, val) for c, v, t in P.FULL for kind in ("setup", "hold") for val in (0, 1)]
    res = run_eval([j for j, _ in pts], lambda i, w: reduce(w, pts[i][1]), chunk=40,
                   partial=os.path.join(OUT, "partial_latch_timing.json"))
    summ = {}
    for r in res:
        k = (r["corner"], r["vdd"], r["temp"])
        s = summ.setdefault(k, {"corner": k[0], "vdd": k[1], "temp": k[2]})
        key = f"t_{r['kind']}_ps"
        s[key] = None if r["required_ps"] is None or s.get(key, -1e9) is None else max(s.get(key, -1e9), r["required_ps"])
        s["ck_slew_20_80_ps"] = r["ck_slew_20_80_ps"]
    out = {"dut": "dff (column_latches.spice)", "ck_load_F": C_CK, "summary": list(summ.values()), "points": res}
    with open(os.path.join(OUT, "latch_timing.json"), "w") as f:
        json.dump(out, f, indent=1)
    for s in sorted(summ.values(), key=lambda x: -(x.get("t_setup_ps") or 0))[:10]:
        print(s)


if __name__ == "__main__":
    main()
