"""V2.2 reduced-circuit experiments E1 (coupling), E2 (reference), E3 (real B2 column) on the col22 fixture.

  python3 scripts/v22/exp22.py e3   -> results/v2.2/e3_rows.json      (row capacity, both real columns)
  python3 scripts/v22/exp22.py e2   -> results/v2.2/e2_vref.json      (I+ reference 0.70 ... 0.86 x VDD)
  python3 scripts/v22/exp22.py e1   -> results/v2.2/e1_coupling.json  (coupling x aggressor scenarios)
  python3 scripts/v22/exp22.py waves -> results/v2.2/waves.json       (stored waveforms for the report figures)
Partial results are written after every round (results/v2.2/partial_<name>.json); a rerun resumes nothing, it
recomputes (each experiment is < 2 h at CIM_WORKERS=3).

Criteria (identical for both architectures):
  correctness  every SA decision complementary and correct at SAE + 0.9 ns, for every data pattern
  guard        an adverse input-referred offset G = 149 mV (the V2 deterministic guard: SA offset + reference
               error) is INJECTED in series with every SA input; the decision must still be correct. This makes
               the guard dynamic: kickback, coupling and regeneration act on the offset-shifted input
  w_min(N)     smallest window (WL-driver output 50 % -> SAE 50 %, 50 ps grid, the full-array definition) that
               meets the guard for every pattern; bisection on the grid between 0.10 and 2.50 ns
  V_crit       largest adverse offset that still gives correct decisions at the as-built window (bisection,
               ~6 mV resolution): the DYNAMIC decision margin
  N_max        rows for which w_min(N) <= as-built window (optionally - 100 ps timing guard), interpolated in N
Patterns: I+ (a, b) in {0,1}^2 read from the far rows N-1 (BL) and N-2 (BLB); B2 a in {0,1} from row N-1.
Background: worst case (unselected cells leak the expected-high line).
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts", "v2")]
import col22 as C                 # noqa: E402
from common import run_eval      # noqa: E402

OUT = os.path.join(REPO, "results", "v2.2")
G = 0.149
GRID = [round(0.10 + 0.05 * k, 2) for k in range(49)]      # 0.10 .. 2.50 ns
C.load_coupling()


def patterns(arch):
    return [(a, b) for a in (0, 1) for b in (0, 1)] if arch == "iplus" else [(0, 0), (1, 0)]


def mk(base, **kw):
    d = dict(base.__dict__)
    d.update(kw)
    return C.Case(**d)


def run_cases(cases, name):
    jobs = [C.job(c) for c in cases]
    return run_eval([j for j, _ in jobs], lambda i, w: C.reduce(w, jobs[i][1]), chunk=None,
                    partial=os.path.join(OUT, f"partial_{name}.json"))


class Search:
    """bisection on a sorted grid for the smallest value that passes (pass is assumed monotonic)."""
    def __init__(self, key, grid, make_cases, passes):
        self.key, self.grid, self.make, self.passes = key, grid, make_cases, passes
        self.lo, self.hi = -1, len(grid) - 1          # lo: known fail index (-1 = none), hi: candidate pass
        self.checked_hi = False
        self.result = None
        self.done = False
        self.trace = []

    def next_value(self):
        if self.done:
            return None
        if not self.checked_hi:
            return self.grid[self.hi]
        if self.hi - self.lo <= 1:
            self.done = True
            self.result = self.grid[self.hi]
            return None
        return self.grid[(self.lo + self.hi) // 2]

    def update(self, value, results):
        ok = self.passes(results)
        self.trace.append({"value": value, "pass": ok,
                           "detail": [{k: r.get(k) for k in ("a", "b", "correct", "sa", "sa1", "sa2")} for r in results]})
        i = self.grid.index(value)
        if not self.checked_hi:
            self.checked_hi = True
            if not ok:
                self.done = True
                self.result = None                    # fails even at the largest grid value
            return
        if ok:
            self.hi = i
        else:
            self.lo = i


class Gallop(Search):
    """search for the smallest passing grid value starting from an estimate: step outwards (doubling) until the
    pass / fail boundary is bracketed, then bisect. Same result as Search for a monotonic criterion, fewer runs."""
    def __init__(self, key, grid, make_cases, passes, est):
        super().__init__(key, grid, make_cases, passes)
        self.est = min(range(len(grid)), key=lambda i: abs(grid[i] - est))
        self.lo, self.hi, self.step, self.checked_hi = -1, None, 3, True

    def next_value(self):
        if self.done:
            return None
        if self.hi is None and self.lo == -1:
            return self.grid[self.est]
        if self.hi is None:                                   # only fails so far: step up
            if self.lo >= len(self.grid) - 1:
                self.done, self.result = True, None
                return None
            nxt = min(self.lo + self.step, len(self.grid) - 1)
            self.step *= 2
            return self.grid[nxt]
        if self.lo == -1:                                     # only passes so far: step down
            if self.hi == 0:
                self.done, self.result = True, self.grid[0]
                return None
            nxt = max(self.hi - self.step, 0)
            self.step *= 2
            return self.grid[nxt]
        if self.hi - self.lo <= 1:
            self.done, self.result = True, self.grid[self.hi]
            return None
        return self.grid[(self.lo + self.hi) // 2]

    def update(self, value, results):
        ok = self.passes(results)
        self.trace.append({"value": value, "pass": ok,
                           "detail": [{k: r.get(k) for k in ("a", "b", "correct", "sa", "sa1", "sa2")} for r in results]})
        i = self.grid.index(value)
        if ok:
            self.hi = i if self.hi is None else min(self.hi, i)
        else:
            self.lo = max(self.lo, i)


def run_searches(searches, name):
    rnd = 0
    while True:
        batch = []
        for s in searches:
            v = s.next_value()
            if v is not None:
                cs = s.make(v)
                batch.append((s, v, len(cs)))
                s._cases = cs
        if not batch:
            break
        cases = [c for s, v, n in batch for c in s._cases]
        res = run_cases(cases, name)
        k = 0
        for s, v, n in batch:
            s.update(v, res[k:k + n])
            k += n
        rnd += 1
        print(f"[{name}] round {rnd}: {len(cases)} sims, open searches {sum(1 for s in searches if not s.done)}", flush=True)
        json.dump({s.key: {"result": s.result, "trace": s.trace} for s in searches},
                  open(os.path.join(OUT, f"partial_{name}_searches.json"), "w"), indent=1, default=float)
    return {s.key: {"result": s.result, "trace": s.trace} for s in searches}


R21 = json.load(open(os.path.join(REPO, "results", "v2.1", "ctrl", "rows21.json")))


def w_est(arch, corner, n, vref=0.70):
    """starting estimate only (affects run count, not the result): stored t149 (WL-driver input) - 0.15 ns."""
    c = "tt" if corner == "ff" else corner
    k = f"{c}_{n}" if n in (16, 32, 64, 128, 256, 512) else f"{c}_{min((16, 32, 64, 128, 256, 512), key=lambda x: abs(x - n))}"
    t = (R21["single_ended_from_V2_run"].get(k) if arch == "iplus" else R21["differential"][k]["t149_ns"]) or 2.4
    if arch == "iplus" and vref > 0.70:
        t *= 1 - (vref - 0.70) * 2.2
    return max(0.1, min(2.5, t * (0.8 if corner == "ff" else 1.0) - 0.15))


def wmin_search(arch, corner, n, coupling="foundry", vref=0.70, g=G, agg=("quiet", "quiet"), tagx=""):
    base = C.Case(arch=arch, n=n, corner=corner, coupling=coupling, vref_ratio=vref, vos=g, agg_l=agg[0], agg_r=agg[1],
                  tag=f"c22{arch[0]}{n}{tagx}")
    key = f"{arch}|{corner}|{n}|{coupling}|{vref}|{g}|{agg[0]},{agg[1]}"
    return Gallop(key, GRID, lambda w: [mk(base, window_ns=w, a=a, b=b) for a, b in patterns(arch)],
                  lambda rs: all(r["correct"] for r in rs), w_est(arch, corner, n, vref))


def vcrit_search(arch, corner, n, a, b, coupling="foundry", vref=0.70, window=None, agg=("quiet", "quiet")):
    w = window if window is not None else C.WINDOW[arch][corner]
    base = C.Case(arch=arch, n=n, corner=corner, coupling=coupling, vref_ratio=vref, window_ns=w, a=a, b=b,
                  agg_l=agg[0], agg_r=agg[1], tag=f"c22v{arch[0]}{n}")
    grid = [round(0.01 * k, 2) for k in range(0, 81)]         # 0 .. 0.80 V, 10 mV
    key = f"{arch}|{corner}|{n}|{coupling}|{vref}|{a}{b}|{agg[0]},{agg[1]}|w{w}"
    s = Gallop(key, grid, lambda v: [mk(base, vos=v)], lambda rs: not rs[0]["correct"], 0.25)   # smallest FAILING offset
    return s


def nmax(ns, wmins, window, tguard=0.0):
    pts = [(n, w) for n, w in zip(ns, wmins)]
    ok = [(n, w) for n, w in pts if w is not None and w + tguard <= window + 1e-9]
    if not ok:
        return {"n": None, "note": "fails at the smallest N"}
    best = max(ok)[0]
    nxt = [(n, w) for n, w in pts if n > best]
    if not nxt:
        ok2 = [(n, w) for n, w in pts if w is not None]
        if len(ok2) >= 2:
            (n0, w0), (n1, w1) = ok2[-2], ok2[-1]
            if w1 > w0:
                return {"n": n1 + (window - tguard - w1) * (n1 - n0) / (w1 - w0),
                        "note": "EXTRAPOLATED linearly beyond the largest simulated N"}
        return {"n": float(best), "note": "lower bound (largest simulated N passes)"}
    n1, w1 = nxt[0]
    w0 = dict(pts)[best]
    if w1 is None:
        return {"n": float(best), "note": "next N fails at every window; no interpolation"}
    return {"n": best + (window - tguard - w0) * (n1 - best) / (w1 - w0) if w1 > w0 else float(best),
            "note": "interpolated between grid points (50 ps window grid)"}


# ------------------------------------------------------------------------------------------------ experiments
NS = (16, 32, 64, 128, 256, 512)


E3_NS = {"ss": (16, 32, 64, 128, 256, 512), "tt": (64, 128, 256, 512), "ff": (64, 128, 256, 512)}
# I+ at 512 rows: > 15 min per run with the Vref chain (measured) and certain to fail at every as-built window
# (stored row study: no 149 mV split within 3 ns at SS, 1.86 ns at TT); I+ beyond 256 rows is extrapolated
E3_NS_IPLUS = {"ss": (16, 32, 64, 128, 256), "tt": (64, 128, 256), "ff": (64, 128, 256)}


def ns_for(a, c):
    return E3_NS_IPLUS[c] if a == "iplus" else E3_NS[c]


def e3():
    S_ = [wmin_search(a, c, n) for a in ("iplus", "b2") for c in ("ss", "tt", "ff") for n in ns_for(a, c)]
    S_ += [wmin_search(a, "ss", n, coupling="none") for a in ("iplus", "b2") for n in (64, 128, 256)]   # continuity
    res = run_searches(S_, "e3w")
    json.dump({"wmin": res}, open(os.path.join(OUT, "e3_rows.json"), "w"), indent=1, default=float)
    V = [vcrit_search(a, "ss", n, x, y) for a in ("iplus", "b2") for n in (16, 128, 256) for x, y in patterns(a)]
    vres = run_searches(V, "e3v")
    # signal at the as-built window (no offset): pre-sense, dynamic minimum, swing
    sig = [C.Case(arch=a, n=n, corner=c, coupling="foundry", window_ns=C.WINDOW[a][c], a=x, b=y, tag="c22s")
           for a in ("iplus", "b2") for c in ("ss", "ff") for n in (16, 64, 128, 256) for x, y in patterns(a)]
    sres = run_cases(sig, "e3s")
    out = {"doc": __doc__, "windows": C.WINDOW, "coupling": C.COUPLING, "wmin": res, "vcrit": vres, "signal": sres,
           "nmax": {}}
    for cp in ("foundry", "none"):
        for a in ("iplus", "b2"):
            for c in (("ss", "tt", "ff") if cp == "foundry" else ("ss",)):
                ns = ns_for(a, c) if cp == "foundry" else (64, 128, 256)
                wm = [res[f"{a}|{c}|{n}|{cp}|0.7|{G}|quiet,quiet"]["result"] for n in ns]
                out["nmax"][f"{a}|{c}|{cp}"] = {
                    "wmin_ns": dict(zip(map(str, ns), wm)),
                    "own_window": nmax(ns, wm, C.WINDOW[a][c]), "own_window_tg100": nmax(ns, wm, C.WINDOW[a][c], 0.1),
                    "iplus_window": nmax(ns, wm, C.WINDOW["iplus"][c]),
                    "iplus_window_tg100": nmax(ns, wm, C.WINDOW["iplus"][c], 0.1)}
    json.dump(out, open(os.path.join(OUT, "e3_rows.json"), "w"), indent=1, default=float)


def e2():
    """I+ reference study. The 0.70 x VDD baseline w_min comes from E3 (same fixture, same criterion)."""
    S_ = [wmin_search("iplus", c, n, vref=v) for v in (0.80, 0.86) for c in ("ss", "ff") for n in (128, 192, 256)]
    S_ += [wmin_search("iplus", "ss", n, vref=0.75) for n in (128, 192, 256)]
    S_ += [wmin_search("iplus", "ss", n, vref=0.86, coupling="unshielded") for n in (128, 256)]
    res = run_searches(S_, "e2w")
    json.dump({"wmin": res}, open(os.path.join(OUT, "e2_vref.json"), "w"), indent=1, default=float)
    V = [vcrit_search("iplus", "ss", 128, x, y, vref=v) for v in (0.70, 0.80, 0.86) for x, y in patterns("iplus")]
    vres = run_searches(V, "e2v")
    sig = [C.Case(arch="iplus", n=n, corner=c, coupling="foundry", window_ns=C.WINDOW["iplus"][c], a=x, b=y,
                  vref_ratio=v, tag="c22r") for v in (0.70, 0.80, 0.86) for c in ("ss", "ff") for n in (128, 256)
           for x, y in patterns("iplus")]
    sres = run_cases(sig, "e2s")
    json.dump({"doc": __doc__ + e2.__doc__, "wmin": res, "vcrit": vres, "signal": sres},
              open(os.path.join(OUT, "e2_vref.json"), "w"), indent=1, default=float)


def e1():
    """coupling x aggressor scenarios; each case at the as-built window: vos = 0 (signal, kickback, dynamic
    minimum, energy) and vos = G (guarded decision); plus w_min under the decisive scenarios.
    Matrix: N = 128 SS: every coupling set x every scenario; N = 128 FF: quiet / cell_both / cell_left /
    rise_late_left; N = 16 SS: quiet / cell_both / cell_left / fall_regen_left (minpitch, foundry, none)."""
    cases = []

    def scen(w):
        return {"quiet": ("quiet", "quiet"), "cell_both": ("cell", "cell"), "cell_left": ("cell", "quiet"),
                "fall_late_both": (f"fall@{w - 0.15:.2f}", f"fall@{w - 0.15:.2f}"),
                "fall_late_left": (f"fall@{w - 0.15:.2f}", "quiet"),
                "fall_regen_left": (f"fall@{w + 0.02:.2f}", "quiet"),
                "rise_early_both": ("rise@0.10", "rise@0.10"),
                "rise_late_left": (f"rise@{w - 0.15:.2f}", "quiet")}
    plan = [(128, "ss", ("none", "foundry", "unshielded", "minpitch"), None),
            (128, "ff", ("none", "foundry", "unshielded", "minpitch"), ("quiet", "cell_both", "cell_left", "rise_late_left")),
            (16, "ss", ("none", "foundry", "minpitch"), ("quiet", "cell_both", "cell_left", "fall_regen_left"))]
    for a in ("iplus", "b2"):
        for n, c, cps, keep in plan:
            w = C.WINDOW[a][c]
            for cp in cps:
                for sname, ag in scen(w).items():
                    if (keep and sname not in keep) or (cp == "none" and sname != "quiet"):
                        continue
                    for x, y in patterns(a):
                        for vos in (0.0, G):
                            cases.append(C.Case(arch=a, n=n, corner=c, coupling=cp, window_ns=w, a=x, b=y,
                                                agg_l=ag[0], agg_r=ag[1], vos=vos, tag="c22e1",
                                                extra={"scenario": sname}))
    print(f"[e1] {len(cases)} cases", flush=True)
    res = run_cases(cases, "e1")
    for r, c in zip(res, cases):
        r["scenario"] = c.extra["scenario"]
    json.dump({"doc": __doc__ + e1.__doc__, "coupling": C.COUPLING, "cases": res},
              open(os.path.join(OUT, "e1_coupling.json"), "w"), indent=1, default=float)
    S_ = [wmin_search(a, "ss", 128, coupling=cp, agg=ag, tagx="e1")
          for a in ("iplus", "b2") for cp in ("foundry", "minpitch") for ag in (("quiet", "quiet"), ("cell", "quiet"))]
    wres = run_searches(S_, "e1w")
    json.dump({"doc": __doc__ + e1.__doc__, "coupling": C.COUPLING, "cases": res, "wmin": wres},
              open(os.path.join(OUT, "e1_coupling.json"), "w"), indent=1, default=float)


def waves():
    cs = []
    for a in ("iplus", "b2"):
        for n in (16, 128, 256):
            for x, y in ((1, 1), (0, 0)) if a == "iplus" else ((1, 0), (0, 0)):
                cs.append(C.Case(arch=a, n=n, corner="ss", coupling="foundry", window_ns=C.WINDOW[a]["ss"], a=x, b=y,
                                 tag="c22w"))
    for v in (0.70, 0.80, 0.86):
        cs.append(C.Case(arch="iplus", n=256, corner="ss", coupling="foundry", window_ns=C.WINDOW["iplus"]["ss"],
                         a=1, b=1, vref_ratio=v, tag="c22w"))
    for cp, ag in (("minpitch", ("cell", "quiet")), ("foundry", ("cell", "quiet"))):
        for a in ("iplus", "b2"):
            cs.append(C.Case(arch=a, n=128, corner="ss", coupling=cp, window_ns=C.WINDOW[a]["ss"], a=1, b=1 if a == "iplus" else 0,
                             agg_l=ag[0], agg_r=ag[1], tag="c22w"))
    jobs = [C.job(c) for c in cs]
    res = run_eval([j for j, _ in jobs], lambda i, w: C.reduce(w, jobs[i][1], keep_wave=True))
    json.dump(res, open(os.path.join(OUT, "waves.json"), "w"), default=float)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    {"e1": e1, "e2": e2, "e3": e3, "waves": waves}[sys.argv[1]]()
