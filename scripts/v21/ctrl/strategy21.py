"""Performance cost of timing closure: three scheduling strategies, applied identically to I+ and B2.

  python3 scripts/v21/ctrl/strategy21.py <cost_table.csv> <corner> <cols> <contract_k.json> [out_tag]
      -> results/v2.1/ctrl/strategy21_<cols>_<corner>[_tag].json

Command streams: bench21.workloads (the functional model; every workload checked for correctness there).
Costs: the MEASURED per-command (energy, time) table (bench21.load_table). Strategies (k in ticks of 50 ps):
  M1  reference: the existing schedule (VIOLATES the own-window completion contract for local transfers at SS)
  A   uniform: every command +k_A (k_A = the worst primitive need, so every result is valid in its own window)
  B   primitive-specific: + k_local per local transfer, + k_sense per sense command (B2 OP2 = LOADA + OPB = 2),
      + k_wb per write / writeback
  C   dependency-aware: M1 issue times (consumers interlocked; at 64 columns no stall occurs: every measured producer
      -> consumer pair has setup slack >= 153 ps at SS, i.e. above the 100 ps guard), plus ONE completion tail for
      the workload's final command (its class need: local / sense / wb), so the final result is valid when the
      workload is declared complete
Idle energy of the extension ticks: bounded above by the quietest measured 1 ns window of the full-array runs
(contract_k.json "idle_power_uW_upper"); reported as a separate upper-bound energy.
Area (ESTIMATED, as tradeoff21): cols x (column transistors x 2.5..4.0 um^2 + 16 cells x cell area).
"""
import json
import os
import random
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, REPO)
import bench21 as B          # noqa: E402

TICK = 0.05
T_COL = {"i21fb": 219, "i21fb_rs": 219, "conv21": 224}
CELL_UM2 = {"i21fb": 2.9 * 1.1, "i21fb_rs": 2.9 * 1.1, "conv21": 2.9}
GROUPS = {"add": ["add4", "add8", "add16", "add32"], "mul": ["mul4", "mul8", "mul16"],
          "acc": ["acc84", "acc88", "acc816", "acc832"], "madd": ["madd8", "madd16", "madd32"]}


def cls(kind):
    if kind.startswith("LOCAL"):
        return "local"
    if kind.startswith(("WB", "WRITE")):
        return "wb"
    return "sense"


def main():
    path, corner, C, kpath = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
    tag = ("_" + sys.argv[5]) if len(sys.argv) > 5 else ""
    K = json.load(open(kpath))
    tables = B.load_table(path, corner, C)
    W = B.workloads(random.Random(1))
    out = {"cols": C, "corner": corner, "contract_k": K, "workloads": {}, "rates": {}}
    for arch in ("i21fb_rs", "conv21"):
        if arch not in tables:
            continue
        ka = K["arch"][arch.replace("_rs", "")]
        kA = max(ka["local"], ka["sense"], ka["wb"])
        p_idle = K["idle_power_uW_upper"][arch.replace("_rs", "")] * 1e-6
        # per-primitive windows (ns) and sustainable command rates
        rates = {}
        for k, (e, t) in sorted(tables[arch].items()):
            c = cls(k)
            rates[k] = {"class": c, "M1_ns": t, "A_ns": t + kA * TICK, "B_ns": t + ka[c] * TICK, "C_ns": t,
                        "rate_M1_per_ns": 1 / t, "rate_B_per_ns": 1 / (t + ka[c] * TICK)}
        out["rates"][arch] = rates
        for name, f in W.items():
            try:
                cmds, ok, info = f(arch)
            except ValueError:
                continue
            E, T, miss = B.price(cmds, tables[arch], arch)
            ks = [k for p in cmds for k in B.kinds(p, arch)]
            n = {c: sum(1 for k in ks if cls(k) == c) for c in ("local", "sense", "wb")}
            extA = kA * len(ks)
            extB = sum(ka[c] * n[c] for c in n)
            extC = ka[cls(ks[-1])] if ks else 0
            lat = {"M1": T, "A": T + extA * TICK, "B": T + extB * TICK, "C": T + extC * TICK}
            e_idle = {s: (lat[s] - T) * 1e-9 * p_idle * 1e15 for s in lat}            # fJ, upper bound
            area = {a: C * (T_COL[arch] * a + 16 * CELL_UM2[arch]) for a in (2.5, 4.0)}  # um^2 (estimated)
            out["workloads"].setdefault(name, {})[arch] = {
                "correct": ok, "commands": len(ks), "n": n, "last": ks[-1] if ks else None, "missing": miss,
                "energy_fJ": E, "energy_idle_upper_fJ": e_idle, "latency_ns": lat,
                "edp_fJns": {s: E * lat[s] for s in lat},
                "edp_upper_fJns": {s: (E + e_idle[s]) * lat[s] for s in lat},
                "throughput_ops_per_ns_per_mm2": {s: [C / lat[s] / (area[a] * 1e-6) for a in (2.5, 4.0)] for s in lat}}
    # ratios I+ / B2 per strategy
    summ = {}
    for s in ("M1", "A", "B", "C"):
        r = []
        for name, d in out["workloads"].items():
            if "i21fb_rs" in d and "conv21" in d:
                i, b = d["i21fb_rs"], d["conv21"]
                r.append({"workload": name, "E": i["energy_fJ"] / b["energy_fJ"],
                          "lat": i["latency_ns"][s] / b["latency_ns"][s],
                          "edp": i["edp_fJns"][s] / b["edp_fJns"][s],
                          "edp_upper": i["edp_upper_fJns"][s] / b["edp_upper_fJns"][s]})
        summ[s] = {"geomean": {k: st.geometric_mean([x[k] for x in r]) for k in ("E", "lat", "edp", "edp_upper")},
                   "b2_better_latency": sorted(x["workload"] for x in r if x["lat"] > 1.0),
                   "b2_better_edp": sorted(x["workload"] for x in r if x["edp"] > 1.0),
                   "n": len(r), "per_workload": r}
    out["iplus_over_b2"] = summ
    # cost of closure per architecture (geomean latency / EDP relative to M1)
    out["closure_cost"] = {}
    for arch in ("i21fb_rs", "conv21"):
        L = [d[arch] for d in out["workloads"].values() if arch in d]
        out["closure_cost"][arch] = {s: {"latency_x": st.geometric_mean([x["latency_ns"][s] / x["latency_ns"]["M1"] for x in L]),
                                         "edp_upper_x": st.geometric_mean([x["edp_upper_fJns"][s] / x["edp_fJns"]["M1"] for x in L])}
                                     for s in ("A", "B", "C")}
    json.dump(out, open(os.path.join(REPO, "results", "v2.1", "ctrl", f"strategy21_{C}_{corner}{tag}.json"), "w"),
              indent=1, default=float)
    print("closure cost (geomean over workloads, x M1):")
    for a, d in out["closure_cost"].items():
        print(" ", a, {s: (round(v["latency_x"], 3), round(v["edp_upper_x"], 3)) for s, v in d.items()})
    print("I+ / B2 geomean:")
    for s, d in summ.items():
        print(f"  {s}: " + ", ".join(f"{k} {v:.3f}" for k, v in d["geomean"].items()) +
              f"  | B2 faster: {d['b2_better_latency']}")
    print("latency (ns) I+ / B2 by strategy:")
    for g, names in GROUPS.items():
        for nm in names:
            d = out["workloads"].get(nm, {})
            if "i21fb_rs" in d and "conv21" in d:
                print(f"  {nm:7s} " + "  ".join(f"{s}: {d['i21fb_rs']['latency_ns'][s]:7.1f}/{d['conv21']['latency_ns'][s]:7.1f}"
                                            for s in ("M1", "A", "B", "C")))


if __name__ == "__main__":
    main()
