"""V2.1 cost-table builder: per-command energy (by component) and latency from retained harness
evidence (results/v2.1/evidence/<run>/summary.json). Transistor-level measured values only;
the operating condition and source run are recorded with every row.

  python3 anal21.py <out.csv> <run> [<run> ...]
Components (rails): cells, precharge, sense, logic (LUT / function select / direct logic),
carry (carry / full adder), rsel (result select), amux (operand mux, OPA register; I_ref:
operand conversion), latches, writeback (write control + drivers), wordline (drivers), row gates,
predecoders, control (global + local buffers), vref.
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
EVID = os.path.join(REPO, "results", "v2.1", "evidence")
COMP = {"cells": ["Vcell"], "precharge": ["Vpre"], "sense": ["Vsa"], "logic": ["Vlog"], "carry": ["Vcar"],
        "rsel": ["Vrsel"], "amux": ["Vamux"], "latches": ["Vlat"], "writeback": ["Vwc", "Vddw"],
        "wordline": ["Vwldrv"], "row_gates": ["Vrow"], "predecoders": ["Vdec"], "control": ["Vcbg", "Vcbl"],
        "vref": ["Vref"]}
COLUMN = ["cells", "precharge", "sense", "logic", "carry", "rsel", "amux", "latches", "writeback"]


def kind(cmd):
    p = eval(cmd)                                  # harness command tuple (written by macro21)
    op = p[0]
    if op == "OP2":
        return f"OP2_{p[4]}" + (f"_{p[3]}" if p[4] in ("logic", "tag") else "")
    if op in ("OPR", "OPB"):
        return f"{op}_{p[3]}" + (f"_{p[2]}" if p[3] in ("logic", "tag") else "")
    if op == "LOCAL":
        return f"LOCAL_{p[1]}_{p[2]}"
    if op == "WB":
        return "WB" + ("_masked" if p[2] is not None else "")
    if op == "WRITE":
        return "WRITE" + ("_masked" if p[3] is not None else "")
    if op == "READ":
        return "READ" + (f"_{p[2]}" if len(p) > 2 else "") + (f"_{p[3]}" if len(p) > 3 else "")
    return op


def rows_for(run):
    s = json.load(open(os.path.join(EVID, run, "summary.json")))
    cfg = s["cfg"]
    acc = {}
    for m in s["commands"]:
        k = kind(m["cmd"])
        a = acc.setdefault(k, {"n": 0, "t": 0.0, "e": {c: 0.0 for c in COMP}, "su": [], "dist": 0.0})
        a["n"] += 1
        a["t"] += m["time_ns"]
        for c, rl in COMP.items():
            a["e"][c] += sum(m["energy_fJ"].get(r, 0.0) for r in rl)
        a["su"] += [x for x in (m.get("res_setup_slack_ps") or []) if x is not None]
        a["dist"] = max(a["dist"], m.get("disturb_V", 0.0))
    # aggregated kinds (occurrence-weighted): OP2_logic, OPR_logic, OPB_logic, OP2_tag, READ_*
    agg = {}
    for k, a in list(acc.items()):
        for pre in ("OP2_logic", "OPR_logic", "OPB_logic", "OP2_tag", "OPR_tag", "OPB_tag", "READ"):
            if k.startswith(pre + "_") or (pre == "READ" and k.startswith("READ")):
                g = agg.setdefault(pre + "*", {"n": 0, "t": 0.0, "e": {c: 0.0 for c in COMP}, "su": [], "dist": 0.0})
                g["n"] += a["n"]
                g["t"] += a["t"]
                for c in COMP:
                    g["e"][c] += a["e"][c]
                g["su"] += a["su"]
                g["dist"] = max(g["dist"], a["dist"])
    for k, g in agg.items():
        acc[k.rstrip("*")] = g if k.rstrip("*") not in acc else acc[k.rstrip("*")]
    out = []
    for k, a in sorted(acc.items()):
        n = a["n"]
        e = {c: a["e"][c] / n for c in COMP}
        tot = sum(e.values())
        col = sum(e[c] for c in COLUMN) / cfg["cols"]
        out.append({"arch": cfg["arch"], "read_single": cfg.get("read_single", False), "rows": cfg["rows"], "cols": cfg["cols"], "virtual_cols": cfg["virtual_cols"],
                    "group": cfg["group"], "wl_driver": cfg["wl_driver"], "corner": cfg["corner"], "vdd": cfg["vdd"],
                    "temp": cfg["temp"], "t_dev": cfg["t_dev"], "t_sa": cfg["t_sa"], "t_lset": cfg["t_lset"],
                    "command": k, "occurrences": n, "time_ns": round(a["t"] / n, 3), "energy_total_fJ": round(tot, 1),
                    "column_part_fJ_per_col": round(col, 1),
                    "shared_part_fJ": round(tot - col * cfg["cols"], 1),
                    **{f"{c}_fJ": round(e[c], 1) for c in COMP},
                    "res_setup_slack_min_ps": round(min(a["su"]), 1) if a["su"] else None,
                    "disturb_max_V": round(a["dist"], 3), "mismatches_in_run": s["n_mismatch"],
                    "evidence": "transistor-level measured (V2.1 harness)", "source_run": run})
    return out


def main():
    out = []
    for run in sys.argv[2:]:
        out += rows_for(run)
    keys = list(out[0])
    with open(sys.argv[1], "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(out)
    for r in out:
        print(f"{r['arch']:6s} {r['corner']} {r['command']:24s} n={r['occurrences']} {r['time_ns']:5.2f} ns "
              f"{r['energy_total_fJ']:7.1f} fJ  col {r['column_part_fJ_per_col']:6.1f}/col  shared {r['shared_part_fJ']:6.1f}")


if __name__ == "__main__":
    main()
