"""V2.3 freeze: final workload-level comparison A2 vs A0 / A1 / B0 / B1 and energy-method audit (no new SPICE).

Inputs (all committed):
  results/v2.3/ppa23_<opt>.json   per-command transistor-level runs (64 rows x 4 cols + 60 virtual WL cols, TT;
                                  A1 / A2 / B1 with the verified frozen schedule, t_gw 12 — see cfg in each file)
  scripts/v23/arch23.py           workload command streams (functional, checked against Python arithmetic)
  characterization/v21_primitive_costs_tt64.csv   control + Vref energy of the measured 16 x 64 arrays
Pricing is ppa23.price_rows (identical to `ppa23.py price`). Per workload and option this script adds the command
statistics, EDP, scratch rows and throughput, the four A2 comparisons (geomeans, wins, best / worst), the energy
decomposition (measured 4-column circuit vs extrapolated 64 x 64 bank, by component) and the sensitivity of the
conclusions to the borrowed control / Vref energy.
  python3 scripts/v23/final23.py  -> results/v2.3/final23.json, results/v2.3/final23_tables.md
"""
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts"), REPO]
import ppa23 as P            # noqa: E402
import arch23 as AR          # noqa: E402
from cim.v21.machine import Machine21   # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")
OPTS = ["A0", "A1", "A2", "B0", "B1"]
ORG = {"A0": "A", "A1": "A", "A2": "B", "B0": "B2", "B1": "B2"}
LANES = 64
g = lambda x: math.exp(sum(map(math.log, x)) / len(x))


# --------------------------------------------------------------------------- per-command tables by component
def tables(kctrl=1.0, part="total", ctrl_src="16x64"):
    """name -> (table, run) like ppa23.costs, with the control + Vref part scaled by kctrl, or replaced by the
    4-column run's own measured control rails (ctrl_src='4col', a lower bound), or a single component only."""
    out = {}
    for n in OPTS:
        d = json.load(open(os.path.join(OUT, f"ppa23_{n}.json")))
        arch = d["arch"]
        ct = P.ctrl_table(arch)
        Pp = [eval(c["cmd"]) for c in d["cmds"]]
        sf = {i for i in range(len(Pp) - 1) if arch == "i21" and Pp[i + 1][0] == "WB" and P.makes_res(Pp[i])}
        t = {}
        for i, c in enumerate(d["cmds"]):
            k = P.cmd_key(c["cmd"], arch)
            ck = k.replace("READ_tag", "READ")
            ctrl = ct.get(ck, ct.get("WB", 0.0)) if ctrl_src == "16x64" else c["E_ctrl4_fJ"]
            comp = {"col": 16 * c["E_col4_fJ"], "row": c["E_row_fJ"], "ctrl": kctrl * ctrl,
                    "measured4": c["E_total4_fJ"]}
            e = comp["col"] + comp["row"] + comp["ctrl"] if part == "total" else comp[part]
            kk = k + ("|s" if i in sf else "|w" if i - 1 in sf else "")
            t.setdefault(kk, (e, c["time_ns"]))
        out[n] = (t, d)
    return out


def priced(**kw):
    rows, _ = P.price_rows(tables(**kw))
    return {(r["workload"], r["opt"]): r for r in rows}


# --------------------------------------------------------------------------- command statistics
def stats(wl, n):
    org = ORG[n]
    peeked = set()
    orig = Machine21.peek

    def peek(self, rows, signed=False):
        peeked.update(rows)
        return orig(self, rows, signed)
    Machine21.peek = peek
    try:
        cmds, ok, used = AR.run_one(org, AR.wl_defs(random.Random(7))[wl][1], 7)
    finally:
        Machine21.peek = orig
    b2 = org == "B2"
    if org == "B":
        stream = AR.fuse(cmds)
        instr = len(stream)
        fused = sum(1 for x in stream if len(x) == 2)
    else:
        instr = sum(len(AR.kind(p, b2)) for p in cmds)
        fused = 0
    sense = sum(len([k for k in AR.kind(p, b2) if k.startswith(("OP2", "OPB", "OPR", "READ", "LOADA"))])
                for p in cmds)
    writes = sum(1 for p in cmds if p[0] in ("WB", "WRITE"))
    local = sum(1 for p in cmds if p[0] == "LOCAL")
    written = {p[1] for p in cmds if p[0] in ("WB", "WRITE")}
    scratch = sorted(written - peeked)
    return {"correct": ok, "instructions": instr, "fused": fused, "sense_ops": sense, "writes": writes,
            "local_ops": local, "feedback_ops": sum(1 for p in cmds if p[0] == "OPR"),
            "scratch_rows": len(scratch), "rows_used": used}


def compare(R, W, x, y):
    """ratios x / y over workloads W (x = A2)."""
    e = [R[(w, x)]["energy_pJ"] / R[(w, y)]["energy_pJ"] for w in W]
    t = [R[(w, x)]["latency_ns"] / R[(w, y)]["latency_ns"] for w in W]
    edp = [a * b for a, b in zip(e, t)]
    best = min(zip(edp, W))
    worst = max(zip(edp, W))
    return {"vs": y, "energy_ratio_gm": round(g(e), 4), "latency_ratio_gm": round(g(t), 4),
            "speedup_gm": round(1 / g(t), 4), "edp_ratio_gm": round(g(edp), 4),
            "energy_lower_pct": round(100 * (1 - g(e)), 1), "edp_lower_pct": round(100 * (1 - g(edp)), 1),
            "n_energy_better": sum(v < 1 for v in e), "n_latency_better": sum(v < 1 for v in t),
            "n_latency_equal": sum(abs(v - 1) < 1e-9 for v in t), "n_edp_better": sum(v < 1 for v in edp),
            "n": len(W), "best_edp": [best[1], round(best[0], 3)], "worst_edp": [worst[1], round(worst[0], 3)],
            "best_energy": [min(zip(e, W))[1], round(min(e), 3)], "worst_energy": [max(zip(e, W))[1], round(max(e), 3)],
            "best_latency": [min(zip(t, W))[1], round(min(t), 3)], "worst_latency": [max(zip(t, W))[1], round(max(t), 3)]}


def main():
    base = priced()
    W = list(dict.fromkeys(w for w, _ in base))
    rows = []
    for w in W:
        for n in OPTS:
            r = base[(w, n)]
            s = stats(w, n)
            assert s["correct"] == r["correct"]
            rows.append({"workload": w, "opt": n, **s, "latency_ns": r["latency_ns"], "energy_pJ": r["energy_pJ"],
                         "edp_pJns": round(r["energy_pJ"] * r["latency_ns"], 1),
                         "energy_per_lane_pJ": round(r["energy_pJ"] / LANES, 3),
                         "throughput_Glane_results_per_s": round(LANES / r["latency_ns"], 3),
                         "missing": r["missing"], "substituted": r["substituted"]})
    comps = {y: compare(base, W, "A2", y) for y in ("A0", "A1", "B0", "B1")}
    # all-option geomeans relative to A2
    gm = {n: {"energy": round(g([base[(w, n)]["energy_pJ"] / base[(w, "A2")]["energy_pJ"] for w in W]), 4),
              "latency": round(g([base[(w, n)]["latency_ns"] / base[(w, "A2")]["latency_ns"] for w in W]), 4)}
          for n in OPTS}
    # decomposition: share of each energy component in the workload energy (sum over all workloads)
    parts = {p: priced(part=p) for p in ("col", "row", "ctrl", "measured4")}
    decomp = {}
    for n in OPTS:
        tot = sum(base[(w, n)]["energy_pJ"] for w in W)
        decomp[n] = {"bank_total_pJ": round(tot, 1),
                     **{f"{p}_share": round(sum(parts[p][(w, n)]["energy_pJ"] for w in W) / tot, 4)
                        for p in ("col", "row", "ctrl")},
                     "measured_4col_circuit_pJ": round(sum(parts["measured4"][(w, n)]["energy_pJ"] for w in W), 1)}
    # sensitivity of the A2 comparisons to the borrowed control / Vref energy
    sens = {}
    for label, kw in (("ctrl x0.5", dict(kctrl=0.5)), ("ctrl x1.5", dict(kctrl=1.5)), ("ctrl x2", dict(kctrl=2.0)),
                      ("ctrl = 4-col run (lower bound)", dict(ctrl_src="4col")), ("no ctrl", dict(kctrl=0.0))):
        Rk = priced(**kw)
        sens[label] = {y: {k: compare(Rk, W, "A2", y)[k] for k in ("energy_ratio_gm", "edp_ratio_gm",
                                                                  "n_energy_better")} for y in ("A0", "A1", "B0", "B1")}
    per_cmd = {n: {k: [round(v[0] / 1e3, 3), round(v[1], 2)] for k, v in tables()[n][0].items()} for n in OPTS}
    per_cmd_parts = {n: {k: {p: round(tables(part=p)[n][0][k][0] / 1e3, 3) for p in ("col", "row", "ctrl", "measured4")}
                         for k in tables()[n][0]} for n in OPTS}
    res = {"doc": __doc__, "workloads": W, "rows": rows, "geomean_vs_A2": gm, "comparisons_A2": comps,
           "energy_decomposition": decomp, "sensitivity_ctrl": sens, "per_command_pJ_ns": per_cmd,
           "per_command_parts_pJ": per_cmd_parts,
           "checks": {"all_correct": all(r["correct"] for r in rows), "n_rows": len(rows),
                      "missing": sorted({m for r in rows for m in r["missing"]}),
                      "substituted": sorted({m for r in rows for m in r["substituted"]})}}
    json.dump(res, open(os.path.join(OUT, "final23.json"), "w"), indent=1)
    md = tables_md(res)
    open(os.path.join(OUT, "final23_tables.md"), "w").write(md)
    print(md)


def tables_md(res):
    L = ["## Comparisons (A2 / X, geomean over %d workloads, TT, 64 x 64 [A from M])" % len(res["workloads"]), "",
         "| A2 vs | energy ratio | latency ratio | speedup | EDP ratio | energy better | latency better (equal) | EDP better | best EDP | worst EDP |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for y, c in res["comparisons_A2"].items():
        L.append(f"| {y} | {c['energy_ratio_gm']:.3f} | {c['latency_ratio_gm']:.3f} | {c['speedup_gm']:.3f}x | "
                 f"{c['edp_ratio_gm']:.3f} | {c['n_energy_better']}/{c['n']} | {c['n_latency_better']}/{c['n']} "
                 f"({c['n_latency_equal']}) | {c['n_edp_better']}/{c['n']} | {c['best_edp'][0]} {c['best_edp'][1]} | "
                 f"{c['worst_edp'][0]} {c['worst_edp'][1]} |")
    L += ["", "## Per workload (instr / sense / writes / local / scratch rows ; latency ns ; energy pJ ; EDP pJ*ns)", "",
          "| workload | " + " | ".join(OPTS) + " |", "|---|" + "---|" * len(OPTS)]
    R = {(r["workload"], r["opt"]): r for r in res["rows"]}
    for w in res["workloads"]:
        cells = []
        for n in OPTS:
            r = R[(w, n)]
            cells.append(f"{'' if r['correct'] else 'WRONG '}{r['instructions']}/{r['sense_ops']}/{r['writes']}/"
                         f"{r['local_ops']}/{r['scratch_rows']}; {r['latency_ns']:.1f}; {r['energy_pJ']:.1f}; "
                         f"{r['edp_pJns']:.0f}")
        L.append(f"| {w} | " + " | ".join(cells) + " |")
    L += ["", "## Energy decomposition (sum over all workloads)", "",
          "| option | bank total pJ | 16 x column part | row path | control + Vref (16 x 64 table) | measured 4-col circuit pJ |",
          "|---|---|---|---|---|---|"]
    for n, d in res["energy_decomposition"].items():
        L.append(f"| {n} | {d['bank_total_pJ']:.0f} | {d['col_share']:.1%} | {d['row_share']:.1%} | "
                 f"{d['ctrl_share']:.1%} | {d['measured_4col_circuit_pJ']:.0f} |")
    L += ["", "## Sensitivity to the control / Vref energy (A2 / X energy ratio ; EDP ratio ; energy wins)", "",
          "| variant | A0 | A1 | B0 | B1 |", "|---|---|---|---|---|"]
    for k, v in res["sensitivity_ctrl"].items():
        L.append(f"| {k} | " + " | ".join(f"{v[y]['energy_ratio_gm']:.3f} ; {v[y]['edp_ratio_gm']:.3f} ; "
                                          f"{v[y]['n_energy_better']}" for y in ("A0", "A1", "B0", "B1")) + " |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
