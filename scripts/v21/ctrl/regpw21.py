"""B6 diagnosis: minimum clock HIGH width for capture, per register variant (SS 1.08 V -40 C and TT).
Hypothesis: dff_q4 / dff_ob3 fail the 0.3 ns-pulse setup/hold test because the larger output stage loads the
slave node, so the minimum high width rises above 0.3 ns (not a permanent capture failure).
Decision: a variant whose minimum high width exceeds 0.5 x the array pulse (511 ps at the leaf, SS) is rejected.
Clock: ONE cbuf + 20 fF per flip-flop (as in the validated setup/hold method), D long stable, Q starts opposite
(.ic), Q load = RES net. (First version shared one cbuf among 8 flip-flops: the overloaded driver turned narrow
pulses into runt pulses - a test artifact, superseded.) The 50 % high width at the clock PIN is reported too.

  python3 scripts/v21/ctrl/regpw21.py   -> results/v2.1/ctrl/regpw21.json
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import simlib as S   # noqa: E402
LIBS = ["compute/boolean_logic.spice", "compute/column_latches.spice", "periphery/ctrl_buffer.spice",
        "v21/datapath_v21.spice", "v21/column_v21.spice", "v21/ctrl/reg_variants.spice"]
VAR = ["dff", "dff_q2", "dff_q4", "dff_ob3"]
WS = [100, 150, 200, 250, 300, 350, 400, 500, 600, 800]
out = {}
for c, vdd, temp in (("ss", 1.08, -40), ("tt", 1.2, 27)):
    L, vec, ics = [f"Vdd vdd 0 {vdd}"], [], []
    for i, W in enumerate(WS):
        t0, e = 0.5e-9, 30e-12
        L.append(f"Vc{i} ci{i} 0 {S.pwl([(0, 0), (t0, 0), (t0 + e, vdd), (t0 + W * 1e-12, vdd), (t0 + W * 1e-12 + e, 0)])}")
        for v in VAR:
            for d in (0, 1):
                n = f"{v}_{i}_{d}"
                L.append(f"XCB_{n} ci{i} ck_{n} vdd 0 cbuf\nCck_{n} ck_{n} 0 20f")
                L.append(f"XF_{n} {'vdd' if d else '0'} ck_{n} q_{n} vdd 0 {v}")
                L.append(f"XA_{n} 0 0 q_{n} vdd 0 at_{n} af_{n} vdd 0 amux21")
                ics.append(f"v(q_{n})={vdd * (1 - d)}")
                vec.append(f"v(q_{n})")
        vec.append(f"v(ck_dff_{i}_1)")
    L.append(".ic " + " ".join(ics))
    w = S.run("\n".join(L), "tran 2e-12 3e-9", vec, tag="regpw", corner=c, temp=temp, libs=LIBS, save_only=True)
    res = {}
    for v in VAR:
        ok = {W: all((float(w[f"v(q_{v}_{i}_{d})"][-1]) > vdd / 2) == bool(d) for d in (0, 1)) for i, W in enumerate(WS)}
        good = [W for W in WS if all(ok[x] for x in WS if x >= W)]
        res[v] = {"min_high_width_ps": min(good) if good else None, "by_width": ok}
    pinw = {}
    for i, W in enumerate(WS):
        ck = w[f"v(ck_dff_{i}_1)"]
        t = w["time"]
        up = [t[k] for k in range(1, len(t)) if ck[k - 1] < vdd / 2 <= ck[k]]
        dn = [t[k] for k in range(1, len(t)) if ck[k - 1] >= vdd / 2 > ck[k]]
        pinw[W] = round((dn[0] - up[0]) * 1e12) if up and dn else None
    res["pin_width_ps_by_source_width"] = pinw
    out[c] = res
    print(c, {v: res[v]["min_high_width_ps"] for v in VAR}, "pin widths", pinw)
json.dump(out, open(os.path.join(REPO, "results/v2.1/ctrl/regpw21.json"), "w"), indent=1)
