"""B3: SG13G2 characterization of the gates used in the control path and the result register.

  python3 scripts/v21/ctrl/char21.py <corner> <vdd> <temp>   -> results/v2.1/ctrl/char21_<pvt>.json

Netlist 1 (inverter grid): FO-f test of `inv` scaled k x (k = 1, 2, 4, 8; 1x = 0.3 / 0.6 um), f = 1, 2, 4, 8, 16.
  Shaping stage S1 (k x, loaded by f copies incl. the DUT) -> DUT (k x, loaded by f copies) -> loads.
  Delay 50 %-50 % both edges, output slew 10-90 / 90-10, energy from the DUT's own rail.
Netlist 2 (input capacitance): every pin driven by its own ideal source (100 ps edges), the other inputs at
  non-controlling levels, output loaded by one 1x inv; C = |Q_edge| / VDD per edge.
Netlist 3 (register): `dff` clk -> Q vs output load (1-40 fF, and the actual RES load: amux21 + wpath21 res
  pin + the dff's own feedback), both Q directions, ideal clock with the measured leaf slew.
Netlist 4 (register pulse width): `dff` with a single clock pulse of width W (and a second pulse after a low
  time L) - minimum high width for capture and minimum low (re-arm) time.
Setup / hold of the same `dff` are taken from the V2 characterization (results/v2/premc/latch_timing.json,
  45 PVT, worst data edge, 20 fF clock load).
"""
import json
import os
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
KS = (1, 2, 4, 8)
FS = (1, 2, 4, 8, 16)


def inv(name, a, y, rail, k):
    return f"X{name} {a} {y} {rail} 0 inv wn={0.3 * k:.2f}u wp={0.6 * k:.2f}u"


def pulse_train(vdd, edge, period, n, t0=0.2e-9):
    p = [(0.0, 0.0)]
    for i in range(n):
        ts = t0 + i * period
        p += [(ts, 0.0), (ts + edge, vdd), (ts + period / 2, vdd), (ts + period / 2 + edge, 0.0)]
    return S.pwl(p)


def inverter_grid(corner, vdd, temp):
    L, vec, per = [], [], 2.0e-9
    L.append(f"Vsrc src 0 {pulse_train(vdd, 30e-12, per, 2)}")
    for k in KS:
        for f in FS:
            n = f"k{k}f{f}"
            L.append(f"Vr_{n} vr_{n} 0 {vdd}")
            L.append(f"Vs_{n} vs_{n} 0 {vdd}")
            L.append(inv(f"P_{n}", "src", f"pre_{n}", f"vs_{n}", k))          # pre-shaper
            L.append(inv(f"S1_{n}", f"pre_{n}", f"a_{n}", f"vs_{n}", k))     # shaping stage
            for i in range(f - 1):
                L.append(inv(f"S1L{i}_{n}", f"a_{n}", f"d1{i}_{n}", f"vs_{n}", k))
            L.append(inv(f"D_{n}", f"a_{n}", f"y_{n}", f"vr_{n}", k))         # DUT
            for i in range(f):
                L.append(inv(f"L{i}_{n}", f"y_{n}", f"z{i}_{n}", f"vs_{n}", k))
            vec += [f"v(a_{n})", f"v(y_{n})", f"i(Vr_{n})"]
    w = S.run("\n".join(L), f"tran 2e-12 {0.2e-9 + 2 * per}", vec, tag="chinv", corner=corner, temp=temp,
              libs=M.LIBS, save_only=True)
    t = w["time"]
    res = {}
    for k in KS:
        for f in FS:
            n = f"k{k}f{f}"
            a, y = w[f"v(a_{n})"], w[f"v(y_{n})"]
            ar, af = xings(t, a, vdd / 2, True), xings(t, a, vdd / 2, False)
            yr, yf = xings(t, y, vdd / 2, True), xings(t, y, vdd / 2, False)
            dif = lambda lst, xs: float(np.mean([(first_after(lst, x) or np.nan) - x for x in xs[:2]]))
            tphl = dif(yf, ar)    # input rises -> output falls
            tplh = dif(yr, af)
            r10, r90 = xings(t, y, 0.1 * vdd, True), xings(t, y, 0.9 * vdd, True)
            f90, f10 = xings(t, y, 0.9 * vdd, False), xings(t, y, 0.1 * vdd, False)
            sr = dif(r90, r10)
            sf = dif(f10, f90)
            m = (t > 0.2e-9) & (t < 0.2e-9 + 2 * per)
            e = -np.trapezoid(w[f"i(Vr_{n})"][m], t[m]) * vdd / 2 * 1e15    # fJ per transition (2 periods, 4 edges -> /2 per cycle)
            res[n] = {"k": k, "fanout": f, "tphl_ps": tphl * 1e12, "tplh_ps": tplh * 1e12,
                      "tp_avg_ps": (tphl + tplh) / 2 * 1e12, "slew_rise_ps": sr * 1e12, "slew_fall_ps": sf * 1e12,
                      "energy_per_cycle_fJ": e}
    return res


PINS = [  # name, instance template with {p} = driven pin node, other pins tied; output load
    ("inv_1x.a", "XD_{n} {p} y_{n} vdd 0 inv wn=0.3u wp=0.6u"),
    ("inv_2x.a", "XD_{n} {p} y_{n} vdd 0 inv wn=0.6u wp=1.2u"),
    ("inv_4x.a", "XD_{n} {p} y_{n} vdd 0 inv wn=1.2u wp=2.4u"),
    ("inv_8x.a", "XD_{n} {p} y_{n} vdd 0 inv wn=2.4u wp=4.8u"),
    ("cbuf_0.6.a", "XD_{n} {p} y_{n} vdd 0 cbuf wn=0.6u wp=1.2u"),
    ("cbuf_1.2.a", "XD_{n} {p} y_{n} vdd 0 cbuf wn=1.2u wp=2.4u"),
    ("cbuf_2.4.a", "XD_{n} {p} y_{n} vdd 0 cbuf wn=2.4u wp=4.8u"),
    ("cbuf_4.8.a", "XD_{n} {p} y_{n} vdd 0 cbuf wn=4.8u wp=9.6u"),
    ("dff.ck(d=0)", "XD_{n} 0 {p} y_{n} vdd 0 dff"),
    ("dff.ck(d=1)", "XD_{n} vdd {p} y_{n} vdd 0 dff"),
    ("dff.d", "XD_{n} {p} ckx_{n} y_{n} vdd 0 dff\nVck_{n} ckx_{n} 0 0"),
    ("RES net load (amux21.res + wpath21.res + dff fb inv)",
     "XA_{n} 0 0 {p} vdd 0 at_{n} af_{n} vdd 0 amux21\nXW_{n} {p} 0 0 vdd 0 0 vdd 0 vdd blx_{n} blbx_{n} wen_{n} vdd vdd 0 wpath21\n"
     "XF_{n} {p} fb_{n} vdd 0 inv\nCbl1_{n} blx_{n} 0 3f\nCbl2_{n} blbx_{n} 0 3f"),
]


def pin_caps(corner, vdd, temp):
    L, vec, edge = [], [], 100e-12
    src = S.pwl([(0, 0), (0.5e-9, 0), (0.5e-9 + edge, vdd), (2e-9, vdd), (2e-9 + edge, 0)])
    L.append(f"Vdd vdd 0 {vdd}")
    for i, (name, tpl) in enumerate(PINS):
        n = f"p{i}"
        L.append(f"Vp_{n} pin_{n} 0 {src}")
        L.append(tpl.format(p=f"pin_{n}", n=n))
        L.append(f"XLD_{n} y_{n} yl_{n} vdd 0 inv")
        vec.append(f"i(Vp_{n})")
    w = S.run("\n".join(L), "tran 2e-12 3.5e-9", vec, tag="chpin", corner=corner, temp=temp, libs=M.LIBS,
              save_only=True)
    t = w["time"]
    out = {}
    for i, (name, _) in enumerate(PINS):
        cur = w[f"i(Vp_p{i})"]
        qr = -np.trapezoid(cur[(t > 0.45e-9) & (t < 1.5e-9)], t[(t > 0.45e-9) & (t < 1.5e-9)])
        qf = np.trapezoid(cur[(t > 1.95e-9) & (t < 3.0e-9)], t[(t > 1.95e-9) & (t < 3.0e-9)])
        out[name] = {"C_rise_fF": qr / vdd * 1e15, "C_fall_fF": qf / vdd * 1e15}
    return out


LOADS = [1e-15, 2e-15, 5e-15, 10e-15, 20e-15, 40e-15, "actual"]


def register_clk_q(corner, vdd, temp, ck_slew):
    """dff clk -> Q vs load; data toggles so every rising clock edge flips Q (0->1, 1->0 alternately)."""
    L, vec = [f"Vdd vdd 0 {vdd}"], []
    per, n = 2.0e-9, 4
    e = ck_slew / 0.8
    ck = [(0.0, 0.0)]
    d = [(0.0, vdd)]
    for i in range(n):
        tc = 0.6e-9 + i * per
        ck += [(tc, 0.0), (tc + e, vdd), (tc + 0.5e-9, vdd), (tc + 0.5e-9 + e, 0.0)]
        nd = 0.0 if i % 2 == 0 else vdd             # data for the NEXT edge
        td = tc + 1.0e-9
        d += [(td, vdd - nd), (td + 50e-12, nd)]
    L.append(f"Vck ck 0 {S.pwl(ck)}")
    L.append(f"Vd d 0 {S.pwl(d)}")
    for i, cl in enumerate(LOADS):
        L.append(f"Vr{i} vr{i} 0 {vdd}")
        L.append(f"XF{i} d ck q{i} vr{i} 0 dff")
        if cl == "actual":
            L.append(f"XA{i} 0 0 q{i} vdd 0 at{i} af{i} vdd 0 amux21")
            L.append(f"XW{i} q{i} 0 0 vdd 0 0 vdd 0 vdd blx{i} blbx{i} wen{i} vdd vdd 0 wpath21")
            L.append(f"Cbx{i} blx{i} 0 3f\nCbbx{i} blbx{i} 0 3f")
        else:
            L.append(f"CL{i} q{i} 0 {cl}")
        vec += [f"v(q{i})", f"i(Vr{i})"]
    vec += ["v(ck)", "v(d)"]
    w = S.run("\n".join(L), f"tran 2e-12 {0.6e-9 + n * per}", vec, tag="chreg", corner=corner, temp=temp,
              libs=M.LIBS, save_only=True)
    t = w["time"]
    cks = xings(t, w["v(ck)"], vdd / 2, True)
    out = {}
    for i, cl in enumerate(LOADS):
        q = w[f"v(q{i})"]
        rec = {"0->1": [], "1->0": []}
        for tc in cks:
            q0 = np.interp(tc - 50e-12, t, q) > vdd / 2
            rising = not q0
            q50 = first_after(xings(t, q, vdd / 2, rising), tc, tc + 1.5e-9)
            qv = first_after(xings(t, q, (0.9 if rising else 0.1) * vdd, rising), tc, tc + 1.5e-9)
            if q50:
                rec["0->1" if rising else "1->0"].append(((q50 - tc) * 1e12, (qv - tc) * 1e12 if qv else None))
        key = "actual RES load" if cl == "actual" else f"{cl * 1e15:.0f} fF"
        out[key] = {dname: {"clk_to_q50_ps": float(np.mean([a for a, _ in v])) if v else None,
                            "clk_to_valid_ps": float(np.mean([b for _, b in v if b])) if v else None}
                    for dname, v in rec.items()}
    return out


def register_pulse_width(corner, vdd, temp, ck_slew, edge=50e-12):
    """Minimum clock HIGH width: dff with Q = 0 (.ic), D = 1, one clock pulse of 50 %-50 % width W -> captured?
    Minimum clock LOW (re-arm) width: pulse 1 captures D = 1, D -> 0 at the falling 50 % of pulse 1, pulse 2
    after a low time L (50 %-50 %) -> Q = 0? Edges: `edge` (fast, so that the 50 % width is well defined for
    narrow pulses; the slew sensitivity of the capture is in register_clk_q / setup-hold)."""
    Ws = [40e-12, 60e-12, 80e-12, 100e-12, 120e-12, 150e-12, 200e-12, 300e-12]
    Ls = [40e-12, 60e-12, 80e-12, 100e-12, 120e-12, 150e-12, 200e-12, 300e-12]
    Lines, vec, ics = [f"Vdd vdd 0 {vdd}"], [], []
    e = edge
    trap = lambda tr, W: [(tr - e / 2, 0), (tr + e / 2, vdd), (tr + W - e / 2, vdd), (tr + W + e / 2, 0)]
    for i, W in enumerate(Ws):
        Lines.append(f"Vw{i} ckw{i} 0 {S.pwl([(0, 0)] + trap(0.5e-9, W))}")
        Lines.append(f"XW{i} vdd ckw{i} qw{i} vdd 0 dff")
        Lines.append(f"XAW{i} 0 0 qw{i} vdd 0 atw{i} afw{i} vdd 0 amux21")
        ics.append(f"v(qw{i})=0")
        vec.append(f"v(qw{i})")
    for i, Lw in enumerate(Ls):
        t1, W1 = 0.5e-9, 0.4e-9
        t2 = t1 + W1 + Lw
        dsw = t1 + W1
        Lines.append(f"Vl{i} ckl{i} 0 {S.pwl([(0, 0)] + trap(t1, W1) + trap(t2, 0.4e-9))}")
        Lines.append(f"Vdl{i} dl{i} 0 {S.pwl([(0, vdd), (dsw, vdd), (dsw + 30e-12, 0)])}")
        Lines.append(f"XL{i} dl{i} ckl{i} ql{i} vdd 0 dff")
        Lines.append(f"XAL{i} 0 0 ql{i} vdd 0 atl{i} afl{i} vdd 0 amux21")
        ics.append(f"v(ql{i})=0")
        vec += [f"v(ql{i})"]
    Lines.append(".ic " + " ".join(ics))
    w = S.run("\n".join(Lines), "tran 2e-12 4e-9", vec, tag="chpw", corner=corner, temp=temp, libs=M.LIBS,
              save_only=True)
    end = lambda n: float(w[n][-1])
    high = [{"W_ps": W * 1e12, "captured": end(f"v(qw{i})") > vdd / 2} for i, W in enumerate(Ws)]
    low = [{"L_ps": Lw * 1e12, "second_capture_ok": end(f"v(ql{i})") < vdd / 2} for i, Lw in enumerate(Ls)]
    return {"edge_ps": e * 1e12, "min_high_width_ps": min((h["W_ps"] for h in high if h["captured"]), default=None),
            "high": high, "min_low_width_ps": min((x["L_ps"] for x in low if x["second_capture_ok"]), default=None),
            "low": low}


def main():
    corner, vdd, temp = sys.argv[1], float(sys.argv[2]), int(float(sys.argv[3]))
    ck_slew = {"ss": 175e-12}.get(corner, 131e-12)     # measured leaf 10-90 rise slew (Phase A)
    t0 = time.time()
    res = {"pvt": [corner, vdd, temp], "ck_slew_10_90_ps": ck_slew * 1e12}
    res["inverter_grid"] = inverter_grid(corner, vdd, temp)
    res["pin_caps"] = pin_caps(corner, vdd, temp)
    res["register_clk_q"] = register_clk_q(corner, vdd, temp, ck_slew)
    res["register_pulse_width"] = register_pulse_width(corner, vdd, temp, ck_slew)
    lt = json.load(open(os.path.join(REPO, "results", "v2", "premc", "latch_timing.json")))["summary"]
    res["register_setup_hold"] = next((s for s in lt if s["corner"] == corner and abs(s["vdd"] - vdd) < 1e-6
                                       and s["temp"] == temp), None)
    g = res["inverter_grid"]
    fo1, fo4 = g["k1f1"]["tp_avg_ps"], g["k1f4"]["tp_avg_ps"]
    tau = (fo4 - fo1) / 3.0
    res["derived"] = {"FO1_ps": fo1, "FO4_ps": fo4, "tau_ps(fit d=tau*(h+p), 1x inv)": tau,
                      "p_inv(parasitic, units of tau)": fo1 / tau - 1,
                      "FO4_by_size_ps": {k: g[f"k{k}f4"]["tp_avg_ps"] for k in KS}}
    res["runtime_s"] = time.time() - t0
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, f"char21_{corner}_{vdd}_{temp}.json"), "w"), indent=1, default=float)
    print(json.dumps(res["derived"], indent=1))
    print(json.dumps(res["pin_caps"], indent=0))
    print(json.dumps(res["register_clk_q"], indent=0))
    print({k: res["register_pulse_width"][k] for k in ("min_high_width_ps", "min_low_width_ps")})


if __name__ == "__main__":
    main()
