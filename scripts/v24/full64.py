"""V2.4 Track A step 1-2: 64 x 64 full-array transistor-level regression of the frozen V2.3 macro (A2).

Same frozen circuit options and schedule as scripts/v23/verify23.py (macro21 Cfg arch='i21', rowctl='W5', fuse,
verify23.FROZEN timing), but the complete array:
  * 64 rows x 64 physical columns: every bitcell, every column unit (197 T), the W5 row path;
  * no virtual WL columns: wordline far ends are the real cells of column 63;
  * the hierarchical 64-column control tree validated on the 16 x 64 / 32 x 64 arrays
    (group 16, global and local buffers 2.4 um: scripts/v21/scale21.py, scripts/v21/ctrl/contract21.py).

Programs: verify23 and verify23x, unchanged in order and opcodes. Their 4-column data / masks / operand patterns
are tiled over the 64 columns (column c behaves as reduced column c % 4), so every column sees one of the four
operand combinations, and the half-selected / masked columns repeat 16 times across the row. Non-operand rows
are random (seed as in the reduced program), so the golden state differs from the reduced runs; it is computed by
macro21.golden for this array.

Checks (all applied at the OWN window end of each command, no extended windows):
  * verify23.strict: RES / CAR / TAG of all 64 columns and every probed cell (all columns of every row the
    program touches, plus rows 0 and 63); far-end WL < 10 % VDD at every SAE, precharge and command end;
    written cells |q - qb| >= 0.9 VDD;
  * macro21.evaluate: state, sense margin of all 64 columns at SAE vs guard G(corner), RES setup / hold per column
    at its own group clock, disturbance, energy;
  * contract21.check: every RES / CAR / TAG capture of all 64 columns at its own group clock and real D node:
    capture class (must be correct_in_window), setup / hold slack, completion slack. This covers the items that
    were only established at reduced scale: CAR-in-ADD setup (t_carq 2), RES <- CAR completion, k 16 / 8.

PASS = 0 strict failures, 0 evaluate mismatches, 0 contract failures, sense margin >= G, CAR setup >= 0 and the
CAR-in-ADD setup >= 100 ps target reported separately (handover exit criterion).

  python3 scripts/v24/full64.py run  <prog> <corner> [<corner> ...]   prog: v23 | v23x
  python3 scripts/v24/full64.py smoke [corner]        toolchain check: 8 x 8 array, group 4, 4 commands (~minutes)
  python3 scripts/v24/full64.py netlist <prog> <corner>   generate the netlist only (size / vector count, no SPICE)
  python3 scripts/v24/full64.py eval <prog> <corner>      re-evaluate a stored run from its waveforms.npz

Outputs: results/v2.4/full64_<prog>_<corner>.json (summary) and
         results/v2.4/evidence/full64_<prog>_<corner>/ (netlist, ngspice log, waveforms.npz, run.json with
         wall time and peak memory). waveforms.npz is git-ignored; copy it back separately.
Environment: CIM_NGSPICE, PDK_ROOT as in docs/spice_env.md; CIM_OMP_THREADS (default 1) threads per ngspice.
"""
import json
import os
import platform
import resource
import shutil
import subprocess
import sys
import time
import traceback
from dataclasses import replace

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts", "v23"), os.path.join(REPO, "scripts", "v21", "ctrl"),
                os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts")]
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402
import verify23 as V         # noqa: E402
import verify23x as VX       # noqa: E402
import contract21 as K       # noqa: E402

OUT = os.path.join(REPO, "results", "v2.4")
EVID = os.path.join(OUT, "evidence")
R, C = 64, 64
TREE = dict(group=16, gbuf_wn=2.4, lbuf_wn=2.4)       # validated 64-column control tree (scale21 / contract21)
CAR_ADD_SETUP_TARGET_PS = 100.0


def tile(x, cols):
    """4-column pattern -> cols-wide (column c takes reduced column c % 4). None / 'TAG' pass through."""
    if isinstance(x, tuple) and len(x) == 4 and all(v in (0, 1) for v in x):
        return tuple(x[c % 4] for c in range(cols))
    return x


def scale_program(P, mem4, rows, cols, seed, overrides):
    P2 = []
    for p in P:
        if p[0] == "WRITE":
            P2.append((p[0], p[1], tile(p[2], cols), tile(p[3], cols)))
        elif p[0] == "WB":
            P2.append((p[0], p[1], tile(p[2], cols)))
        else:
            P2.append(p)
    mem = M.random_mem(rows, cols, seed=seed)
    for r in overrides:                                   # operand rows: same 4-column pattern, tiled
        for c in range(cols):
            mem[(r, c)] = mem4[(r, c % 4)]
    return P2, mem


def program(prog, rows=R, cols=C):
    if prog == "v23":
        P, mem4 = V.program()
        return scale_program(P, mem4, rows, cols, 11, (V.RA, V.RB))
    if prog == "v23x":
        P, mem4 = VX.program()
        return scale_program(P, mem4, rows, cols, 23, (V.RA, V.RB, 5))
    raise ValueError(prog)


def cfg_full(corner, rows=R, cols=C, tree=TREE):
    return replace(V.cfg_for("i21", corner), rows=rows, cols=cols, virtual_cols=0, **tree)


def make_job(cfg, P, mem, name):
    j, info = M.job(cfg, P, mem, tag=name)
    V.probes(cfg, j)
    if cfg.group:                                         # grouped tree: no flat pchb / sae nets
        j["vectors"] = [x for x in j["vectors"] if x not in ALIAS]
    ng = (cfg.cols + cfg.group - 1) // cfg.group if cfg.group else 0
    extra = [f"v({n}_g{g})" for n in ("ck_res", "ck_car", "ck_tag") for g in range(ng)] + \
            [f"v(xu{c}.xcl.d)" for c in range(cfg.cols)] + [f"v(in_{n})" for n in ("ck_car", "ck_tag")] + \
            ([f"v({n}_g{g})" for n in ("pchb", "sae1", "sae2") for g in range(ng)] if ng else [])
    j["vectors"] = list(dict.fromkeys(j["vectors"] + extra))
    return j, info


def peak_rss_gb():
    ru = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return ru / 2**30 if platform.system() == "Darwin" else ru / 2**20     # bytes on macOS, KiB on Linux


def simulate(j, name):
    """simlib.run with the netlist and log kept in the evidence directory; waveforms -> waveforms.npz."""
    d = os.path.join(EVID, name)
    os.makedirs(d, exist_ok=True)
    t0 = time.time()
    w = S.run(**{**j, "keep": True})
    wall = time.time() - t0
    src = w.pop("__dir__")
    for f in ("tb.sp", "ngspice.log"):
        if os.path.exists(os.path.join(src, f)):
            shutil.copy(os.path.join(src, f), os.path.join(d, f))
    np.savez_compressed(os.path.join(d, "waveforms.npz"), **{K_(k): v for k, v in w.items()})
    shutil.rmtree(src, ignore_errors=True)
    run = {"wall_s": round(wall, 1), "wall_h": round(wall / 3600, 2), "peak_rss_GB": round(peak_rss_gb(), 2),
           "n_vectors": len(j["vectors"]), "n_timepoints": int(len(w["time"])), "host": platform.node(),
           "platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(),
           "ngspice": ngspice_version(), "omp_threads": os.environ.get("CIM_OMP_THREADS", "1"),
           "pdk_root": S.PDK_ROOT, "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    json.dump(run, open(os.path.join(d, "run.json"), "w"), indent=1)
    return w, run


def K_(k):
    return k.replace("v(", "v_").replace("i(", "i_").replace(")", "").replace(".", "_")


def load_waves(name):
    z = np.load(os.path.join(EVID, name, "waveforms.npz"))
    return K.Wv(z)


class _W(dict):
    """dict view of a stored npz with the 'v(a.b)' names the checkers use."""
    def __init__(self, wv, names):
        super().__init__({n: wv[n] for n in names})


def ngspice_version():
    try:
        p = subprocess.run([S.NGSPICE, "-v"], capture_output=True, text=True, timeout=20)
        return " ".join(l.strip("* ") for l in p.stdout.splitlines() if "ngspice-" in l)[:120]
    except Exception:
        return None


def car_add_setup(contract, xp):
    """min CAR setup slack over the arithmetic sense commands (CAR captured inside the ADD / SUB / CMPSUB)."""
    v = []
    for m in contract.get("captures", []):
        p = xp[m["i"]]
        if m["reg"] == "car" and p[0] in ("OP2", "OPR") and p[-1] in ("add", "sub", "cmpsub"):
            v += [g["setup_slack_min_ps"] for g in m["groups"].values() if np.isfinite(g["setup_slack_min_ps"])]
    return min(v) if v else None


# strict() reads the flat control nets; with the grouped tree they are taken at group 0, the group nearest the
# root (earliest PRE / SAE edge), against the far-end WL of column 63: the conservative pairing for the
# WL-off-before-SAE / -precharge checks.
ALIAS = ("v(pchb)", "v(sae1)", "v(sae2)")


def fused_info(cfg, info):
    """contract21 checks each capture against its command's own window end. In the fused design (V2.3 arch B) the
    sense part of a sense -> WB pair has no architectural completion of its own: the pair is one command, as in
    verify23.strict. The sense part's window end is therefore taken as the end of the pair."""
    xp, wins = info["xp"], list(info["wins"])
    for i in range(1, len(xp)):
        p = xp[i - 1]
        makes_res = (p[0] == "OP2" and p[4] in ("logic", "add", "sub")) or \
            (p[0] == "READ" and not (len(p) > 3 and p[3] == "tag")) or (p[0] == "LOCAL" and p[1] == "RES")
        if cfg.fuse and xp[i][0] == "WB" and makes_res:
            wins[i - 1] = (wins[i - 1][0], wins[i][1])
    return {**info, "wins": wins}


def analyse(cfg, info, w, prog, corner, run, P):
    if cfg.group:
        for a in ALIAS:
            w[a] = w[a.replace(")", "_g0)")]
    ev = M.evaluate(w, info)
    st = V.strict(w, info)
    try:
        ct = K.check(cfg, fused_info(cfg, info), K.Wv(w))
        ct_err = None
    except Exception:
        ct, ct_err = {"contract_failures": ["checker error"], "captures": []}, traceback.format_exc()
    mg = [m.get("sense_margin_min_mV") for m in ev["commands"] if m.get("sense_margin_min_mV") is not None]
    cas = car_add_setup(ct, info["xp"])
    res = {"doc": __doc__, "prog": prog, "arch": "i21", "corner": corner, "rows": cfg.rows, "cols": cfg.cols,
           "cfg": dict(vars(cfg)), "guard_mV": V.GUARD_mV.get(corner), "program": [str(p) for p in P],
           "windows_ticks": info["wins"], "n_probe_cells": len(info["probe"]), "run": run,
           "harness_evaluate": {k: v for k, v in ev.items() if k != "commands"},
           "per_command": [{k: v for k, v in m.items() if k != "res_hold_slack_ps"} for m in ev["commands"]],
           "strict": st, "contract": ct, "contract_error": ct_err, "wl_edges": V.wl_edges(w, info),
           "sense_margin_min_mV": min(mg) if mg else None, "car_add_setup_min_ps": cas}
    res["sense_margin_ok"] = bool(mg) and res["guard_mV"] is not None and min(mg) >= res["guard_mV"]
    res["car_add_setup_target_met"] = cas is not None and cas >= CAR_ADD_SETUP_TARGET_PS
    res["PASS"] = (st["n_strict_fail"] == 0 and ev["n_mismatch"] == 0 and not ct.get("contract_failures")
                   and ct_err is None and res["sense_margin_ok"])
    return res


def run_one(prog, corner):
    cfg = cfg_full(corner)
    P, mem = program(prog)
    name = f"full64_{prog}_{corner}"
    j, info = make_job(cfg, P, mem, name)
    print(f"[{time.strftime('%H:%M:%S')}] start {name}: {len(j['vectors'])} vectors, {len(info['probe'])} probed cells",
          flush=True)
    w, run = simulate(j, name)
    res = analyse(cfg, info, w, prog, corner, run, P)
    write(res, name)
    return res


def write(res, name):
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, f"{name}.json"), "w"), indent=1,
              default=lambda o: float(o) if np.isscalar(o) else str(o))
    st, ev = res["strict"], res["harness_evaluate"]
    print(f"[{time.strftime('%H:%M:%S')}] {name} {'PASS' if res['PASS'] else 'FAIL'}: strict {st['n_strict_fail']}, "
          f"mismatch {ev['n_mismatch']}, contract {len(res['contract'].get('contract_failures') or [])}, "
          f"margin {res['sense_margin_min_mV']} (G {res['guard_mV']}), CAR-in-ADD setup {res['car_add_setup_min_ps']}, "
          f"RES setup {ev['res_setup_slack_min_ps']}, hold {ev['res_hold_slack_min_ps']}, "
          f"WL@SAE {st['wl_far_max_at_sae_V']:.3f}, {res['run'].get('wall_h')} h, {res['run'].get('peak_rss_GB')} GB",
          flush=True)


def evaluate_stored(prog, corner):
    cfg = cfg_full(corner)
    P, mem = program(prog)
    name = f"full64_{prog}_{corner}"
    j, info = make_job(cfg, P, mem, name)
    wv = load_waves(name)
    w = _W(wv, ["time"] + [v for v in j["vectors"] if wv.get(v) is not None])
    run = json.load(open(os.path.join(EVID, name, "run.json")))
    write(analyse(cfg, info, w, prog, corner, run, P), name)


def smoke(corner="tt"):
    """8 x 8 array with a 4-column-group tree: checks ngspice + OSDI + PDK + the analysis chain end to end."""
    cfg = cfg_full(corner, rows=8, cols=8, tree=dict(group=4, gbuf_wn=2.4, lbuf_wn=2.4))
    P = [("WRITE", 2, tile((1, 0, 1, 0), 8), None), ("LOCAL", "CAR", 0),
         ("OP2", 0, 7, None, "add"), ("WB", 3, None), ("READ", 3)]
    mem = M.random_mem(8, 8, seed=1)
    for c in range(8):
        mem[(0, c)], mem[(7, c)] = (0, 0, 1, 1)[c % 4], (0, 1, 0, 1)[c % 4]
    name = f"full64_smoke_{corner}"
    j, info = make_job(cfg, P, mem, name)
    w, run = simulate(j, name)
    res = analyse(cfg, info, w, "smoke", corner, run, P)
    write(res, name)
    return res


def netlist(prog, corner):
    cfg = cfg_full(corner)
    P, mem = program(prog)
    name = f"full64_{prog}_{corner}"
    j, info = make_job(cfg, P, mem, name)
    d = os.path.join(S.BUILD, name + "_netlist")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "tb.sp")
    open(p, "w").write(S.header(corner=j["corner"], temp=j["temp"], libs=j["libs"]) + "\n" + j["body"] + "\n" +
                       S.control(j["analysis"], j["vectors"], "out.txt", j["save_only"]) + "\n")
    nm = sum(1 for l in j["body"].splitlines() if l[:1] in ("X", "x"))
    print(json.dumps({"netlist": p, "bytes": os.path.getsize(p), "instances_top": nm, "vectors": len(j["vectors"]),
                      "probe_cells": len(info["probe"]), "commands": len(info["xp"]),
                      "sim_time_ns": round((len(info["ticks"]) + 12) * cfg.tick * 1e9, 2), "analysis": j["analysis"]},
                     indent=1))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("run", "smoke", "netlist", "eval"):
        sys.exit(__doc__)
    if a[0] == "smoke":
        smoke(a[1] if len(a) > 1 else "tt")
    elif a[0] == "netlist":
        netlist(a[1], a[2])
    elif a[0] == "eval":
        evaluate_stored(a[1], a[2])
    else:
        from concurrent.futures import ThreadPoolExecutor
        corners = a[2:] or ["ss", "tt", "ff"]
        with ThreadPoolExecutor(len(corners)) as ex:
            list(ex.map(lambda c: run_one(a[1], c), corners))
