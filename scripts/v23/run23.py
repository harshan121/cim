"""V2.3 Phase D driver: reduced-column window scans for the asymmetric differential pair (col23), content-keyed cache.

For a configuration (rows N, corner, SA sizing, guard G) every window w on a grid is simulated with all decision
classes and their worst backgrounds (col23.classes: 00, 11, 01 x {bl, blb}, 10 x {bl, blb}; OPR: B = 0, 1), with an
adverse offset G at every SA's weak input. The feasible set is the set of w at which every case decides correctly;
it is reported as [w_lo, w_hi] (contiguous run around the best window) plus the full pass map.

  CIM_WORKERS=16 python3 scripts/v23/run23.py scan <N> <corner> <G_mV> [r] [lin] [ww] [single]
  python3 scripts/v23/run23.py plan <name>      (predefined plans, see PLANS)
  python3 scripts/v23/run23.py status
Results: results/v2.3/run23*.jsonl (cache), results/v2.3/phaseD.json (summary, via ana23.py)
"""
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts")]
import simlib as S            # noqa: E402
import col23                  # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")
CACHE = os.path.join(OUT, f"run23{os.environ.get('CIM_CACHE_TAG', '')}.jsonl")
WORKERS = int(os.environ.get("CIM_WORKERS", "16"))
_LOCK = threading.Lock()


def key(c):
    return json.dumps([c.n, c.corner, round(c.window_ns, 3), c.a, c.b, c.single, c.bg, c.coupling, round(c.vos, 4),
                       c.sa, c.ww, c.r, c.lin, c.sa_fire] + ([round(c.skew_ps, 1)] if c.skew_ps else [])
                      + ([round(c.wl_lead_ps, 1)] if c.wl_lead_ps else []))


def cache():
    d = {}
    if not os.path.exists(OUT):
        return d
    for f in sorted(os.listdir(OUT)):
        if f.startswith("run23") and f.endswith(".jsonl"):
            for line in open(os.path.join(OUT, f)):
                e = json.loads(line)
                d[e["key"]] = e["res"]
    return d


def run_cases(cases, label):
    c0 = cache()
    todo, seen = [], set()
    for c in cases:
        k = key(c)
        if k not in c0 and k not in seen:
            todo.append(c)
            seen.add(k)
    print(f"[{label}] {len(cases)} cases, {len(cases) - len(todo)} cached, {len(todo)} to simulate", flush=True)
    done = [0]

    def one(c):
        try:
            j, info = col23.job(c)
            r = col23.reduce(S.run(**j), info)
        except Exception as ex:
            r = {"error": str(ex)[:300], "n": c.n, "corner": c.corner, "window_ns": c.window_ns}
        with _LOCK:
            with open(CACHE, "a") as f:
                f.write(json.dumps({"key": key(c), "res": r}) + "\n")
            done[0] += 1
            if done[0] % 10 == 0 or done[0] == len(todo):
                print(f"[{label}] {done[0]}/{len(todo)}", flush=True)
        return r
    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, todo))
    c1 = cache()
    return [c1[key(c)] for c in cases]


def scan(n, corner, g, r=2.0, lin=0.13, ww=1.0, single=False, ws=None, skew_ps=0.0, wl_lead_ps=0.0, sa="S1"):
    ws = ws if ws is not None else WS
    cases = []
    for w in ws:
        for a, b, bg, sk in col23.classes(single, skew_ps):
            cases.append(col23.Case(n=n, corner=corner, window_ns=w, a=a, b=b, single=single, bg=bg, vos=g,
                                    r=r, lin=lin, ww=ww, skew_ps=sk, wl_lead_ps=wl_lead_ps, sa=sa))
    res = run_cases(cases, f"scan {sa} N{n} {corner} G{g * 1e3:.0f} r{r} l{lin} ww{ww} sk{skew_ps} lead{wl_lead_ps}{' single' if single else ''}")
    by_w = {}
    for c, x in zip(cases, res):
        by_w.setdefault(c.window_ns, []).append(x)
    pmap = {w: all(x.get("correct") for x in xs) for w, xs in sorted(by_w.items())}
    fails = {w: [f"{x.get('a')}{x.get('b')}/{x.get('bg')}/{x.get('skew_ps', 0):+.0f}" + ("" if "error" not in x else " ERR")
                 for x in xs if not x.get("correct")] for w, xs in sorted(by_w.items()) if not pmap[w]}
    ok = [w for w, p in pmap.items() if p]
    out = {"sa": sa, "n": n, "corner": corner, "G_mV": g * 1e3, "r": r, "lin": lin, "ww": ww, "single": single, "skew_ps": skew_ps, "wl_lead_ps": wl_lead_ps,
           "pass_map": pmap, "fail_cases": fails,
           "w_lo": min(ok) if ok else None, "w_hi": max(ok) if ok else None,
           "contiguous": bool(ok) and all(pmap[w] for w in pmap if min(ok) <= w <= max(ok))}
    print(json.dumps({k: v for k, v in out.items() if k not in ("pass_map", "fail_cases")}), flush=True)
    return out


# window grid: 25 ps steps where the asymmetric pair can decide (0.05-0.60 ns), coarse beyond
WS = [round(x, 3) for x in np.arange(0.05, 0.60 + 1e-9, 0.025)] + [0.70, 0.85, 1.00]
SKEW = {16: 20.0, 32: 45.0, 64: 60.0, 128: 60.0}     # ps; 16 / 32 from the full arrays, 64+ assumed (not measured)

PLANS = {
    # first screening: S1 r = 2 (input pair 1.0 / 0.13), SS and TT, 16 / 32 / 64 rows, unguarded and two guards
    "d1": [(n, k, g, 2.0, 0.13, 1.0, s) for n in (16, 32, 64) for k in ("ss", "tt") for g in (0.0, 0.075)
           for s in (False, True)],
    # nominal functional windows (G = 0), measured row-address WL skew, two S1 sizings, all corners
    "p1": [(n, k, 0.0, r, l, ww, s) for (r, l, ww) in ((2.0, 0.13, 1.0), (2.0, 0.26, 2.0)) for n in (16, 32, 64)
           for k in ("ss", "tt", "ff") for s in (False, True)],
}


# V2.3 §9C bounded asymmetric test (terminating): 32 rows, measured skew 45 ps, WL input off 50 ps before SAE;
# (sa, r, lin, ww): S1 as screened; S1 weakened branch r 3 with smaller inputs (ww 0.5); S3 output-equalized.
WS_C9 = [round(x, 3) for x in np.arange(0.15, 0.55 + 1e-9, 0.05)]
C9 = [(sa, r, lin, ww, k) for (sa, r, lin, ww) in (("S1", 2.0, 0.13, 1.0), ("S1", 3.0, 0.13, 0.5), ("S3", 2.0, 0.13, 1.0))
      for k in ("ss", "tt")]


def plan_c9():
    outs = [scan(32, k, 0.0, r, lin, ww, ws=WS_C9, skew_ps=SKEW[32], wl_lead_ps=50.0, sa=sa) for sa, r, lin, ww, k in C9]
    json.dump(outs, open(os.path.join(OUT, "phaseD_c9.json"), "w"), indent=1)


def plan(name):
    if name == "c9":
        return plan_c9()
    outs = []
    for p in PLANS[name]:
        outs.append(scan(*p, skew_ps=0.0 if p[6] else SKEW.get(p[0], 0.0)))
    json.dump(outs, open(os.path.join(OUT, f"phaseD_{name}.json"), "w"), indent=1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "scan":
        a = sys.argv[2:]
        scan(int(a[0]), a[1], float(a[2]) / 1e3, *(float(x) for x in a[3:6]),
             single=len(a) > 6 and a[6] == "single")
    elif cmd == "plan":
        plan(sys.argv[2])
    else:
        c = cache()
        print(len(c), "cached;", sum(1 for x in c.values() if "error" in x), "errors")
