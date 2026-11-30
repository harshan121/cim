"""B6: result-register variants - clk->Q at the actual RES load, setup / hold, pin capacitance, energy, size.

  python3 scripts/v21/ctrl/reg21.py <corner> <vdd> <temp>   -> results/v2.1/ctrl/reg21_<pvt>.json

Variants: dff (existing), dff_q2, dff_q4, dff_ob3 (spice/v21/ctrl/reg_variants.spice).
clk->Q: ideal clock with the measured leaf 10-90 slew (SS 175 ps, TT 131 ps), D toggles between edges so
  every edge flips Q; Q drives the actual RES net (amux21 res pin + wpath21 res pin).
setup / hold: method of scripts/v2/latch_timing.py (clock from cbuf loaded with 20 fF, data from an inverter
  pair, offsets between the 50 % crossings at the DUT pins, one cycle per offset, pass = correct Q after the
  edge; t_su / t_h = smallest passing offset over both data polarities, 10 ps resolution).
"""
import json
import os
import re
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402
from phaseA_extract import xings, first_after   # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(REPO, "results", "v2.1", "ctrl")
LIBS = M.LIBS + ["v21/ctrl/reg_variants.spice"]
VARIANTS = ["dff", "dff_q2", "dff_q4", "dff_ob3"]
PER = 2.0e-9        # clk->Q test period
PER_SH = 3.0e-9     # setup / hold: Q sampled 1.5 ns after clock 2 (clk->valid at the RES load is up to ~0.5 ns + pushout)
SETUP = np.arange(-40e-12, 361e-12, 10e-12)
HOLD = np.arange(-160e-12, 121e-12, 10e-12)


def res_load(L, q, n):
    L.append(f"XA_{n} 0 0 {q} vdd 0 at_{n} af_{n} vdd 0 amux21")
    L.append(f"XW_{n} {q} 0 0 vdd 0 0 vdd 0 vdd bx_{n} bbx_{n} wen_{n} vdd vdd 0 wpath21")
    L.append(f"Cb1_{n} bx_{n} 0 3f\nCb2_{n} bbx_{n} 0 3f")


def clk_q(corner, vdd, temp, slew):
    e = slew / 0.8
    n = 6
    ck, d = [(0.0, 0.0)], [(0.0, vdd)]
    for i in range(n):
        tc = 0.6e-9 + i * PER
        ck += [(tc, 0.0), (tc + e, vdd), (tc + 0.5e-9, vdd), (tc + 0.5e-9 + e, 0.0)]
        nd = 0.0 if i % 2 == 0 else vdd
        d += [(tc + 1.0e-9, vdd - nd), (tc + 1.05e-9, nd)]
    L = [f"Vdd vdd 0 {vdd}", f"Vck ck 0 {S.pwl(ck)}", f"Vd d 0 {S.pwl(d)}"]
    vec = ["v(ck)"]
    for v in VARIANTS:
        L.append(f"Vr_{v} vr_{v} 0 {vdd}")
        L.append(f"XF_{v} d ck q_{v} vr_{v} 0 {v}")
        res_load(L, f"q_{v}", v)
        vec += [f"v(q_{v})", f"i(Vr_{v})"]
    w = S.run("\n".join(L), f"tran 2e-12 {0.6e-9 + n * PER}", vec, tag="regcq", corner=corner, temp=temp, libs=LIBS,
              save_only=True)
    t = w["time"]
    cks = xings(t, w["v(ck)"], vdd / 2, True)
    out = {}
    for v in VARIANTS:
        q = w[f"v(q_{v})"]
        rec = {"0->1": [], "1->0": []}
        for tc in cks[1:]:
            rising = np.interp(tc - 50e-12, t, q) < vdd / 2
            q50 = first_after(xings(t, q, vdd / 2, rising), tc, tc + 1.5e-9)
            qv = first_after(xings(t, q, (0.9 if rising else 0.1) * vdd, rising), tc, tc + 1.5e-9)
            if q50 and qv:
                rec["0->1" if rising else "1->0"].append(((q50 - tc) * 1e12, (qv - tc) * 1e12))
        m = (t > cks[1] - 0.1e-9) & (t < cks[1] - 0.1e-9 + 2 * PER)     # one full Q cycle (two captures)
        E = -np.trapezoid(w[f"i(Vr_{v})"][m], t[m]) * vdd * 1e15 / 2
        out[v] = {k: {"clk_to_q50_ps": float(np.mean([a for a, _ in r])), "clk_to_valid_ps": float(np.mean([b for _, b in r]))}
                  for k, r in rec.items() if r}
        out[v]["energy_per_capture_fJ (incl. Q load)"] = E
    return out


def setup_hold(corner, vdd, temp):
    out = {v: {} for v in VARIANTS + ["ref3f"]}
    for kind, seq in (("setup", SETUP), ("hold", HOLD)):
        for val in (0, 1):
            dp, cp = [(0, vdd * (1 - val))], [(0, 0)]
            for k, s in enumerate(seq):
                t0 = k * PER_SH
                c1, c2 = t0 + 0.3e-9, t0 + 1.3e-9
                cp += [(c1, 0), (c1 + 30e-12, vdd), (c1 + 0.4e-9, vdd), (c1 + 0.43e-9, 0),
                       (c2, 0), (c2 + 30e-12, vdd), (c2 + 0.4e-9, vdd), (c2 + 0.43e-9, 0)]
                if kind == "setup":       # d: not v until (clock2 - s), then v ; back to not v after the cycle
                    td = c2 - s
                    dp += [(t0 + 0.05e-9, vdd * (1 - val)), (td, vdd * (1 - val)), (td + 30e-12, vdd * val),
                           (t0 + 2.9e-9, vdd * val), (t0 + 2.93e-9, vdd * (1 - val))]
                else:                     # d -> v long before clock 2, -> not v at clock2 + h
                    td = c2 + s
                    dp += [(t0 + 0.8e-9, vdd * (1 - val)), (t0 + 0.83e-9, vdd * val), (td, vdd * val),
                           (td + 30e-12, vdd * (1 - val))]
            L = [f"Vdd vdd 0 {vdd}", f"Vd di 0 {S.pwl(dp)}", f"Vc ci 0 {S.pwl(cp)}",
                 "XD1 di dm vdd 0 inv", "XD2 dm d vdd 0 inv", "XCB ci ck vdd 0 cbuf", "Cck ck 0 20f"]
            vec = ["v(d)", "v(ck)"]
            for v in VARIANTS:
                L.append(f"XF_{v} d ck q_{v} vdd 0 {v}")
                res_load(L, f"q_{v}", v)
                vec.append(f"v(q_{v})")
            # control instance: the existing dff with the 3 fF load of the V2 characterization (must give its t_su)
            L.append("XF_ref3f d ck q_ref3f vdd 0 dff\nCq_ref3f q_ref3f 0 3f")
            vec.append("v(q_ref3f)")
            w = S.run("\n".join(L), f"tran 2e-12 {len(seq) * PER_SH}", vec, tag="regsh", corner=corner, temp=temp,
                      libs=LIBS, save_only=True)
            t = w["time"]
            ckr = xings(t, w["v(ck)"], vdd / 2, True)
            dx = sorted(xings(t, w["v(d)"], vdd / 2, True) + xings(t, w["v(d)"], vdd / 2, False))
            for v in VARIANTS + ["ref3f"]:
                q = w[f"v(q_{v})"]
                passes = []
                for k, s in enumerate(seq):
                    t0 = k * PER_SH
                    c2 = first_after(ckr, t0 + 1.0e-9, t0 + 1.9e-9)
                    ok = (np.interp(t0 + 2.8e-9, t, q) > vdd / 2) == bool(val)
                    # actual offset at the pins
                    if kind == "setup":
                        dd = [x for x in dx if t0 + 0.2e-9 < x <= c2 + 0.4e-9]
                        off = (c2 - dd[0]) if dd else None
                    else:
                        dd = [x for x in dx if c2 - 0.3e-9 < x < t0 + 2.85e-9]
                        off = (dd[-1] - c2) if dd else None
                    passes.append((s, off, ok))
                good = [off for s, off, ok in passes if ok and off is not None]
                # setup: smallest passing offset such that all larger offsets pass; hold: likewise
                req = None
                for s, off, ok in sorted(passes, key=lambda x: x[1] if x[1] is not None else 9):
                    pass
                offs = sorted([(off, ok) for s, off, ok in passes if off is not None])
                for i, (off, ok) in enumerate(offs):
                    if all(o for _, o in offs[i:]):
                        req = off
                        break
                out[v][f"{kind}_v{val}_ps"] = req * 1e12 if req is not None else None
    for v in VARIANTS + ["ref3f"]:
        su = [out[v][f"setup_v{k}_ps"] for k in (0, 1)]
        ho = [out[v][f"hold_v{k}_ps"] for k in (0, 1)]
        out[v]["t_setup_ps"] = max(x for x in su if x is not None) if any(x is not None for x in su) else None
        out[v]["t_hold_ps"] = max(x for x in ho if x is not None) if any(x is not None for x in ho) else None
    return out


def size_of(v):
    txt = open(os.path.join(REPO, "spice", "v21", "ctrl", "reg_variants.spice")).read() if v != "dff" else \
        open(os.path.join(REPO, "spice", "compute", "column_latches.spice")).read()
    body = re.search(rf"\.subckt {v} .*?\.ends", txt, re.S).group(0)
    n, w = 0, 0.0
    for line in body.splitlines():
        if line.startswith("XI") or line.startswith("XO"):
            m = re.search(r"wn=([\d.]+)u wp=([\d.]+)u", line)
            wn, wp = (float(m.group(1)), float(m.group(2))) if m else (0.3, 0.6)
            n, w = n + 2, w + wn + wp
        elif line.startswith("XT"):
            n, w = n + 2, w + 0.9
    return {"transistors": n, "gate_width_um": round(w, 2)}


def main():
    corner, vdd, temp = sys.argv[1], float(sys.argv[2]), int(float(sys.argv[3]))
    slew = 175e-12 if corner == "ss" else 131e-12
    t0 = time.time()
    res = {"pvt": [corner, vdd, temp], "ck_slew_10_90_ps": slew * 1e12, "clk_q_actual_RES_load": clk_q(corner, vdd, temp, slew),
           "setup_hold": setup_hold(corner, vdd, temp), "size": {v: size_of(v) for v in VARIANTS}}
    res["runtime_s"] = time.time() - t0
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, f"reg21_{corner}_{vdd}_{temp}.json"), "w"), indent=1, default=float)
    for v in VARIANTS:
        cq = res["clk_q_actual_RES_load"][v]
        sh = res["setup_hold"][v]
        print(f"{v:8s} {res['size'][v]}  clk->valid 0->1 {cq['0->1']['clk_to_valid_ps']:.0f} 1->0 {cq['1->0']['clk_to_valid_ps']:.0f}"
              f" (q50 {cq['0->1']['clk_to_q50_ps']:.0f}/{cq['1->0']['clk_to_q50_ps']:.0f})  E {cq['energy_per_capture_fJ (incl. Q load)']:.1f} fJ"
              f"  t_su {sh['t_setup_ps']}  t_h {sh['t_hold_ps']}")
    print("control: dff @ 3 fF (V2 method):", res["setup_hold"]["ref3f"])


if __name__ == "__main__":
    main()
