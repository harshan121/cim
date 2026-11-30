"""B2: correlation of the reduced circuit with the I+ 16 x 64 SS -40 C array (command 12, RES <- CAR).

  python3 scripts/v21/ctrl/corr21.py [corner vdd temp]   -> results/v2.1/ctrl/corr21_<pvt>.json

Initial RES / CAR / TAG of every column = golden state of the full program just before command 12, so
the same 48 registers switch (32 rising, 16 falling). Program: TAG <- 1 (select-line pre-state),
RES <- CAR (measured), TAG <- CAR (the following command, as in the array).
Measured exactly as in phaseA_extract.py (50 % delays, 10 / 90 % receiver-valid).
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
import scale21               # noqa: E402
import simlib as S           # noqa: E402
import reduced21 as R        # noqa: E402
from phaseA_extract import xings, first_after, stats   # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(REPO, "results", "v2.1", "ctrl")


def measure_capture(w, info, i, net="ck_res", q="res", before=None, after=None):
    """Capture of command i: tree delay per group, clk->Q50 / clk->valid per switching column, data sep."""
    cfg = info["cfg"]
    vdd, tk = cfg.vdd, cfg.tick
    t = w["time"]
    s0, s1 = info["wins"][i]
    t0 = s0 * tk
    launch = first_after(xings(t, w[f"v(in_{net})"], vdd / 2, True), t0)
    ng = (cfg.cols + cfg.group - 1) // cfg.group
    leaf = {g: first_after(xings(t, w[f"v({net}_g{g})"], vdd / 2, True), t0) for g in range(ng)}
    out = {"launch_ns": launch * 1e9, "tree_delay_ps": {f"g{g}": (leaf[g] - launch) * 1e12 for g in range(ng)},
           "window_end_ns": (s1 + 1) * tk * 1e9, "check_ns": (s1 + 10) * tk * 1e9}
    cols = []
    for c in range(cfg.cols):
        tc = leaf[c // cfg.group]
        rr = w[f"v(r{c})"]
        tr = [x for x in xings(t, rr, vdd / 2, True) + xings(t, rr, vdd / 2, False) if t0 - 1e-9 < x <= tc]
        row = {"col": c, "sep_ps": (tc - max(tr)) * 1e12 if tr else None}
        if before is not None and before[c] != after[c]:
            rising = after[c] == 1
            qq = w[f"v({q}{c})"]
            q50 = first_after(xings(t, qq, vdd / 2, rising), tc)
            qv = first_after(xings(t, qq, (0.9 if rising else 0.1) * vdd, rising), tc)
            row.update({"switch": "0->1" if rising else "1->0", "clk_to_q50_ps": (q50 - tc) * 1e12 if q50 else None,
                        "clk_to_valid_ps": (qv - tc) * 1e12 if qv else None, "valid_ns": qv * 1e9 if qv else None})
        cols.append(row)
    sw = [c for c in cols if "switch" in c]
    out.update({
        "n_switching": len(sw),
        "clk_to_q50_ps": {d: stats([c["clk_to_q50_ps"] for c in sw if c["switch"] == d]) for d in ("0->1", "1->0")},
        "clk_to_valid_ps": {d: stats([c["clk_to_valid_ps"] for c in sw if c["switch"] == d]) for d in ("0->1", "1->0")},
        "latest_valid_ns": max(c["valid_ns"] for c in sw if c.get("valid_ns")) if sw else None,
        "data_sep_ps": stats([c["sep_ps"] for c in cols]), "columns": cols})
    return out


def main():
    corner, vdd, temp = (sys.argv[1], float(sys.argv[2]), int(float(sys.argv[3]))) if len(sys.argv) > 3 else ("ss", 1.08, -40)
    ncols = int(sys.argv[4]) if len(sys.argv) > 4 else 64      # < 64: first ncols columns of the same pattern
    full = M.Cfg(arch="i21fb", rows=16, cols=64, corner=corner, vdd=vdd, temp=temp, t_sa=28, t_dev=26, t_lset=10,
                 wl_driver="inv2", group=16, gbuf_wn=2.4, lbuf_wn=2.4, read_single=True)
    fprog = scale21.program("i21fb", 16, 64)
    j, finfo = M.job(full, fprog, M.random_mem(16, 64, seed=7))
    gold = M.golden(full, finfo["xp"], finfo["ic_mem"], finfo["ic_latch"])
    init = {k: gold[11][k][:ncols] for k in ("res", "car", "tag")}
    prog = [("LOCAL", "TAG", 1), ("LOCAL", "RES", "CAR"), ("LOCAL", "TAG", "CAR")]
    rcfg = full if ncols == 64 else M.Cfg(**{**full.__dict__, "cols": ncols, "group": min(16, ncols)})
    job, info = R.reduced_job(rcfg, prog, init, tag="corr")
    t0 = time.time()
    w = S.run(**job)
    rt = time.time() - t0
    m = measure_capture(w, info, 1, before=init["res"], after=init["car"])
    ref = json.load(open(os.path.join(OUT, "phaseA.json")))
    res = {"pvt": [corner, vdd, temp], "runtime_s": rt, "reduced": m,
           "transistors": 64 * 183 + 7 * 20 * 5, "netlist_sha256": __import__("hashlib").sha256(job["body"].encode()).hexdigest(),
           "full_array_reference": None}
    res["cols"] = ncols
    m["latest_valid_after_window_end_ps"] = (m["latest_valid_ns"] - m["window_end_ns"]) * 1e3 if m["latest_valid_ns"] else None
    print("cols", ncols, "tree", {k: round(v) for k, v in m["tree_delay_ps"].items()}, "latest valid after window end",
          round(m["latest_valid_after_window_end_ps"]), "ps (harness check +500 ps)")
    if (corner, vdd, temp) == ("ss", 1.08, -40) and ncols == 64:
        T, C12 = ref["ss64_tree"], ref["cmd12"]
        full_ref = {"tree_delay_ps_g0": T["ck_res_delay_rise_ps"]["g0"]["median"],
                    "tree_delay_ps_g3": T["ck_res_delay_rise_ps"]["g3"]["median"],
                    "clk_to_q50_1to0": C12["clk_to_q50_ps"]["1->0"]["median"],
                    "clk_to_q50_0to1": C12["clk_to_q50_ps"]["0->1"]["median"],
                    "clk_to_valid_1to0": C12["clk_to_valid_ps"]["1->0"]["median"],
                    "clk_to_valid_0to1": C12["clk_to_valid_ps"]["0->1"]["median"],
                    "data_sep_min": C12["data_to_clk_sep_ps"]["min"]}
        red = {"tree_delay_ps_g0": m["tree_delay_ps"]["g0"], "tree_delay_ps_g3": m["tree_delay_ps"]["g3"],
               "clk_to_q50_1to0": m["clk_to_q50_ps"]["1->0"]["median"],
               "clk_to_q50_0to1": m["clk_to_q50_ps"]["0->1"]["median"],
               "clk_to_valid_1to0": m["clk_to_valid_ps"]["1->0"]["median"],
               "clk_to_valid_0to1": m["clk_to_valid_ps"]["0->1"]["median"], "data_sep_min": m["data_sep_ps"]["min"]}
        res["full_array_reference"] = full_ref
        res["error"] = {k: {"full": full_ref[k], "reduced": red[k], "abs_ps": red[k] - full_ref[k],
                            "rel_pct": 100 * (red[k] - full_ref[k]) / full_ref[k]} for k in full_ref}
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, f"corr21_{corner}_{vdd}_{temp}" + ("" if ncols == 64 else f"_c{ncols}") + ".json"), "w"), indent=1, default=float)
    print("runtime", round(rt), "s")
    for k, e in (res.get("error") or {}).items():
        print(f"  {k:22s} full {e['full']:7.1f}  reduced {e['reduced']:7.1f}  err {e['abs_ps']:+6.1f} ps ({e['rel_pct']:+.1f} %)")
    if not res.get("error"):
        print({k: m[k] for k in ("tree_delay_ps", "clk_to_q50_ps", "clk_to_valid_ps", "data_sep_ps")})


if __name__ == "__main__":
    main()
