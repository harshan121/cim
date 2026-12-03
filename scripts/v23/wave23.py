"""V2.3 freeze: repeat the frozen-design verification (verify23, identical configuration and program) with the
waveforms kept, to (1) confirm the stored verify23 results reproduce, (2) split the storage disturbance into low-node
rise and high-node droop, accessed vs unaccessed rows, (3) extract measured phase timings, and (4) provide the
waveform evidence for the timing diagrams of docs/research/v23_final_architecture.md (fig: scripts/v23/fig23w.py).

  python3 scripts/v23/wave23.py [corner ...]  -> results/v2.3/wave23_<corner>.json + results/v2.3/waves/wave23_<corner>.npz
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts")]
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402
import verify23 as V         # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")
WAVES = os.path.join(OUT, "waves")
# signals kept in the npz (column 0 and the rows the program touches; far-end WLs via the virtual column node)
KEEP_ROWS = (0, 5, 6, 10, 11, 12, 13, 14, 15, 16, 17, 63)


def extra_vectors(cfg):
    v = ["v(aen)", "v(ben)", "v(web)", "v(ck_tag)", "v(pchb)", "v(sae1)", "v(sae2)", "v(ck_res)", "v(ck_car)",
         "v(in_aen)", "v(in_ben)", "v(in_web)", "v(in_pchb)", "v(in_sae1)", "v(in_ck_res)", "v(in_ck_car)",
         "v(in_ck_tag)", "v(in_cset)"]
    for c in range(cfg.cols):
        v += [f"v(xu{c}.sa1o)", f"v(xu{c}.sa2o)", f"v(wen{c})"]
    return v


def run(corner):
    cfg = V.cfg_for("i21", corner)
    P, mem = V.program()
    j, info = M.job(cfg, P, mem, tag=f"w23_{corner}")
    V.probes(cfg, j)
    j["vectors"] = list(dict.fromkeys(j["vectors"] + extra_vectors(cfg)))
    w = S.run(**j)
    ev = M.evaluate(w, info)
    st = V.strict(w, info)
    t, vdd = w["time"], cfg.vdd
    ref = json.load(open(os.path.join(OUT, f"verify23_i21_{corner}.json")))
    # disturbance split
    gold = M.golden(cfg, info["xp"], info["ic_mem"], info["ic_latch"])
    gprev = [{"mem": dict(info["ic_mem"]), "tag": [0] * cfg.cols}] + gold
    accessed = lambda p: {x for x in p[1:3] if isinstance(x, int)} if p[0] in ("OP2", "READ") else set()
    dist = []
    for i, ((s0, s1), p) in enumerate(zip(info["wins"], info["xp"])):
        m = (t >= s0 * cfg.tick) & (t <= (s1 + 1) * cfg.tick)
        written = set()
        if p[0] in ("WRITE", "WB"):
            mask = p[3] if p[0] == "WRITE" else p[2]
            for c in range(cfg.cols):
                if (gprev[i]["tag"][c] if mask == "TAG" else (1 if mask is None else mask[c])):
                    written.add((p[1], c))
        acc = accessed(p)
        rec = {"i": i, "cmd": str(p), "low_rise_acc": 0.0, "high_droop_acc": 0.0, "low_rise_unacc": 0.0,
               "high_droop_unacc": 0.0, "half_selected_low_rise": 0.0}
        for (r, c) in info["probe"]:
            if (r, c) in written:
                continue
            q, qb = w[f"v(q{r}_{c})"][m], w[f"v(qb{r}_{c})"][m]
            lo, hi = float(np.max(np.minimum(q, qb))), float(np.max(vdd - np.maximum(q, qb)))
            if p[0] in ("WRITE", "WB") and r == p[1]:          # masked-off (half-selected) cell of the written row
                rec["half_selected_low_rise"] = max(rec["half_selected_low_rise"], lo, hi)
            sfx = "acc" if r in acc else "unacc"
            rec[f"low_rise_{sfx}"] = max(rec[f"low_rise_{sfx}"], lo)
            rec[f"high_droop_{sfx}"] = max(rec[f"high_droop_{sfx}"], hi)
        dist.append(rec)
    # operand retention: every probed cell at the end of the run equals the golden memory
    end = (info["wins"][-1][1] + 1) * cfg.tick
    retention_fail = [(r, c) for (r, c) in info["probe"]
                      if int(S.at(t, w[f"v(q{r}_{c})"], end) > vdd / 2) != gold[-1]["mem"][(r, c)]]
    out = {"doc": __doc__, "corner": corner, "cfg": {k: v for k, v in vars(cfg).items()},
           "reproduces_verify23": {
               "sense_margin_min_mV": [ev["sense_margin_min_mV"], ref["sense_margin_min_mV"]],
               "n_strict_fail": [st["n_strict_fail"], ref["strict"]["n_strict_fail"]],
               "n_mismatch": [ev["n_mismatch"], ref["harness_evaluate"]["n_mismatch"]],
               "disturb_max_V": [ev["disturb_max_V"], ref["harness_evaluate"]["disturb_max_V"]],
               "res_setup_slack_min_ps": [ev["res_setup_slack_min_ps"], ref["harness_evaluate"]["res_setup_slack_min_ps"]]},
           "res_hold_slack_min_ps": ev["res_hold_slack_min_ps"],
           "per_command_margin_mV": [{"i": m["i"], "cmd": m["cmd"], "margin_mV": m.get("sense_margin_min_mV"),
                                      "t_sae_ns": m.get("t_sae_ns")} for m in ev["commands"]],
           "disturb": dist,
           "disturb_summary": {k: max(d[k] for d in dist) for k in dist[0] if k not in ("i", "cmd")},
           "retention_fail_at_end": retention_fail, "n_probe_cells": len(info["probe"]),
           "windows_ticks": info["wins"], "program": [str(p) for p in info["xp"]],
           "wl_edges": V.wl_edges(w, info)}
    json.dump(out, open(os.path.join(OUT, f"wave23_{corner}.json"), "w"), indent=1, default=str)
    os.makedirs(WAVES, exist_ok=True)
    keep = ["time"] + [k for k in extra_vectors(cfg) if k in w]
    keep += [f"v(bl{c})" for c in range(cfg.cols)] + [f"v(blb{c})" for c in range(cfg.cols)]
    keep += [f"v(vref{c})" for c in range(cfg.cols)] + [f"v({x}{c})" for x in ("f", "r", "res", "car", "tag")
                                                         for c in range(cfg.cols)]
    for r in KEEP_ROWS:
        keep += [f"v(wl{r})", f"v(wlr{r})", V.far(cfg, f"wl{r}"), V.far(cfg, f"wlr{r}")]
        keep += [f"v(q{r}_{c})" for c in range(cfg.cols)] + [f"v(qb{r}_{c})" for c in range(cfg.cols)]
    keep += [f"i({r})" for r in M.RAILS]
    keep = [k for k in dict.fromkeys(keep) if k in w]
    np.savez_compressed(os.path.join(WAVES, f"wave23_{corner}.npz"), **{k: w[k].astype(np.float32) for k in keep},
                        windows=np.array(info["wins"]), tick=cfg.tick, vdd=vdd)
    print(corner, "strict", st["n_strict_fail"], "mism", ev["n_mismatch"], "margin", round(ev["sense_margin_min_mV"], 1),
          "ref", round(ref["sense_margin_min_mV"], 1), "disturb", out["disturb_summary"], "hold",
          ev["res_hold_slack_min_ps"], "retention fails", len(retention_fail), flush=True)


if __name__ == "__main__":
    cs = sys.argv[1:] or ["ss", "tt", "ff"]
    with ThreadPoolExecutor(len(cs)) as ex:
        list(ex.map(run, cs))
