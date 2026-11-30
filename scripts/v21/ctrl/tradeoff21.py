"""Architecture trade-off: I+ vs B2 on the matched benchmark suite, under three execution contracts.

  python3 scripts/v21/ctrl/tradeoff21.py <bench.csv> <cols> <corner> [k_local k_sense k_wb] -> results/v2.1/ctrl/tradeoff21_<cols>_<corner>.json

Inputs: bench21 output (measured per-command costs x model command streams; every workload checked for
correctness by the functional model). Contracts (applied identically to both architectures):
  M1 existing schedule          as measured (functionally correct at SS / 64 columns, dependency_root_cause.md)
  M2 fixed completion-in-window every command extended until its result is valid inside its window:
                                + k_local ticks per local transfer, + k_sense per sense command (B2 OP2 = LOADA + OPB
                                = 2 sense commands), + k_wb per writeback / write
  M3 dependency-aware issue     M1 issue times; consumers interlocked (no stalls occur where dependency slack > 0)
Area (ESTIMATED, labelled): transistors x area per transistor (2.5 and 4.0 um^2 incl. routing, analytical range)
  + cells x 2.9 um^2 (I+ split-WL: x1.0-1.2, mid 1.1). Rows = 16 (as simulated).
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
TICK = 0.05
T_COL = {"i21fb": 219, "i21fb_rs": 219, "conv21": 224}
CELL_UM2 = {"i21fb": 2.9 * 1.1, "i21fb_rs": 2.9 * 1.1, "conv21": 2.9}


def main():
    bench, cols, corner = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    kl, ks, kw = (int(x) for x in sys.argv[4:7]) if len(sys.argv) > 6 else (13, 6, 0)
    rows = [r for r in csv.DictReader(open(bench)) if r["arch"] in ("i21fb", "i21fb_rs", "conv21")
            and r["supported"] == "True"]
    out = {"cols": cols, "corner": corner, "contract_extra_ticks": {"local": kl, "sense": ks, "wb": kw},
           "area_note": "ESTIMATED: 2.5-4.0 um^2 per periphery transistor incl. routing; cells 2.9 um^2 (I+ x1.1)",
           "workloads": {}}
    for r in rows:
        a = r["arch"]
        n_sense = int(r["op2"]) * (2 if a == "conv21" else 1) + int(r["opr"]) + int(r["reads"])
        n_local, n_wb = int(r["locals"]), int(r["writebacks"]) + int(r["writes"])
        lat1 = float(r["latency_ns"])
        lat2 = lat1 + TICK * (kl * n_local + ks * n_sense + kw * n_wb)
        e_lane = float(r["energy_fJ_per_lane"])
        area = {k: cols * (T_COL[a] * k + 16 * CELL_UM2[a]) for k in (2.5, 4.0)}
        lanes = int(r["lanes"])
        d = out["workloads"].setdefault(r["workload"], {})
        d[a] = {"correct": r["correct"] == "True", "commands": int(r["commands"]), "energy_fJ_per_lane": e_lane,
                "latency_M1_ns": lat1, "latency_M2_ns": lat2, "latency_M3_ns": lat1,
                "edp_M1_fJns": e_lane * lat1, "edp_M2_fJns": e_lane * lat2,
                "throughput_M1_lane_ops_per_ns": lanes / lat1 * (cols / lanes),
                "throughput_per_mm2_M1_(area 2.5..4.0)": [cols / lat1 / (area[k] * 1e-6) for k in (2.5, 4.0)],
                "word_layout_extra_ns": float(r["word_layout_extra_ns"] or 0),
                "missing": r["missing_costs"]}
    # ratios I+ / B2 (I+ = best of i21fb and i21fb_rs per workload)
    summ = []
    for wl, d in out["workloads"].items():
        if "conv21" not in d:
            continue
        ip = min((d[k] for k in ("i21fb", "i21fb_rs") if k in d), key=lambda x: x["edp_M1_fJns"])
        b = d["conv21"]
        summ.append({"workload": wl, "E_ratio": ip["energy_fJ_per_lane"] / b["energy_fJ_per_lane"],
                     "lat_ratio_M1": ip["latency_M1_ns"] / b["latency_M1_ns"],
                     "lat_ratio_M2": ip["latency_M2_ns"] / b["latency_M2_ns"],
                     "edp_ratio_M1": ip["edp_M1_fJns"] / b["edp_M1_fJns"],
                     "edp_ratio_M2": ip["edp_M2_fJns"] / b["edp_M2_fJns"]})
    out["iplus_over_b2"] = summ
    json.dump(out, open(os.path.join(REPO, "results", "v2.1", "ctrl", f"tradeoff21_{cols}_{corner}.json"), "w"), indent=1)
    print(f"{'workload':16s} E(I+/B2) lat M1  lat M2  EDP M1  EDP M2")
    for s in sorted(summ, key=lambda x: x["workload"]):
        print(f"{s['workload']:16s} {s['E_ratio']:7.2f} {s['lat_ratio_M1']:7.2f} {s['lat_ratio_M2']:7.2f}"
              f" {s['edp_ratio_M1']:7.2f} {s['edp_ratio_M2']:7.2f}")
    import statistics as st
    for k in ("E_ratio", "lat_ratio_M1", "lat_ratio_M2", "edp_ratio_M1", "edp_ratio_M2"):
        v = [s[k] for s in summ]
        print(f"geomean {k}: {st.geometric_mean(v):.3f}  (min {min(v):.2f}, max {max(v):.2f}, n={len(v)})")


if __name__ == "__main__":
    main()
