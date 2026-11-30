"""V2.1: partial evaluation of a completed instantiated-array transient whose saved output lacks
some control-group clocks (save-list bug fixed in 81a16f8). No re-simulation.

  python3 recover21.py <evalfail_evidence_dir> <arch> <rows> <cols> <corner> <vdd> <temp> <t_sa> <t_dev> <t_lset> <read_single> <t_sa_load>

1. Rebuilds the job exactly as scale21.py does and checks that the regenerated netlist is identical to
   the stored tb.sp outside the .control block (only the save list changed since the run).
2. Loads the stored ngspice output (out.txt.gz) and runs evaluate(partial=True): every metric is computed
   as usual. Columns whose group clock is missing get no setup / hold slack and are listed.
3. Writes <name>_PARTIAL/{summary.json, meta.json, README.md} (+ waveforms.npz, gitignored).
"""
import gzip
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import macro21 as M          # noqa: E402
import scale21               # noqa: E402
import simlib as S           # noqa: E402


def strip_control(net):
    return net.split("\n.control")[0]


def main():
    src = sys.argv[1].rstrip("/")
    arch, R, C = sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    corner, vdd, temp = sys.argv[5], float(sys.argv[6]), int(float(sys.argv[7]))
    tsa, tdev, tlset, rs, tsal = int(sys.argv[8]), int(sys.argv[9]), int(sys.argv[10]), sys.argv[11] == "1", int(sys.argv[12])
    cfg = M.Cfg(arch=arch, rows=R, cols=C, corner=corner, vdd=vdd, temp=temp, t_sa=tsa, t_dev=tdev, t_lset=tlset,
                wl_driver="inv2", group=16 if C >= 16 else C, gbuf_wn=2.4, lbuf_wn=2.4, read_single=rs, t_sa_load=tsal)
    prog = scale21.program(arch, R, C)
    j, info = M.job(cfg, prog, M.random_mem(R, C, seed=7), tag="rec")
    regen = S.header(corner=j["corner"], temp=j["temp"], libs=j["libs"]) + "\n" + j["body"] + "\n"
    stored = open(os.path.join(src, "tb.sp")).read()
    same = strip_control(regen).strip() == strip_control(stored).strip()
    print("netlist (outside .control) identical to the stored run:", same)
    if not same:
        sys.exit("regenerated netlist differs from the stored one: not evaluating")
    with gzip.open(os.path.join(src, "out.txt.gz"), "rt") as f:
        names = f.readline().split()
        data = np.loadtxt(f, ndmin=2)
    w = {n: data[:, i] for i, n in enumerate(names)}
    ev = M.evaluate(w, info, partial=True)
    ev["cfg"] = cfg.__dict__
    ev["probe_cells"] = len(info["probe"])
    ev["partial"] = True
    ev["source_run"] = os.path.basename(src)
    name = os.path.basename(src).replace("_EVALFAIL", "") + "_PARTIAL"
    out = os.path.join(os.path.dirname(src), name)
    os.makedirs(out, exist_ok=True)
    json.dump(ev, open(os.path.join(out, "summary.json"), "w"), indent=1, default=str)
    json.dump({"cfg": cfg.__dict__, "program": [str(x) for x in prog], "source": src,
               "method": "evaluate(partial=True) on the stored output of the completed transient; no re-simulation"},
              open(os.path.join(out, "meta.json"), "w"), indent=1, default=str)
    np.savez_compressed(os.path.join(out, "waveforms.npz"), **{k.replace("/", "_"): v for k, v in w.items()})
    miss = ev["slack_columns_missing"]
    print(name, "mismatches", ev["n_mismatch"], "setup", ev["res_setup_slack_min_ps"], "hold", ev["res_hold_slack_min_ps"],
          "margin", ev["sense_margin_min_mV"], "disturb", round(ev["disturb_max_V"], 3), "E", round(ev["energy_total_fJ"]),
          f"slack measured on {C - len(miss)}/{C} columns; missing {miss[0]}-{miss[-1]}" if miss else "all columns")
    for m in ev["mismatches"][:6]:
        print("   ", m)


if __name__ == "__main__":
    main()
