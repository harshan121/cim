"""B6 setup / hold with the VALIDATED V2 method (scripts/v2/latch_timing.py job() + reduce(), imported unchanged).
Only the flip-flop instance and its Q load are substituted in the generated netlist.

  python3 scripts/v21/ctrl/regsh21.py <corner> <vdd> <temp>   -> results/v2.1/ctrl/regsh21_<pvt>.json

Acceptance gate: `dff` with the original 3 fF Q load must reproduce the stored V2 value
(results/v2/premc/latch_timing.json) for this PVT point; otherwise the variant numbers are not used.
DUTs: dff / dff_q2 / dff_q4 / dff_ob3, each with (a) 3 fF and (b) the actual RES net load (amux21 + wpath21).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts", "v2"))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import latch_timing as LT    # noqa: E402  (validated V2 method)
import simlib as S           # noqa: E402
import numpy as np           # noqa: E402


def job_hw(o_c, vdd, temp, kind, v, hw):
    """latch_timing.job() with the clock HIGH time as the only change (LT uses 0.3 ns). Identical otherwise."""
    if abs(hw - 0.3e-9) < 1e-15:
        return LT.job(o_c, vdd, temp, kind, v)
    seq = LT.SETUP if kind == "setup" else LT.HOLD
    PER, E = LT.PER, LT.E
    dpts, cpts = [(0, vdd * (1 - v))], [(0, 0)]
    for k, s in enumerate(seq):
        t0 = k * PER
        tc1 = t0 + 0.2e-9
        cpts += [(tc1, 0), (tc1 + E, vdd), (tc1 + hw, vdd), (tc1 + hw + E, 0)]
        if kind == "setup":
            td = t0 + 1.0e-9
            tc2 = td + s
            dpts += [(t0 + 0.05e-9, vdd * (1 - v)), (td, vdd * (1 - v)), (td + E, vdd * v)]
        else:
            tc2 = t0 + 1.2e-9
            td = tc2 + s
            dpts += [(t0 + 0.05e-9, vdd * (1 - v)), (t0 + 0.6e-9, vdd * (1 - v)), (t0 + 0.6e-9 + E, vdd * v),
                     (td, vdd * v), (td + E, vdd * (1 - v))]
        cpts += [(tc2, 0), (tc2 + E, vdd), (tc2 + hw, vdd), (tc2 + hw + E, 0)]
        dpts += [(t0 + PER - 0.05e-9, dpts[-1][1])]
    L = [f"Vdd vdd 0 {vdd}", f"Vd di 0 {S.pwl(sorted(set(dpts)))}", f"Vc ci 0 {S.pwl(sorted(set(cpts)))}",
         "XD1 di dn vdd 0 inv", "XD2 dn d vdd 0 inv", "Cd d 0 4f",
         "XCB ci ck vdd 0 cbuf", f"Cck ck 0 {LT.C_CK}", "XF d ck q vdd 0 dff", "Cq q 0 3f",
         f".ic v(q)={vdd * (1 - v)}"]
    return (dict(body="\n".join(L), analysis=f"tran 2p {len(seq) * PER}", vectors=["v(d)", "v(ck)", "v(q)"],
                 tag="lt", corner=o_c, temp=temp, libs=LT.LIBS),
            {"corner": o_c, "vdd": vdd, "temp": temp, "kind": kind, "v": v})

LIBS = LT.LIBS + ["v21/datapath_v21.spice", "v21/column_v21.spice", "v21/ctrl/reg_variants.spice"]
RES_LOAD = ("XA 0 0 q vdd 0 at af vdd 0 amux21\nXW q 0 0 vdd 0 0 vdd 0 vdd bx bbx wen vdd vdd 0 wpath21\n"
            "Cb1 bx 0 3f\nCb2 bbx 0 3f")


def main():
    corner, vdd, temp = sys.argv[1], float(sys.argv[2]), int(float(sys.argv[3]))
    hw = float(sys.argv[4]) * 1e-12 if len(sys.argv) > 4 else 0.3e-9
    out = {"pvt": [corner, vdd, temp], "clock_high_ps": hw * 1e12,
           "method": "scripts/v2/latch_timing.py job()/reduce() (clock high time as the only parameter)", "dut": {}}
    for dut in ("dff", "dff_q2", "dff_q4", "dff_ob3"):
        for load in ("3f", "res"):
            r = {}
            for kind in ("setup", "hold"):
                for v in (0, 1):
                    j, info = job_hw(corner, vdd, temp, kind, v, hw)
                    body = j["body"].replace("XF d ck q vdd 0 dff", f"XF d ck q vdd 0 {dut}")
                    if load == "res":
                        body = body.replace("Cq q 0 3f", RES_LOAD)
                    j = dict(j, body=body, libs=LIBS)
                    red = LT.reduce(S.run(**j), info)
                    r[f"{kind}_v{v}_ps"] = red["required_ps"]
                    r["ck_slew_20_80_ps"] = red["ck_slew_20_80_ps"]
            r["t_setup_ps"] = max(r["setup_v0_ps"], r["setup_v1_ps"]) if None not in (r["setup_v0_ps"], r["setup_v1_ps"]) else None
            r["t_hold_ps"] = max(r["hold_v0_ps"], r["hold_v1_ps"]) if None not in (r["hold_v0_ps"], r["hold_v1_ps"]) else None
            out["dut"][f"{dut}@{load}"] = r
            print(f"{dut:8s} @{load:3s}  t_su {r['t_setup_ps']}  t_h {r['t_hold_ps']}  (v0/v1 su {r['setup_v0_ps']}/{r['setup_v1_ps']}"
                  f" h {r['hold_v0_ps']}/{r['hold_v1_ps']})", flush=True)
    ref = next((s for s in json.load(open(os.path.join(REPO, "results/v2/premc/latch_timing.json")))["summary"]
                if s["corner"] == corner and abs(s["vdd"] - vdd) < 1e-6 and s["temp"] == temp), None)
    g = out["dut"]["dff@3f"]
    out["gate"] = {"stored": ref, "reproduced_setup": g["t_setup_ps"], "reproduced_hold": g["t_hold_ps"],
                   "pass": bool(ref and g["t_setup_ps"] is not None and abs(g["t_setup_ps"] - ref["t_setup_ps"]) <= 10
                                and abs(g["t_hold_ps"] - ref["t_hold_ps"]) <= 10)}
    print("GATE", out["gate"])
    sfx = "" if abs(hw - 0.3e-9) < 1e-15 else f"_hw{int(round(hw * 1e12))}"
    json.dump(out, open(os.path.join(REPO, "results", "v2.1", "ctrl", f"regsh21_{corner}_{vdd}_{temp}{sfx}.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
