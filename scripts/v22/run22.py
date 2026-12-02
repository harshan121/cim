"""V2.2 continuation driver (resumes E1 / E2 / E3 from the checkpoint e17dd6e; same fixture, scripts/v22/col22.py).

What is new relative to exp22.py (the fixture and the criteria are unchanged):
  * content-keyed result cache  results/v2.2/cache22.jsonl
      key = every Case field that changes the circuit or the check (+ run mode). Seeded from ALL preserved results that
      used the current fixture (partial_e3w / partial_e2w / e1_coupling, aborted_run2 / aborted_run3); aborted_run1 is
      NOT reused (explicit 126-SA Vref chain, 5 ps step: different fixture). Every cached result carries its own case
      labels, which are checked against the key when seeding (detects any positional-resume mix-up). Nothing is
      simulated twice; a rerun of any command only simulates what is missing.
  * development trajectories (mode "traj"): vos = 0, SAs NOT fired, wordline held for the longest window of interest.
      Before SAE the circuit is identical to a guarded run's, so the pre-sense signal of EVERY window up to w_max is
      read from ONE run (memory-efficient: only the needed vectors are saved, and the waveform is reduced in the worker
      to a 10 ps window grid). Gives development time to any threshold, swing, disturbance and WL / cell / Vref energy.
  * guarded confirmation (mode "std", vos = 149 mV adverse, the exp22 criterion): w_min on the same 50 ps grid,
      started at the trajectory prediction and bracketed (pass at w, fail at w - 50 ps). Results are the measured
      guarded w_min; the trajectory only chooses where to look.
  * signal runs (mode "sig"): vos = 0 at the as-built window, SA fired, then a bitline RESTORE phase (precharge
      re-enabled 0.6 ns after SAE) so that the bitline restore energy is measured, not estimated.
  * event-driven worker pool (no round barrier), save-only vectors (simlib save_only: storage only, results identical).

  python3 scripts/v22/run22.py seed            # build / verify the cache from the preserved results (no simulation)
  python3 scripts/v22/run22.py traj            # E3 / E2 / E1 trajectories
  python3 scripts/v22/run22.py confirm         # guarded w_min confirmations (E3, E2, E1 w_min, B2 fair-guard variant)
  python3 scripts/v22/run22.py sig             # signal / energy / kickback at the as-built windows
  python3 scripts/v22/run22.py vcrit           # dynamic-margin spot checks (V_crit) at the as-built windows
  python3 scripts/v22/run22.py e1              # the remaining E1 coupling x aggressor matrix (exp22.e1 case list)
  python3 scripts/v22/run22.py e1c             # E1 aggressors re-timed to the true SAE (audit correction)
  python3 scripts/v22/run22.py status          # what is cached / missing per experiment
Environment: CIM_WORKERS (default 8).
"""
import hashlib
import json
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts"), os.path.join(REPO, "scripts", "v2")]
import col22 as C        # noqa: E402
import simlib as S       # noqa: E402

OUT = os.path.join(REPO, "results", "v2.2")
CACHE = os.path.join(OUT, "cache22.jsonl")
# each concurrently running process writes its own shard (CIM_CACHE_TAG); every shard is read on load
if os.environ.get("CIM_CACHE_TAG"):
    CACHE_W = os.path.join(OUT, f"cache22_{os.environ['CIM_CACHE_TAG']}.jsonl")
else:
    CACHE_W = CACHE
G = 0.149
G_SA = 0.102            # 3-sigma SA offset alone (results/sense_amp.json, V1 MC): B2 has no reference-error term
WORKERS = int(os.environ.get("CIM_WORKERS", 8))
GRID = [round(0.10 + 0.05 * k, 2) for k in range(49)]          # 0.10 .. 2.50 ns (exp22 grid)
C.load_coupling()
_lock = threading.Lock()


# ------------------------------------------------------------------------------------------------ cache
def key_of(arch, n, corner, window_ns, a, b, coupling, agg_l, agg_r, vref_ratio, vos, mode):
    k = [arch, int(n), corner, round(float(window_ns), 3), int(a), int(b), coupling, agg_l, agg_r,
         round(float(vref_ratio), 3), round(float(vos), 4), mode]
    return json.dumps(k)


def case_key(c, mode):
    return key_of(c.arch, c.n, c.corner, c.window_ns, c.a, c.b, c.coupling, c.agg_l, c.agg_r, c.vref_ratio, c.vos, mode)


def res_key(r, mode="std"):
    return key_of(r["arch"], r["n"], r["corner"], r["window_ns"], r["a"], r["b"], r["coupling"], r["agg_l"],
                  r["agg_r"], r["vref_ratio"], r["vos"], mode)


_CACHE = None


def cache():
    global _CACHE
    if _CACHE is None:
        _CACHE = {}
        import glob
        for path in sorted(glob.glob(os.path.join(OUT, "cache22*.jsonl"))):
            for line in open(path):
                line = line.strip()
                if line:
                    try:
                        e = json.loads(line)
                    except json.JSONDecodeError:      # a line cut by a killed run: ignored (re-simulated)
                        continue
                    _CACHE[e["key"]] = e
    return _CACHE


def cache_put(key, res, source, wall_s=None):
    e = {"key": key, "source": source, "wall_s": wall_s, "res": res}
    with _lock:
        cache()[key] = e
        with open(CACHE_W, "a") as f:
            f.write(json.dumps(e, default=float) + "\n")


SEED_FILES = [  # (path, mode, note) - current fixture only (lumped Vref dummies, 10 ps step, since 09:54)
    ("results/v2.2/aborted_run2/partial_e3w.json", "std", "aborted_run2 (09:54-10:05)"),
    ("results/v2.2/aborted_run2/partial_e2w.json", "std", "aborted_run2 (09:54-10:05)"),
    ("results/v2.2/aborted_run3/partial_e3w.json", "std", "aborted_run3 (10:20-10:42)"),
    ("results/v2.2/partial_e3w.json", "std", "run of 10:42-11:03 (stopped)"),
    ("results/v2.2/partial_e2w.json", "std", "run of 10:42-11:03 (stopped)"),
]


def seed():
    n_new, n_dup, n_conflict = 0, 0, []
    srcs = [(os.path.join(REPO, p), m, s, None) for p, m, s in SEED_FILES]
    srcs.append((os.path.join(REPO, "results/v2.2/e1_coupling.json"), "std", "e1_coupling.json (check at SAE + 1.2 ns)",
                 "cases"))
    for path, mode, src, field in srcs:
        d = json.load(open(path))
        rs = d[field] if field else d
        for r in rs:
            k = res_key(r, mode)
            old = cache().get(k)
            if old:
                # duplicate from a resumed run: must agree (same fixture, deterministic simulator)
                o = old["res"]
                if o["correct"] != r["correct"] or abs(o["bl_at_sae"] - r["bl_at_sae"]) > 2e-3:
                    n_conflict.append(k)
                n_dup += 1
                continue
            cache_put(k, r, src)
            n_new += 1
    print(f"[seed] new {n_new}, duplicates {n_dup} (agreeing), conflicts {len(n_conflict)}")
    for k in n_conflict:
        print("   conflict", k)
    return n_conflict


# ------------------------------------------------------------------------------------------------ simulation jobs
def _job(c, mode):
    j, info = C.job(c)
    j["save_only"] = True
    if mode == "sig":   # restore phase: precharge re-enabled 0.6 ns after SAE, measured until the end
        t_rst = info["t_sae"] + 0.6e-9
        e = 20e-12
        vdd = info["vdd"]
        old = f"Vpchb pchb 0 PWL(0 0 {C.T_PRE} 0 {C.T_PRE + e} {vdd})"
        assert old in j["body"]
        j["body"] = j["body"].replace(old, f"Vpchb pchb 0 PWL(0 0 {C.T_PRE} 0 {C.T_PRE + e} {vdd} "
                                           f"{t_rst} {vdd} {t_rst + e} 0)")
        info["t_rst"] = t_rst
    return j, info


def reduce_traj(w, info):
    """pre-sense signal of every window up to w_max (10 ps grid) from one non-firing run."""
    c, vdd = info["case"], info["vdd"]
    t = w["time"]
    t0 = C.T_EN + C.wd_delay(c.arch, c.corner)               # window origin: WL-driver output 50 %
    wmax = c.window_ns
    ws = np.round(np.arange(0.05, wmax + 1e-6, 0.01), 3)
    tt = t0 + ws * 1e-9
    ex = info["expect"]
    out = {"arch": c.arch, "n": c.n, "corner": c.corner, "coupling": c.coupling, "agg_l": c.agg_l, "agg_r": c.agg_r,
           "vref_ratio": c.vref_ratio, "a": c.a, "b": c.b, "wmax_ns": wmax, "vdd": vdd, "w_ns": ws.tolist()}
    I = lambda k: np.interp(tt, t, w[k])
    bl, blb = I("v(bl)"), I("v(blb)")
    out["bl"], out["blb"] = bl.round(5).tolist(), blb.round(5).tolist()
    out["high"] = {k: bool(v) for k, v in ex.items()}
    if c.arch == "iplus":
        vr = I("v(vref_c)")
        out["vref"] = vr.round(5).tolist()
        out["d"] = {"sa1": ((1 if ex["sa1"] else -1) * (bl - vr)).round(5).tolist(),
                    "sa2": ((1 if ex["sa2"] else -1) * (blb - vr)).round(5).tolist()}
    else:
        out["d"] = {"sa": ((1 if ex["sa"] else -1) * (bl - blb)).round(5).tolist()}
    # accessed-cell disturbance, running maximum
    cells = [(info["ra"], c.a)] + ([(info["rb"], c.b)] if c.arch == "iplus" and info["rb"] != info["ra"] else [])
    dist = np.zeros_like(t)
    for r, val in cells:
        q, qb = w[f"v(q{r})"], w[f"v(qb{r})"]
        low, high = (q, qb) if val == 0 else (qb, q)
        dist = np.maximum(dist, np.maximum(low, vdd - high))
    dist = np.where(t >= C.T_EN, dist, 0)
    out["disturb_max"] = np.interp(tt, t, np.maximum.accumulate(dist)).round(5).tolist()
    # cumulative energies from the WL onset (fJ)
    ce = {}
    m = t >= C.T_EN
    for src, v in (("Vwl", vdd), ("Vcell", vdd), ("Vpre", vdd)) + ((("Vref", round(c.vref_ratio * vdd, 4)),)
                                                                   if c.arch == "iplus" else ()):
        p = -w[f"i({src})"] * v
        cum = np.concatenate([[0.0], np.cumsum(0.5 * (p[1:] + p[:-1]) * np.diff(t))])
        cum = cum - np.interp(C.T_EN, t, cum)
        ce[src] = (np.interp(tt, t, cum) * 1e15).round(3).tolist()
    out["energy_cum_fJ"] = ce
    out["wd_delay_ps"] = (t0 - C.T_EN) * 1e12
    return out


def reduce_sig(w, info):
    # decision checked at SAE + 0.55 ns, before the restore phase starts (SAE + 0.6 ns)
    r = C.reduce(w, dict(info, t_end=info["t_sae"] + 0.65e-9))
    t = w["time"]
    vdd = info["vdd"]
    tr = info["t_rst"]
    r["restore_energy_fJ"] = S.energy(t, w["i(Vpre)"], vdd, tr, t[-1]) * 1e15
    r["bl_end"], r["blb_end"] = float(w["v(bl)"][-1]), float(w["v(blb)"][-1])
    # swing at WL off (SAE) + post-SAE droop before restore (what the restore has to replace)
    r["bl_pre_restore"] = float(np.interp(tr, t, w["v(bl)"]))
    r["blb_pre_restore"] = float(np.interp(tr, t, w["v(blb)"]))
    return r


def simulate(c, mode):
    key = case_key(c, mode)
    e = cache().get(key)
    if e:
        return e["res"]
    j, info = _job(c, mode)
    t0 = time.time()
    w = S.run(**j)
    res = {"traj": reduce_traj, "sig": reduce_sig}.get(mode, C.reduce)(w, info)
    del w
    cache_put(key, res, f"run22 {mode} {time.strftime('%Y-%m-%d %H:%M')}", round(time.time() - t0, 1))
    return res


class Pool:
    """event-driven: callers submit (case, mode) and get futures; cached cases resolve immediately."""
    def __init__(self, workers=WORKERS):
        self.ex = ThreadPoolExecutor(workers)
        self.n_sim = 0
        self.inflight = {}

    def submit(self, c, mode="std"):
        k = case_key(c, mode)
        f = self.inflight.get(k)
        if f is not None:
            return f                              # same case already queued by another task: share it
        if k not in cache():
            self.n_sim += 1
        f = self.ex.submit(simulate, c, mode)
        self.inflight[k] = f
        return f


def drive(tasks, pool, label):
    """tasks: objects with .start(pool) -> list of futures, .step(results) -> list of futures (empty = done)."""
    live = {}
    for tk in tasks:
        fs = tk.start(pool)
        if fs:
            live[tk] = fs
    t0 = time.time()
    while live:
        allf = [f for fs in live.values() for f in fs]
        wait(allf, return_when=FIRST_COMPLETED)
        for tk in list(live):
            fs = live[tk]
            if all(f.done() for f in fs):
                res = [f.result() for f in fs]
                nxt = tk.step(res)
                if nxt:
                    live[tk] = nxt
                else:
                    del live[tk]
                    print(f"[{label}] {time.time() - t0:7.0f} s  done {tk.name}: {tk.summary()}  "
                          f"(open {len(live)}, sims {pool.n_sim})", flush=True)


def mk(**kw):
    return C.Case(**kw)


def pats(arch):
    return [(a, b) for a in (0, 1) for b in (0, 1)] if arch == "iplus" else [(0, 0), (1, 0)]


# worst-pattern subsets: I+ (0,0) = SA1 discharge / SA2 high, (1,1) = SA1 high / SA2 discharge (measured symmetric to
# < 1 mV in every preserved probe); B2 (0,0) / (1,0) symmetric. The remaining patterns are added at a candidate pass.
PROBE_PATS = {"iplus": [(0, 0), (1, 1)], "b2": [(0, 0)]}


# ------------------------------------------------------------------------------------------------ trajectories
class Traj:
    def __init__(self, arch, corner, n, wmax, coupling="foundry", agg=("quiet", "quiet"), vref=0.70, a=0, b=0):
        self.c = mk(arch=arch, n=n, corner=corner, coupling=coupling, window_ns=wmax, a=a, b=b, agg_l=agg[0],
                    agg_r=agg[1], vref_ratio=vref, vos=0.0, sa_fire=False, t_after_ns=0.05, tag=f"c22t{arch[0]}{n}")
        self.name = f"traj {arch} {corner} N={n} {coupling} {agg[0]},{agg[1]} vref={vref} w<={wmax}"
        self.r = None

    def start(self, pool):
        return [pool.submit(self.c, "traj")]

    def step(self, res):
        self.r = res[0]
        return []

    def summary(self):
        return f"w149 = {w_cross(self.r, G)}"


def w_cross(tr, g, vref_to=None, g_high=None, held=False):
    """first window (ns) at which every SA input of the trajectory reaches its guard (low / discharging side: g,
    held-high side: g_high, default g; g_high < 0 ignores the high side). vref_to (x VDD) moves the I+ reference
    (low side gains the shift, high side loses it) for the E2 projection. held=True: the criterion must also hold
    up to w_max (development monotonic). None if not reached by w_max."""
    ws = np.array(tr["w_ns"])
    s = 0.0 if vref_to is None else (vref_to - tr["vref_ratio"]) * tr["vdd"]
    gh = g if g_high is None else g_high
    ms = []
    for k, d in tr["d"].items():
        hi = tr["high"][k] and tr["arch"] == "iplus"
        if hi and gh < 0:
            continue
        ms.append(np.array(d) - (s if hi else -s) - (gh if hi else g))
    m = np.min(ms, axis=0)                      # >= 0 where every SA meets its guard
    ok = m >= 0
    if held:
        if not ok[-1]:
            return None
        i = len(ok) - 1
        while i > 0 and ok[i - 1]:
            i -= 1
    else:
        idx = np.nonzero(ok)[0]
        if not len(idx):
            return None
        i = int(idx[0])
    if i == 0:
        return float(ws[0])
    return float(ws[i - 1] + (0 - m[i - 1]) * (ws[i] - ws[i - 1]) / (m[i] - m[i - 1]))


# ------------------------------------------------------------------------------------------------ guarded w_min
class WMin:
    """measured guarded w_min on the 50 ps grid. Brackets from the cache are used first; probes start at the
    trajectory prediction. pass(w) = every pattern correct with the adverse guard."""
    def __init__(self, arch, corner, n, pred, coupling="foundry", agg=("quiet", "quiet"), vref=0.70, g=G):
        self.arch, self.corner, self.n, self.cp, self.agg, self.vref, self.g = arch, corner, n, coupling, agg, vref, g
        self.pred = pred
        self.name = f"wmin {arch} {corner} N={n} {coupling} {agg[0]},{agg[1]} vref={vref} g={g}"
        self.lo, self.hi = None, None           # largest failing / smallest passing grid window
        self.trace = []
        self.cur = None
        self.max_probes = 6

    def case(self, w, a, b):
        return mk(arch=self.arch, n=self.n, corner=self.corner, coupling=self.cp, window_ns=w, a=a, b=b,
                  agg_l=self.agg[0], agg_r=self.agg[1], vref_ratio=self.vref, vos=self.g, tag=f"c22{self.arch[0]}{self.n}")

    def _known(self):
        """brackets from already-cached guarded results (any earlier run, any pattern subset)."""
        for w in GRID:
            rs = [cache().get(case_key(self.case(w, a, b), "std")) for a, b in pats(self.arch)]
            rs_ = [e["res"] for e in rs if e]
            if any(not r["correct"] for r in rs_):
                self.lo = w if self.lo is None else max(self.lo, w)
            elif len(rs_) == len(rs):
                self.hi = w if self.hi is None else min(self.hi, w)

    def _next_w(self):
        """first probe: the trajectory prediction rounded up to the grid; then the neighbour on the open side
        (closes the bracket when the prediction is within one step); after two such steps: doubling / bisection."""
        n = len(GRID)
        lo_i = GRID.index(self.lo) if self.lo is not None else -1
        hi_i = GRID.index(self.hi) if self.hi is not None else n       # n = virtual 'beyond the grid'
        if hi_i - lo_i <= 1:
            return None
        if not self.trace and self.pred is not None:
            pi = next((i for i, g in enumerate(GRID) if g >= self.pred - 1e-9), n - 1)
        elif not self.trace:
            pi = (lo_i + hi_i) // 2 if hi_i < n else min(lo_i + 4, n - 1)
        elif len(self.trace) <= 2:
            pi = hi_i - 1 if self.trace[-1]["pass"] else lo_i + 1
        elif hi_i == n:
            pi = min(lo_i + 2, n - 1)
        elif lo_i == -1:
            pi = max(hi_i - 2, 0)
        else:
            pi = (lo_i + hi_i) // 2
        pi = max(lo_i + 1, min(pi, hi_i - 1, n - 1))
        return GRID[pi]

    def _submit(self, pool, w, patterns):
        self.cur = (w, patterns)
        return [pool.submit(self.case(w, a, b)) for a, b in patterns]

    def start(self, pool):
        self._known()
        w = self._next_w()
        if w is None:
            return []
        return self._submit(pool, w, PROBE_PATS[self.arch])

    def step(self, res):
        w, ps = self.cur
        ok = all(r["correct"] for r in res)
        if ok and len(ps) < len(pats(self.arch)):
            rest = [p for p in pats(self.arch) if p not in ps]
            return self._submit_more(w, ps, res, rest)
        self.trace.append({"w": w, "pass": ok, "patterns": [list(p) for p in ps],
                           "worst_pre_mV": min(_minpre(r) for r in res) * 1e3,
                           "worst_dyn_mV": min(_mindyn(r) for r in res) * 1e3})
        if ok:
            self.hi = w if self.hi is None else min(self.hi, w)
        else:
            self.lo = w if self.lo is None else max(self.lo, w)
        if self.hi is None and self.lo is not None and self.lo >= GRID[-1]:
            return []
        if len(self.trace) >= self.max_probes:
            self.capped = True                   # not bracketed within the probe budget: reported as unresolved
            return []
        nw = self._next_w()
        if nw is None:
            return []
        return self._submit(self._pool, nw, PROBE_PATS[self.arch])

    def _submit_more(self, w, ps, res, rest):
        self._prev = res
        self.cur = (w, ps + rest)
        fs = [self._pool.submit(self.case(w, a, b)) for a, b in rest]
        # wrap so step() sees all patterns: the earlier results are already cached -> resolve immediately
        fs = [self._pool.submit(self.case(w, a, b)) for a, b in ps] + fs
        return fs

    def summary(self):
        return f"w_min = {self.hi} ns (fail at {self.lo}); pred {self.pred}"

    def result(self):
        return {"w_min_ns": self.hi, "w_fail_ns": self.lo, "pred_ns": self.pred, "trace": self.trace,
                "bracketed": self.hi is not None and self.lo is not None and
                round(self.hi - self.lo, 3) <= 0.05 + 1e-9,
                "failed_sides": self.fail_sides(),
                "note": ("probe budget reached: not bracketed" if getattr(self, "capped", False) else
                         None if self.hi is not None else "fails at every probed window")}

    def fail_sides(self):
        """which SA inputs were wrong in the failing probes (I+: low = expected-low line, high = held line)."""
        out = set()
        for w in sorted({t["w"] for t in self.trace if not t["pass"]}):
            for a, b in pats(self.arch):
                e = cache().get(case_key(self.case(w, a, b), "std"))
                if not e:
                    continue
                r = e["res"]
                for k in ("sa1", "sa2", "sa"):
                    if k in r and not r[k]["correct"]:
                        exp_hi = {"sa1": a == 1, "sa2": b == 0, "sa": None}[k]
                        out.add("differential" if exp_hi is None else ("high" if exp_hi else "low"))
        return sorted(out)


def _minpre(r):
    return min(r[k]["pre_sense_V"] for k in ("sa1", "sa2", "sa") if k in r)


def _mindyn(r):
    return min(r[k]["dyn_min_V"] for k in ("sa1", "sa2", "sa") if k in r)


def attach(tasks, pool):
    for t in tasks:
        t._pool = pool
    return tasks


# ------------------------------------------------------------------------------------------------ plans
E3_PLAN = {  # (arch, corner): (rows, trajectory w_max)
    ("iplus", "ss"): ((16, 32, 64, 128, 192, 256), {16: 1.2, 32: 1.2, 64: 1.2, 128: 1.6, 192: 2.2, 256: 2.6}),
    ("iplus", "tt"): ((16, 64, 128, 192, 256), {16: 1.2, 64: 1.2, 128: 1.5, 192: 1.8, 256: 2.2}),
    ("iplus", "ff"): ((16, 64, 128, 192, 256), {16: 1.2, 64: 1.2, 128: 1.4, 192: 1.6, 256: 2.0}),
    ("b2", "ss"): ((16, 32, 64, 128, 192, 256, 384, 512), {16: 0.8, 32: 0.8, 64: 0.8, 128: 0.8, 192: 1.0, 256: 1.2,
                                                         384: 1.4, 512: 1.8}),
    ("b2", "tt"): ((16, 64, 128, 256, 512), {16: 0.8, 64: 0.8, 128: 0.8, 256: 1.2, 512: 1.6}),
    ("b2", "ff"): ((16, 64, 128, 256, 512), {16: 0.8, 64: 0.8, 128: 0.8, 256: 1.2, 512: 1.6}),
}
E1W = [(a, cp, ag) for a in ("iplus", "b2") for cp in ("foundry", "minpitch") for ag in (("quiet", "quiet"),
                                                                                       ("cell", "quiet"))]
E2_VREF = (0.75, 0.80, 0.83, 0.86)
E2_N = {"ss": (128, 192, 256), "ff": (128, 256)}


def traj_tasks():
    T = []
    for (a, c), (ns, wm) in E3_PLAN.items():
        for n in ns:
            T.append(Traj(a, c, n, wm[n]))
    for a in ("iplus", "b2"):                          # continuity with the stored (schematic C) study
        for n in (64, 128, 256):
            T.append(Traj(a, "ss", n, E3_PLAN[(a, "ss")][1][n], coupling="none"))
    for a, cp, ag in E1W:                              # E1 w_min under coupling (the 'cell' aggressor is window-free)
        if (cp, ag) != ("foundry", ("quiet", "quiet")):
            T.append(Traj(a, "ss", 128, 1.6 if a == "iplus" else 0.8, coupling=cp, agg=ag))
    # I+ high side of the other polarity (1,1) at the deepest rows (symmetry check of the single-trajectory method)
    T.append(Traj("iplus", "ss", 256, 2.6, a=1, b=1))
    T.append(Traj("iplus", "ff", 256, 2.0, a=1, b=1))
    # E2: the reference only enters the pre-SAE circuit through SA gate inputs, but the Vref node's own development
    # (dummy-line coupling, chain) is measured directly at each reference
    for v in (0.80, 0.86):
        for n in (128, 256):
            T.append(Traj("iplus", "ss", n, 2.6 if n == 256 else 1.6, vref=v))
    return T


_TT = None


def traj_tasks_cached():
    global _TT
    if _TT is None:
        _TT = traj_tasks()
    return _TT


def get_traj(a, c, n, cp="foundry", ag=("quiet", "quiet"), v=0.70, ab=(0, 0)):
    for t in traj_tasks_cached():
        cc = t.c
        if (cc.arch, cc.corner, cc.n, cc.coupling, (cc.agg_l, cc.agg_r), round(cc.vref_ratio, 3), (cc.a, cc.b)) == \
                (a, c, n, cp, ag, round(v, 3), ab):
            e = cache().get(case_key(cc, "traj"))
            return e["res"] if e else None
    return None


def kick_loss(a, c, n):
    """measured loss of the worst SA input during regeneration (pre-sense - dynamic minimum, vos = 0) from the signal
    run of the same column at the nearest measured depth; used only to place the first probe."""
    best = None
    for nn in (16, 64, 128, 256, 512):
        e = cache().get(case_key(mk(arch=a, n=nn, corner=c, coupling="foundry", window_ns=C.WINDOW[a][c], a=0, b=0,
                                    vos=0.0), "sig"))
        if e and (best is None or abs(math.log(nn / n)) < best[0]):
            r = e["res"]
            k = "sa1" if a == "iplus" else "sa"
            best = (abs(math.log(nn / n)), max(0.0, r[k]["pre_sense_V"] - r[k]["dyn_min_V"]))
    return best[1] if best else 0.0


def _pred(tr, g_low, v=None):
    """first probe: both sides meet the guard; if the held-high side never does (high Vref, coupled held line), start
    where the low side alone does (the guarded runs then measure the high-side failure directly)."""
    if not tr:
        return None
    return w_cross(tr, g_low, v, g_high=G) or w_cross(tr, g_low, v, g_high=-1)


def confirm_tasks():
    T = []
    for (a, c), (ns, _) in E3_PLAN.items():
        for n in ns:
            tr = get_traj(a, c, n)
            dk = kick_loss(a, c, n)
            T.append(WMin(a, c, n, w_cross(tr, G + dk, g_high=G) if tr else None))
            if a == "b2":                                     # fairness variant: B2 guard without a Vref-error term
                T.append(WMin(a, c, n, w_cross(tr, G_SA + dk) if tr else None, g=G_SA))
    for a in ("iplus", "b2"):
        for n in (64, 128, 256):
            tr = get_traj(a, "ss", n, cp="none")
            T.append(WMin(a, "ss", n, w_cross(tr, G + kick_loss(a, "ss", n), g_high=G) if tr else None,
                          coupling="none"))
    for a, cp, ag in E1W:
        tr = get_traj(a, "ss", 128, cp=cp, ag=ag)
        T.append(WMin(a, "ss", 128, _pred(tr, G + kick_loss(a, "ss", 128)), coupling=cp, agg=ag))
    for v in E2_VREF:
        for c, ns in E2_N.items():
            for n in ns:
                tr = get_traj("iplus", c, n)
                T.append(WMin("iplus", c, n, _pred(tr, G + kick_loss("iplus", c, n), v), vref=v))
    # de-duplicate (the foundry/quiet E1 case is an E3 case)
    seen, out = set(), []
    for t in T:
        if t.name not in seen:
            seen.add(t.name)
            out.append(t)
    return out


class Single:
    def __init__(self, cases, mode, name):
        self.cases, self.mode, self.name = cases, mode, name
        self.res = None

    def start(self, pool):
        return [pool.submit(c, self.mode) for c in self.cases]

    def step(self, res):
        self.res = res
        return []

    def summary(self):
        return f"{len(self.res)} cases, correct {sum(r['correct'] for r in self.res)}"


def sig_tasks():
    T = []
    for (a, c), (ns, _) in E3_PLAN.items():
        for n in ns:
            if n not in (16, 64, 128, 256, 512):
                continue
            ps = [(0, 0), (0, 1), (1, 0)] if a == "iplus" else [(0, 0)]
            T.append(Single([mk(arch=a, n=n, corner=c, coupling="foundry", window_ns=C.WINDOW[a][c], a=x, b=y,
                                vos=0.0, t_after_ns=1.5, tag="c22s") for x, y in ps], "sig", f"sig {a} {c} N={n}"))
    return T


class VCrit:
    """largest adverse offset that still decides correctly at the as-built window (10 mV grid), started at the
    measured dynamic minimum of the signal run."""
    def __init__(self, arch, corner, n, a, b, est):
        self.arch, self.corner, self.n, self.a, self.b = arch, corner, n, a, b
        self.est = est
        self.name = f"vcrit {arch} {corner} N={n} {a}{b}"
        self.ok, self.bad = None, None

    def case(self, v):
        return mk(arch=self.arch, n=self.n, corner=self.corner, coupling="foundry", window_ns=C.WINDOW[self.arch][self.corner],
                  a=self.a, b=self.b, vos=v, tag=f"c22v{self.arch[0]}{self.n}")

    def start(self, pool):
        self.v = round(max(0.0, round(self.est, 2)), 2)
        return [pool.submit(self.case(self.v))]

    def step(self, res):
        if res[0]["correct"]:
            self.ok = self.v if self.ok is None else max(self.ok, self.v)
        else:
            self.bad = self.v if self.bad is None else min(self.bad, self.v)
        if self.ok is not None and self.bad is not None and round(self.bad - self.ok, 3) <= 0.01:
            return []
        if self.bad is None:
            self.v = round(self.ok + 0.02, 2)
        elif self.ok is None:
            self.v = round(max(0.0, self.bad - 0.02), 2)
            if self.bad <= 0.0:
                return []
        else:
            self.v = round(self.ok + 0.01, 2)
        return [self._pool.submit(self.case(self.v))]

    def summary(self):
        return f"V_crit in [{self.ok}, {self.bad}) V"


def vcrit_tasks():
    T = []
    for a in ("iplus", "b2"):
        for c in ("ss", "ff"):
            for n in (16, 128):
                ab = (0, 0)
                e = cache().get(case_key(mk(arch=a, n=n, corner=c, coupling="foundry", window_ns=C.WINDOW[a][c],
                                            a=0, b=0, vos=0.0), "sig"))
                if not e:
                    continue
                T.append(VCrit(a, c, n, *ab, _mindyn(e["res"])))
    return T


def e1_cases():
    """exactly the exp22.e1 matrix (same Case objects), so the 231 cached cases are reused."""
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
                    for x, y in pats(a):
                        for vos in (0.0, G):
                            cases.append((sname, C.Case(arch=a, n=n, corner=c, coupling=cp, window_ns=w, a=x, b=y,
                                                        agg_l=ag[0], agg_r=ag[1], vos=vos, tag="c22e1")))
    return cases


def e1_tasks():
    cs = e1_cases()
    groups = {}
    for s, c in cs:
        groups.setdefault((c.arch, c.corner, c.n, c.coupling, s), []).append(c)
    # B2 first (never measured), then I+ FF, then I+ 16 rows
    order = sorted(groups, key=lambda k: (k[0] != "b2", k[1] != "ss", k[2] != 128))
    return [Single(groups[k], "std", "e1 " + " ".join(map(str, k))) for k in order]


def e1c_cases():
    """CORRECTED aggressor timing (audit): exp22.e1 timed 'fall@' / 'rise@' from the WL-driver INPUT, while the window
    starts at the driver OUTPUT, so its 'fall_regen_left' started wd - 20 ps BEFORE SAE (wd = 216 / 236 ps at SS for
    I+ / B2) and its '*_late_*' aggressors ~370 ps before SAE. Here the times are referenced to the true SAE:
      fall_regen_left_c : fall 20 ps AFTER SAE (during regeneration)
      fall_late_left_c  : fall 150 ps before SAE
      rise_late_left_c  : rise 150 ps before SAE
    N = 128, SS, as-built windows, foundry and minpitch coupling, all patterns, vos 0 and G."""
    out = []
    for a in ("iplus", "b2"):
        w = C.WINDOW[a]["ss"]
        wd = C.wd_delay(a, "ss") * 1e9
        sc = {"fall_regen_left_c": (f"fall@{wd + w + 0.02:.3f}", "quiet"),
              "fall_late_left_c": (f"fall@{wd + w - 0.15:.3f}", "quiet"),
              "rise_late_left_c": (f"rise@{wd + w - 0.15:.3f}", "quiet")}
        for cp in ("foundry", "minpitch"):
            for sname, ag in sc.items():
                for x, y in pats(a):
                    for vos in (0.0, G):
                        out.append((sname, C.Case(arch=a, n=128, corner="ss", coupling=cp, window_ns=w, a=x, b=y,
                                                  agg_l=ag[0], agg_r=ag[1], vos=vos, tag="c22e1c")))
    return out


def e1c_tasks():
    groups = {}
    for s, c in e1c_cases():
        groups.setdefault((c.arch, c.coupling, s), []).append(c)
    return [Single(v, "std", "e1c " + " ".join(k)) for k, v in groups.items()]


# ------------------------------------------------------------------------------------------------ commands
def status():
    cc = cache()
    modes = {}
    for k in cc:
        m = json.loads(k)[-1]
        modes[m] = modes.get(m, 0) + 1
    print("cache entries by mode:", modes)
    tt = traj_tasks_cached()
    print(f"trajectories: {sum(case_key(t.c, 'traj') in cc for t in tt)} / {len(tt)}")
    e1 = e1_cases()
    print(f"E1 matrix: {sum(case_key(c, 'std') in cc for _, c in e1)} / {len(e1)}")
    sg = [c for t in sig_tasks() for c in t.cases]
    print(f"signal runs: {sum(case_key(c, 'sig') in cc for c in sg)} / {len(sg)}")
    w = [e.get("wall_s") for e in cc.values() if e.get("wall_s")]
    if w:
        print(f"simulated in this continuation: {len(w)} runs, {sum(w) / 3600:.2f} CPU-h")


def run_tasks(tasks, label):
    pool = Pool()
    attach(tasks, pool)
    drive(tasks, pool, label)
    pool.ex.shutdown()
    return tasks


def main():
    os.makedirs(OUT, exist_ok=True)
    cmd = sys.argv[1]
    if cmd == "seed":
        seed()
    elif cmd == "status":
        status()
    elif cmd == "traj":
        ts = traj_tasks_cached()
        ts.sort(key=lambda t: -(t.c.n * t.c.window_ns * (2 if t.c.arch == "iplus" else 1)))   # longest first
        run_tasks(ts, "traj")
    elif cmd == "confirm":
        ts = confirm_tasks()
        ts.sort(key=lambda t: -(t.n * (2 if t.arch == "iplus" else 1)))
        run_tasks(ts, "confirm")
        json.dump({t.name: t.result() for t in ts}, open(os.path.join(OUT, "wmin22.json"), "w"), indent=1,
                  default=float)
    elif cmd == "sig":
        ts = sig_tasks()
        ts.sort(key=lambda t: -t.cases[0].n)
        run_tasks(ts, "sig")
    elif cmd == "vcrit":
        run_tasks(vcrit_tasks(), "vcrit")
    elif cmd == "e1":
        run_tasks(e1_tasks(), "e1")
    elif cmd == "e1c":
        run_tasks(e1c_tasks(), "e1c")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
