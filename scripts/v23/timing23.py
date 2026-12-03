"""V2.3 complete-operation timing breakdown, measured on the stored FULL-ARRAY waveforms (no simulation).

For every sense command of the V2.1 scale program (I+ OP2 / OPR / READ; B2 LOADA / OPB / OPR / READ), from the
16 x 64 and 32 x 64 SS arrays:
  1 decode / setup       command start -> precharge enable (3 ticks: ideal controller, not simulated)
  2 precharge            pchb (local, group 0) active -> released; required part = the time after which every
                         bitline is within 10 mV of its final precharged level (measured)
  3 WL propagation       precharge release -> WL-driver output 50 % (row gates + driver + aen buffer)
  4 bitline development  WL-driver output 50 % -> SAE 50 % (local, group 0)
  5 SA + logic           SAE 50 % -> latest column's r (result-select output) final crossing
  6 capture slack        latest r settle -> ck_res 50 % of the column's group (setup margin incl. dff setup)
  7 recovery             ck_res -> command end (strobes released, SAE low, response tick)
  python3 scripts/v23/timing23.py  -> results/v2.3/timing_breakdown.json
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts"), os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts", "v2")]
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402

EVD = os.path.join(REPO, "results", "v2.1", "evidence")
OUT = os.path.join(REPO, "results", "v2.3")


def one(arch, R):
    a_, suf = {"iplus": ("i21fb", "_rs"), "b2": ("conv21", "")}[arch]
    d = os.path.join(EVD, f"scale_{a_}_{R}x64_ss_1.08_-40{suf}")
    if not os.path.exists(os.path.join(d, "waveforms.npz")):
        return None
    meta = json.load(open(os.path.join(d, "meta.json")))
    cfg = M.Cfg(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in meta["cfg"].items()})
    prog = [eval(p) for p in meta["program"]]
    ticks, wins, xp = M.schedule(cfg, prog)
    z = np.load(os.path.join(d, "waveforms.npz"))
    t = z["time"]
    vdd = cfg.vdd
    W = lambda n: z["v_" + n]
    C = cfg.cols
    ng = (C + cfg.group - 1) // cfg.group
    res = []
    for i, ((s0, s1), p) in enumerate(zip(wins, xp)):
        op = p[0]
        if op in ("WRITE", "WB", "LOCAL"):
            continue
        t0, t1 = s0 * cfg.tick, (s1 + 1) * cfg.tick
        if arch == "iplus" and op == "READ" and cfg.read_single:
            wl = f"wlr{p[1]}"
        elif arch == "iplus" and op == "OP2":
            wl = f"wlr{p[2]}"
        elif arch == "iplus" and op == "OPR":
            wl = f"wlr{p[1]}"
        else:
            wl = f"wl{p[1]}"
        sae = ("sae1_g0" if op == "OP2" else "sae2_g0") if arch == "iplus" else "sae_g0"
        pch_on = S.cross(t, W("pchb_g0"), vdd / 2, False, after=t0)          # active low: falls = precharge on
        pch_off = S.cross(t, W("pchb_g0"), vdd / 2, True, after=pch_on or t0)
        # required precharge: all bitlines within 10 mV of their level at precharge release
        req = 0.0
        for c in range(C):
            for ln in (f"bl{c}", f"blb{c}"):
                v = W(ln)
                vf = S.at(t, v, pch_off - 30e-12)
                m = (t >= pch_on) & (t <= pch_off - 30e-12)
                bad = np.nonzero(np.abs(v[m] - vf) > 0.010)[0]
                if len(bad):
                    req = max(req, float(t[m][bad[-1]] - pch_on))
        twl = S.cross(t, W(wl), vdd / 2, True, after=pch_off - 0.1e-9)
        tsae = S.cross(t, W(sae), vdd / 2, True, after=t0)
        r_last, slack = 0.0, []
        has_res = op != "LOADA" and not (len(p) > 4 and p[4] in ("cmp", "cmpsub")) and \
            not (op in ("OPB", "OPR") and len(p) > 3 and p[3] in ("cmp", "cmpsub"))
        for c in range(C if has_res else 0):
            g = c // cfg.group
            ck = S.cross(t, W(f"ck_res_g{g}") if f"v_ck_res_g{g}" in z else W("ck_res_g0"), vdd / 2, True, after=tsae)
            x = W(f"r{c}") - vdd / 2
            m = (t > tsae) & (t < (ck or t1))
            idx = np.nonzero(np.diff(np.sign(x[m])) != 0)[0]
            tr = float(t[m][idx[-1]]) if len(idx) else tsae
            r_last = max(r_last, tr)
            if ck:
                slack.append((ck - tr) * 1e12)
        ck0 = S.cross(t, W(f"ck_res_g{ng - 1}") if f"v_ck_res_g{ng - 1}" in z else W("ck_res_g0"), vdd / 2, True,
                      after=tsae)
        res.append({"i": i, "cmd": str(p), "period_ns": (t1 - t0) * 1e9,
                    "phases_ps": {"1_decode": (pch_on - t0) * 1e12, "2_precharge_alloc": (pch_off - pch_on) * 1e12,
                                  "2_precharge_required": req * 1e12, "3_wl_propagation": (twl - pch_off) * 1e12,
                                  "4_development": (tsae - twl) * 1e12, "5_sa_logic_to_last_r": (r_last - tsae) * 1e12 if has_res else None,
                                  "6_capture_slack_min": min(slack) if slack else None,
                                  "7_recovery_after_ck": (t1 - ck0) * 1e12 if (has_res and ck0) else None}})
    return {"arch": arch, "rows": R, "commands": res}


def main():
    out = {"doc": __doc__}
    for arch in ("iplus", "b2"):
        for R in (16, 32):
            r = one(arch, R)
            if r:
                out[f"{arch}|{R}"] = r
                print("==", arch, R)
                for c in r["commands"]:
                    print(f"  {c['i']:2d} {c['cmd'][:30]:30s} {c['period_ns']:.2f} ns",
                          {k: (round(v) if v is not None else None) for k, v in c["phases_ps"].items()})
    os.makedirs(OUT, exist_ok=True)
    json.dump(out, open(os.path.join(OUT, "timing_breakdown.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
