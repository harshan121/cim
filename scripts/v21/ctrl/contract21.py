"""Gate D: execution-contract validation on the complete 16 x 64 array (shortened worst-path program).

  python3 scripts/v21/ctrl/contract21.py <arch> <corner> <vdd> <temp> <k_local> <k_sense> [--eval]
      -> results/v2.1/evidence/contract_<arch>_16x64_<pvt>_l<k>_s<k>/   (waveforms gitignored)
         results/v2.1/ctrl/contract21_<arch>_<pvt>_l<k>_s<k>.json

Same array, devices, tree, data (seed 7) and timing as the scale21 16 x 64 runs; the ONLY change is the
schedule: k_local idle ticks after every local-transfer strobe (Cfg.t_lpost) and k_sense idle ticks at the end of
every sense command (Cfg.t_spost). Nothing before a strobe moves; the next command starts later.

Program (11 commands; every path the contract must cover):
  0 CAR <- 1                    1 ADD r0 + r15 (carry-dependent arithmetic: consumes and produces CAR)
  2 RES <- CAR (the failing command-12 path: sense-produced CAR -> immediate local consumer)
  3 OPR r2 add (result feedback + carry: consumes RES and CAR back-to-back, produces RES and CAR)
  4 TAG <- 1                    5 TAG <- CAR (consecutive register updates; mixed mask)
  6 WB r9 TAG-masked (tag-dependent writeback of the feedback result)
  7 RES <- 0 (consecutive update immediately before an unmasked writeback)
  8 WB r10 unmasked             9 READ r9   10 READ r10 (writeback followed by read)

Checks:
  * M.evaluate: architectural state after every command (registers, accessed rows incl. written cells), sense margin,
    disturbance, energy (the scale21 criteria).
  * checker21 on RES / CAR / TAG of ALL 64 columns at their own group clock and real D node: capture class,
    setup / hold slack, pulse width (W_MIN), dependency, latest valid time vs the command's OWN window end.
  * Contract: every capture correct_in_window (valid by its own window end) and the completion slack per group.
"""
import json
import os
import sys
import traceback

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import macro21 as M          # noqa: E402
import evidence as EV        # noqa: E402
import checker21 as K        # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(REPO, "results", "v2.1", "ctrl")
W_MIN = {"ss": 290e-12, "tt": 190e-12, "ff": 190e-12}
DEST = {"res": "ck_res", "car": "ck_car", "tag": "ck_tag"}
DNODE = {"res": "r{c}", "tag": "r{c}", "car": "xu{c}.xcl.d"}
PROG = [("LOCAL", "CAR", 1), ("OP2", 0, 15, None, "add"), ("LOCAL", "RES", "CAR"), ("OPR", 2, None, "add"),
        ("LOCAL", "TAG", 1), ("LOCAL", "TAG", "CAR"), ("WB", 9, "TAG"), ("LOCAL", "RES", 0), ("WB", 10, None),
        ("READ", 9), ("READ", 10)]
# array timing of the validated 16 x 64 runs (scheduler commands)
TIMING = {"i21fb": dict(t_sa=28, t_dev=26, t_lset=10, read_single=True),
          "conv21": dict(t_sa=25, t_dev=14, t_lset=10, read_single=False, t_sa_load=16)}


class Wv:
    """Waveform accessor for both naming styles ('v(a.b)' live, 'v_a_b' stored)."""
    def __init__(self, w):
        self.w = w
        self.k = set(w.keys()) if hasattr(w, "keys") else set(w.files)

    def __getitem__(self, k):
        if k in self.k:
            return self.w[k]
        alt = k.replace("v(", "v_").replace("i(", "i_").replace(")", "").replace(".", "_")
        return self.w[alt]

    def get(self, k, d=None):
        try:
            return self[k]
        except KeyError:
            return d


def check(cfg, info, w):
    t = w["time"]
    vdd, tk, C, G = cfg.vdd, cfg.tick, cfg.cols, cfg.group
    ticks, wins, xp = info["ticks"], info["wins"], info["xp"]
    gold = M.golden(cfg, xp, info["ic_mem"], info["ic_latch"])
    t_su, t_h = M.latch_req(cfg)
    lau = {}
    for reg, net in DEST.items():
        lst = []
        for k in range(1, len(ticks)):
            if ticks[k][net] and not ticks[k - 1][net]:
                i = next(i for i, (s0, s1) in enumerate(wins) if s0 <= k <= s1)
                lst.append((i, max(k * tk, 2 * cfg.edge) + cfg.edge / 2))
        lau[reg] = lst
    results, cmds, fails = {}, [], []
    for reg, lst in lau.items():
        for n, (i, tl) in enumerate(lst):
            nxt = lst[n + 1][1] if n + 1 < len(lst) else None
            prev = gold[i - 1][reg] if i else [0] * C
            rows = []
            for c in range(C):
                r = K.check_capture(t, w[f"v({DEST[reg]}_g{c // G})"], w[f"v({DNODE[reg].format(c=c)})"],
                                    w[f"v({reg}{c})"], tl, (wins[i][1] + 1) * tk, prev[c], gold[i][reg][c],
                                    t_su, t_h, vdd, next_launch=nxt, w_min=W_MIN.get(cfg.corner))
                r["col"] = c
                rows.append(r)
            results[(i, reg)] = (rows, tl)

    def latest(reg, i):
        ks = [j for (j, r) in results if r == reg and j < i]
        return results[(max(ks), reg)][0] if ks else None
    for (i, reg), (rows, tl) in sorted(results.items()):
        p = xp[i]
        srcs = ["car"] if (p[0] == "LOCAL" and p[2] == "CAR") else \
            (["res", "car"] if (p[0] == "OPR" and len(p) > 3 and p[3] in ("add", "sub")) else
             (["res"] if p[0] == "OPR" else []))
        cats = {}
        for c, r in enumerate(rows):
            prods = [latest(s, i)[c] for s in srcs if latest(s, i)]
            cat = K.check_dependency(r, prods, t_su) + ("+glitch" if r.get("glitch") else "")
            cats[cat] = cats.get(cat, 0) + 1
        we = (wins[i][1] + 1) * tk
        per_g = {}
        for g in range(C // G):
            gr = [r for r in rows if r["col"] // G == g]
            sw = [r["settle"] for r in gr if r["prev"] != r["new"] and r.get("settle")]
            per_g[g] = {"setup_slack_min_ps": min(r.get("setup_slack", np.inf) for r in gr) * 1e12,
                        "hold_slack_min_ps": min(r.get("hold_slack", np.inf) for r in gr) * 1e12,
                        "completion_slack_ps": (we - max(sw)) * 1e12 if sw else None,
                        "launch_to_valid_ps": (max(sw) - tl) * 1e12 if sw else None,
                        "clock_width_min_ps": min((r.get("pulse_width") or np.inf) for r in gr) * 1e12
                        if any(r.get("pulse_width") for r in gr) else None}
        cmds.append({"i": i, "cmd": str(p), "reg": reg, "categories": cats, "groups": per_g})
        bad = {k: v for k, v in cats.items() if k != "correct_in_window"}
        if bad:
            fails.append({"i": i, "cmd": str(p), "reg": reg, "bad": bad})
    return {"captures": cmds, "contract_failures": fails, "t_su_ps": t_su * 1e12, "t_h_ps": t_h * 1e12}


def main():
    arch, corner, vdd, temp = sys.argv[1], sys.argv[2], float(sys.argv[3]), int(float(sys.argv[4]))
    kl, ks = int(sys.argv[5]), int(sys.argv[6])
    cfg = M.Cfg(arch=arch, rows=16, cols=64, corner=corner, vdd=vdd, temp=temp, wl_driver="inv2", group=16,
                gbuf_wn=2.4, lbuf_wn=2.4, t_lpost=kl, t_spost=ks, **TIMING[arch])
    mem = M.random_mem(16, 64, seed=7)
    j, info = M.job(cfg, PROG, mem, tag="scl")   # "scl": the reduced-job runner treats it as a full array (memory rule)
    extra = [f"v({n}_g{g})" for n in ("ck_car", "ck_tag") for g in range(4)] + \
            [f"v(xu{c}.xcl.d)" for c in range(64)]
    j["vectors"] = list(dict.fromkeys(j["vectors"] + extra))
    name = f"contract_{arch}_16x64_{corner}_{vdd}_{temp}_l{kl}_s{ks}"
    pvt = f"{corner}_{vdd}_{temp}"
    out_json = os.path.join(OUT, f"contract21_{arch}_{pvt}_l{kl}_s{ks}.json")

    def reduce(i, w):
        ev = M.evaluate(w, info, partial=True)
        ev["cfg"] = cfg.__dict__
        try:
            ev["contract"] = check(cfg, info, Wv(w))
        except Exception:                      # keep the waveforms even if the checker fails
            ev["contract_error"] = traceback.format_exc()
        return ev

    if "--eval" in sys.argv:
        z = np.load(os.path.join(REPO, "results", "v2.1", "evidence", name, "waveforms.npz"))
        res = {"contract": check(cfg, info, Wv(z))}
    else:
        res = EV.run_keep([j], [name], reduce=reduce, workers=1, signals=None,
                          metas=[{"cfg": cfg.__dict__, "program": [str(x) for x in PROG]}])[0]
    res["windows_ticks"] = [b - a + 1 for a, b in info["wins"]]
    res["program"] = [str(x) for x in PROG]
    json.dump(res, open(out_json, "w"), indent=1, default=lambda o: float(o) if np.isscalar(o) else str(o))
    c = res.get("contract", {})
    print(name, "mismatches", res.get("n_mismatch"), "contract failures", c.get("contract_failures"))
    for m in c.get("captures", []):
        g = m["groups"]
        cs = [g[k]["completion_slack_ps"] for k in g if g[k]["completion_slack_ps"] is not None]
        print(f"  {m['i']:2d} {m['cmd']:30s} {m['reg']}: {m['categories']}  completion slack min "
              f"{min(cs) if cs else None}  setup {min(g[k]['setup_slack_min_ps'] for k in g):.0f}"
              f"  hold {min(g[k]['hold_slack_min_ps'] for k in g):.0f}")


if __name__ == "__main__":
    main()
