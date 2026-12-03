"""V2.3 §12 PPA: per-command time / energy at 64 rows for the compared options, then the arch23 workloads priced with
them (equivalent tasks, same timing rules per option).

Options (all on the same 64-row x 4-column circuit + 60 virtual WL columns, TT 1.2 V 27 C, macro21 V2.3 options):
  A0  I+ as built: i21fb, W0 rows, t_dev 26, Vref 0.70, old schedule (t_lset 10, no k contract), READ single-row
  A1  I+ optimized: i21fb, W5, t_dev 10 + t_wo 12, Vref 0.80, V2.3 contract (k 16/8, t_carq 2, t_gw 12), no fusion
  A2  frozen B: col_i21 (no amux21 / OPR), as A1 + fused sense->write (energy from this run, same program style)
  B0  B2 as built: conv21, W0, t_dev 14 / t_sa 25 / LOADA 16, old schedule
  B1  B2 optimized: conv21, W5, t_dev 6 + t_wo 12, V2.3 contract
Per-command energy at 64 x 64 = 16 x (column-proportional rails of the 4-column run) + row-path rails (complete
64-column WL load via the virtual columns) + control and Vref rails of the measured 16 x 64 array for the same
architecture (control distribution is row-count independent; the 4-column run under-loads it) [A from M].
  python3 scripts/v23/ppa23.py run   -> results/v2.3/ppa23_<opt>.json ; python3 scripts/v23/ppa23.py price
"""
import csv
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts")]
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402
import verify23 as V         # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")
COLUMN_RAILS = ["Vcell", "Vpre", "Vsa", "Vlog", "Vcar", "Vrsel", "Vamux", "Vlat", "Vwc", "Vddw"]
ROW_RAILS = ["Vwldrv", "Vrow", "Vdec"]
CTRL_RAILS = ["Vcbg", "Vcbl", "Vref"]
OLD = dict(t_pre=12, t_wr=20, t_gap=4, t_lset=10, vref_ratio=0.70, rowctl="W0", wl_driver="inv2", t_wo=0, t_gw=-1,
           t_lpost=0, t_spost=0, t_carq=0, t_wsu=0)
NEW = {k: v for k, v in V.FROZEN.items()}
OPTS = {
    "A0": ("i21fb", dict(OLD, t_dev=26, t_sa=28, read_single=True)),
    "A1": ("i21fb", dict(NEW, read_single=True)),
    "A2": ("i21", dict(NEW, fuse=True)),
    "B0": ("conv21", dict(OLD, t_dev=14, t_sa=25, t_sa_load=16)),
    "B1": ("conv21", dict(NEW, t_dev=6, t_sa=25, t_sa_load=16)),
}


def program(arch):
    a, b = V.RA, V.RB
    P = [("WRITE", 5, (1, 0, 1, 0), None), ("LOCAL", "CAR", 0), ("OP2", a, b, "XOR", "logic"), ("WB", 10, None),
         ("OP2", a, b, None, "add"), ("WB", 11, None), ("LOCAL", "CAR", 1), ("OP2", a, b, None, "sub"), ("WB", 12, None),
         ("OP2", a, b, None, "cmpsub"), ("READ", 5, "COPY", "tag"), ("READ", b), ("WB", 13, "TAG"),
         ("LOCAL", "RES", "CAR"), ("WB", 14, None), ("LOCAL", "TAG", "CAR"), ("READ", 13)]
    if arch != "i21":
        P.insert(4, ("OPR", 5, "XOR", "logic"))           # feedback command (A0 / A1 / B2 only)
        P.insert(5, ("WB", 15, None))
    return P


def run_opt(name):
    arch, kw = OPTS[name]
    cfg = V.cfg_for(arch, "tt", **kw)
    P = program(arch)
    _, mem = V.program()
    j, info = M.job(cfg, P, mem, tag=f"ppa23_{name}")
    V.probes(cfg, j)
    w = S.run(**j)
    ev = M.evaluate(w, info)
    st = V.strict(w, info)
    cmds = []
    for m, (s0, s1) in zip(ev["commands"], info["wins"]):
        e = m["energy_fJ"]
        cmds.append({"cmd": m["cmd"], "ticks": s1 - s0 + 1, "time_ns": m["time_ns"],
                     "E_col4_fJ": sum(e[r] for r in COLUMN_RAILS), "E_row_fJ": sum(e[r] for r in ROW_RAILS),
                     "E_ctrl4_fJ": sum(e[r] for r in CTRL_RAILS), "E_total4_fJ": e["total"],
                     "margin_mV": m.get("sense_margin_min_mV")})
    res = {"opt": name, "arch": arch, "cfg": vars(cfg), "cmds": cmds, "n_mismatch_harness": ev["n_mismatch"],
           "n_strict_fail": st["n_strict_fail"], "strict_failures": st["strict_failures"][:20],
           "disturb_max_V": ev["disturb_max_V"], "res_setup_slack_min_ps": ev["res_setup_slack_min_ps"]}
    json.dump(res, open(os.path.join(OUT, f"ppa23_{name}.json"), "w"), indent=1, default=str)
    print(name, "harness mism", ev["n_mismatch"], "strict", st["n_strict_fail"], flush=True)
    return res


# ------------------------------------------------------------------------------------ pricing
def cmd_key(cmd, arch):
    p = eval(cmd)                                         # command tuples as printed by macro21.evaluate
    op = p[0]
    if op == "OP2":
        m = {"add": "add", "sub": "sub", "cmpsub": "cmpsub", "cmp": "cmpsub"}.get(p[4], "logic")
        return f"OP2_{m}"
    if op == "OPB":
        m = {"add": "add", "sub": "sub", "cmpsub": "cmpsub", "cmp": "cmpsub"}.get(p[3], "logic")
        return f"OPB_{m}"
    if op == "OPR":
        return "OPR_logic"
    if op == "READ":
        return "READ_tag" if (len(p) > 3 and p[3] == "tag") else "READ"
    if op == "WB":
        return "WB_masked" if p[2] is not None else "WB"
    if op == "LOCAL":
        return f"LOCAL_{p[1]}_{p[2]}"
    return op


def ctrl_table(arch):
    """control + Vref energy per command of the measured 16 x 64 array (TT): row-count independent."""
    T = {}
    tab = "i21fb" if arch in ("i21fb", "i21") else "conv21"
    for r in csv.DictReader(open(os.path.join(REPO, "characterization", "v21_primitive_costs_tt64.csv"))):
        if r["arch"] == tab:
            T[r["command"]] = float(r["control_fJ"]) + float(r["vref_fJ"] or 0)
    return T


def costs(name):
    """per-command (energy fJ at 64 x 64, time ns) of one option's run. In the fused A2 run the sense part of a
    fused pair is keyed '<k>|s' and its write part '<k>|w', so stand-alone and fused commands are never mixed."""
    d = json.load(open(os.path.join(OUT, f"ppa23_{name}.json")))
    arch = d["arch"]
    ct = ctrl_table(arch)
    P = [eval(c["cmd"]) for c in d["cmds"]]
    sense_fused = {i for i in range(len(P) - 1) if arch == "i21" and P[i + 1][0] == "WB" and makes_res(P[i])}
    out = {}
    for i, c in enumerate(d["cmds"]):
        k = cmd_key(c["cmd"], arch)
        ck = k.replace("READ_tag", "READ")
        e = 16 * c["E_col4_fJ"] + c["E_row_fJ"] + ct.get(ck, ct.get("WB", 0.0))
        kk = k + ("|s" if i in sense_fused else "|w" if i - 1 in sense_fused else "")
        out.setdefault(kk, (e, c["time_ns"]))
    return out, d


def makes_res(p):                                         # = macro21.schedule / arch23.writes_res
    if p[0] == "OP2":
        return p[4] in ("logic", "add", "sub")
    if p[0] == "READ":
        return not (len(p) > 3 and p[3] == "tag")
    return p[0] == "LOCAL" and p[1] == "RES"


# stand-alone sense commands that the A2 run only executed fused: energy of the measured sense part (the omitted
# SAE-off / response ticks are idle), time from the frozen latency table (84 / 86 ticks)
UNFUSED_FROM_SENSE = {"OP2_logic": 4.20, "OP2_add": 4.30, "OP2_sub": 4.30}


def price_all():
    tabs = {n: costs(n) for n in OPTS if os.path.exists(os.path.join(OUT, f"ppa23_{n}.json"))}
    rows, defs = price_rows(tabs)
    report(tabs, rows, defs)


def price_rows(tabs):
    """workload rows priced with the per-command tables `tabs` (name -> (table, run)); no file output."""
    import arch23 as AR
    orgmap = {"A0": "A", "A1": "A", "A2": "B", "B0": "B2", "B1": "B2"}
    rows = []
    defs = AR.wl_defs(__import__("random").Random(7))
    for wl in defs:
        for n, (tab, d) in tabs.items():
            org = orgmap[n]
            cmds, ok, used = AR.run_one(org, AR.wl_defs(__import__("random").Random(7))[wl][1], 7)
            stream = AR.fuse(cmds) if org == "B" else [(p,) for p in cmds]
            E = T = 0.0
            miss, subs = set(), {}
            for item in stream:
                for j, p in enumerate(item):
                    for k in AR.kind(p, org == "B2"):
                        if k == "READ" and len(p) > 3 and p[3] == "tag":
                            k = "READ_tag"
                        if org == "B" and len(item) == 2:
                            k = k + ("|s" if j == 0 else "|w")
                        elif org == "B" and k in UNFUSED_FROM_SENSE and k not in tab:
                            e, _ = tab[k + "|s"]
                            E += e
                            T += UNFUSED_FROM_SENSE[k]
                            continue
                        if k not in tab:
                            k2 = {"OPR_logic": "OP2_logic", "READ_tag": "READ", "WB_masked|w": "WB|w",
                                  "LOCAL_CAR_1": "LOCAL_CAR_0", "OPB_cmpsub": "OPB_sub", "OP2_cmpsub": "OP2_sub",
                                  "OPR_add": "OP2_add"}.get(k, k)
                            if k2 not in tab:
                                miss.add(k)
                                continue
                            subs[f"{k}->{k2}"] = subs.get(f"{k}->{k2}", 0) + 1
                            k = k2
                        e, t = tab[k]
                        E += e
                        T += t
            rows.append({"workload": wl, "opt": n, "correct": ok, "energy_pJ": round(E / 1e3, 2),
                         "latency_ns": round(T, 2), "missing": sorted(miss), "substituted": subs})
    return rows, defs


def report(tabs, rows, defs):
    json.dump({"doc": __doc__, "per_command": {n: t for n, (t, _) in tabs.items()}, "rows": rows},
              open(os.path.join(OUT, "ppa23.json"), "w"), indent=1)
    names = list(tabs)
    print("per-command (E fJ @64x64 TT, t ns):")
    for n in names:
        print(" ", n, {k: (round(v[0]), round(v[1], 2)) for k, v in tabs[n][0].items()})
    g = lambda x: math.exp(sum(map(math.log, x)) / len(x))
    W = list(defs)
    R = {(r["workload"], r["opt"]): r for r in rows}
    for n in names:
        print(n, "geomean vs A0: E", round(g([R[(w, n)]["energy_pJ"] / R[(w, "A0")]["energy_pJ"] for w in W]), 3),
              "t", round(g([R[(w, n)]["latency_ns"] / R[(w, "A0")]["latency_ns"] for w in W]), 3),
              "missing", sorted({m for w in W for m in R[(w, n)]["missing"]}))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        names = sys.argv[2:] or ["A0", "A1", "A2", "B0", "B1"]
        with ThreadPoolExecutor(len(names)) as ex:
            list(ex.map(run_opt, names))
    elif sys.argv[1] == "price":
        price_all()
