#!/usr/bin/env python3
"""Environment check for a migrated V2.1 campaign: rerun the stored instantiated-array case
scale_i21fb_16x8_tt_1.2_27_rs (about 5 min, 0.4 GB) without writing evidence and compare every
metric with the stored summary. Exit status 0 only if all metrics are identical.
"""
import json
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts", "v21"))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import macro21 as M          # noqa: E402
import scale21               # noqa: E402
import simlib as S           # noqa: E402

R, C = 16, 8
cfg = M.Cfg(arch="i21fb", rows=R, cols=C, corner="tt", vdd=1.2, temp=27, t_sa=28, t_dev=26, t_lset=10,
            wl_driver="inv2", group=C, gbuf_wn=2.4, lbuf_wn=2.4, read_single=True, t_sa_load=0)
j, info = M.job(cfg, scale21.program("i21fb", R, C), M.random_mem(R, C, seed=7), tag="envchk")
ev = M.evaluate(S.run(**j), info)
old = json.load(open(os.path.join(REPO, "results/v2.1/evidence/scale_i21fb_16x8_tt_1.2_27_rs/summary.json")))
bad = 0
for k in ("n_mismatch", "res_setup_slack_min_ps", "res_hold_slack_min_ps", "sense_margin_min_mV", "disturb_max_V",
          "energy_total_fJ"):
    same = old[k] == ev[k]
    bad += not same
    print(f"{k:26s} stored {old[k]!s:22s} new {ev[k]!s:22s} {'identical' if same else 'DIFFERENT'}")
print("environment reproduces the stored result" if not bad else f"{bad} metric(s) differ: record this")
sys.exit(1 if bad else 0)
