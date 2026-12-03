"""V2.3 §13 reduced-circuit verification of the frozen architecture (B on col_i21, W5 row control, staged fused
sense->write, V2.3 timing contract) — transistor level, macro21 generator (V2.3 options), SG13G2 PSP103.

Circuit: 64 rows x 4 physical columns (every cell, bitline RC, the real W5 row path for 64 rows: predecoders, static
row select, 16-row group-gated enables with trunk RC, gated WL drivers) + 60 virtual columns of lumped WL load (the
64-column WL RC / gate load of the selected rows). Column control distribution: flat, 4 columns — the 64-column
control tree is NOT represented here (its timing items, RES <- CAR completion and CAR-in-ADD setup, were measured on
the complete 16 x 64 arrays: timing_closure_validation.md); this test covers the row-count-dependent items.
Columns hold the four operand combinations: row a = (0, 0, 1, 1), row b = (0, 1, 0, 1).

Strict checks (no extended windows):
  * architectural state (RES / CAR / TAG, all 256 cells) at the OWN window end of every command; for a fused pair the
    window is the combined command (the sense part has no architectural completion of its own)
  * every wordline far end < 10 % VDD at: every SAE rise (WL off before SAE), every precharge start (no
    precharge / WL overlap), every command end (no WL extending into the next command)
  * sense margin at SAE >= guard G(corner) = |mu| + 3 sigma (Phase E MC of the as-built SA) + 20 mV Vref allowance
  * written cells |q - qb| >= 0.9 VDD at the window end; disturbance of unwritten cells; RES setup slack; energy
  python3 scripts/v23/verify23.py run [corner ...]   -> results/v2.3/verify23_<arch>_<corner>.json
"""
import json
import os
import sys
from dataclasses import replace

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts")]
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")
PVT = {"ss": (1.08, -40), "tt": (1.2, 27), "ff": (1.32, 125)}
GUARD_mV = {"ss": 114.7, "tt": 134.5, "ff": 153.7}          # iplus23.py: |mu| + 3 sigma + 20 mV
R, C, VC = 64, 4, 60
RA, RB = 0, 63

# V2.3 frozen timing (ticks of 50 ps), see docs/research/v23_instruction_timing_contract.md
FROZEN = dict(t_pre=12, t_dev=10, t_wo=12, t_sa=28, t_wr=20, t_gap=4, t_gw=12, t_lset=10, t_lpost=16, t_spost=8,
              t_carq=2, t_wsu=2, vref_ratio=0.80, rowctl="W5", wl_driver="inv2")


def cfg_for(arch, corner, **kw):
    vdd, temp = PVT[corner]
    base = dict(arch=arch, rows=R, cols=C, virtual_cols=VC, corner=corner, vdd=vdd, temp=temp,
                fuse=arch == "i21", **FROZEN)
    base.update(kw)
    return M.Cfg(**base)


def program():
    a, b = RA, RB
    P = [
        ("WRITE", 5, (1, 0, 1, 0), None),                 # unmasked write
        ("WRITE", 6, (0, 1, 1, 0), (1, 1, 0, 1)),          # masked write (column 2 half-selected, must keep)
        ("OP2", a, b, "AND", "logic"), ("WB", 10, None),   # fused logic, rows at the two ends of the array
        ("OP2", a, b, "XOR", "logic"), ("WB", 11, None),
        ("OP2", b, a, "ANDN", "logic"), ("WB", 12, None),  # asymmetric function, ports swapped
        ("LOCAL", "CAR", 0),
        ("OP2", a, b, None, "add"), ("WB", 13, None),      # FA with CAR = 0
        ("OP2", 5, 6, None, "add"), ("WB", 14, None),      # FA with the carry of the previous add (back-to-back)
        ("LOCAL", "CAR", 1),
        ("OP2", a, b, None, "sub"), ("WB", 15, None),      # native subtract
        ("OP2", a, b, None, "cmpsub"),                     # compare: CAR only, no write
        ("LOCAL", "RES", "CAR"), ("WB", 16, None),         # CAR -> row (fused local + write)
        ("READ", 5, "COPY", "tag"),                        # TAG <- row 5 (single-row access)
        ("READ", b), ("WB", 17, "TAG"),                    # TAG-masked move (conditional write)
        ("OP2", 17, a, "OR", "logic"), ("WB", 17, None),   # in place: destination = source row
        ("READ", 17),                                      # external read (non-fused)
        ("READ", 16),
    ]
    mem = M.random_mem(R, C, seed=11)
    for c in range(C):
        mem[(a, c)] = (0, 0, 1, 1)[c]
        mem[(b, c)] = (0, 1, 0, 1)[c]
    return P, mem


def far(cfg, wl):
    return f"v({wl}_v)" if cfg.virtual_cols else f"v({wl}_{cfg.cols - 1})"


def sae_names(cfg):
    return ("sae",) if cfg.arch in ("iref", "conv21") else ("sae1", "sae2")


def probes(cfg, j):
    """add the far-end WL and control probes strict() needs to a macro21 job."""
    wls = [f"wl{r}" for r in range(cfg.rows)] + ([f"wlr{r}" for r in range(cfg.rows)] if cfg.split else [])
    j["vectors"] = list(dict.fromkeys(j["vectors"] + [far(cfg, x) for x in wls] + ["v(in_aen)", "v(pchb)"]
                                      + (["v(in_ben)"] if cfg.split else []) + [f"v({n})" for n in sae_names(cfg)]))
    return j


def strict(w, info):
    cfg = info["cfg"]
    t, vdd = w["time"], cfg.vdd
    gold = M.golden(cfg, info["xp"], info["ic_mem"], info["ic_latch"])
    wins, xp = info["wins"], info["xp"]
    wls = [f"wl{r}" for r in range(cfg.rows)] + ([f"wlr{r}" for r in range(cfg.rows)] if cfg.split else [])
    wlmax = np.max(np.vstack([w[far(cfg, x)] for x in wls]), axis=0)
    wl_hi = lambda tt: float(np.interp(tt, t, wlmax))
    bit = lambda x: int(x > vdd / 2)
    # fused pairs: the sense part completes with the write part
    def makes_res(q):                                      # = macro21.schedule
        if q[0] == "OP2":
            return q[4] in ("logic", "add", "sub")
        if q[0] == "OPR":
            return q[3] in ("logic", "add", "sub")
        if q[0] == "READ":
            return not (len(q) > 3 and q[3] == "tag")
        return q[0] == "LOCAL" and q[1] == "RES"
    fused = {i for i in range(1, len(xp)) if cfg.fuse and xp[i][0] == "WB" and makes_res(xp[i - 1])}
    out, fails = [], []
    for i, ((s0, s1), p) in enumerate(zip(wins, xp)):
        end = (wins[i + 1][1] + 1 if (i + 1) in fused else s1 + 1) * cfg.tick
        g = gold[i + 1] if (i + 1) in fused else gold[i]      # fused pair: state after the combined command
        rec = {"i": i, "cmd": str(p), "t_end_ns": end * 1e9, "fused_with_next": (i + 1) in fused}
        for k in ("res", "car", "tag"):
            sv = [bit(S.at(t, w[f"v({k}{c})"], end)) for c in range(cfg.cols)]
            if sv != g[k]:
                fails.append({"i": i, "cmd": str(p), "field": k, "spice": sv, "gold": g[k]})
        for (r, c) in info["probe"]:
            if bit(S.at(t, w[f"v(q{r}_{c})"], end)) != g["mem"][(r, c)]:
                fails.append({"i": i, "cmd": str(p), "field": "mem", "row": r, "col": c, "gold": g["mem"][(r, c)]})
        rec["wl_far_max_at_end_V"] = wl_hi(end - 1e-12)
        if rec["wl_far_max_at_end_V"] > 0.1 * vdd:
            fails.append({"i": i, "cmd": str(p), "field": "wl_at_end", "V": rec["wl_far_max_at_end_V"]})
        if p[0] in ("WRITE", "WB"):
            mask = p[3] if p[0] == "WRITE" else p[2]
            prev_tag = gold[i - 1]["tag"] if i else [0] * cfg.cols
            dif = []
            for c in range(cfg.cols):
                en = prev_tag[c] if mask == "TAG" else (1 if mask is None else mask[c])
                if en:
                    dif.append(abs(S.at(t, w[f"v(q{p[1]}_{c})"], end) - S.at(t, w[f"v(qb{p[1]}_{c})"], end)))
            rec["written_min_abs_q_qb_V"] = min(dif) if dif else None
            if dif and min(dif) < 0.9 * vdd:
                fails.append({"i": i, "cmd": str(p), "field": "write_incomplete", "V": min(dif)})
        out.append(rec)
    # WL off before every SAE rise and every precharge start
    ev = {"sae": [], "pre": []}
    for n in sae_names(cfg):
        x = w[f"v({n})"]
        idx = np.nonzero((x[:-1] < vdd / 2) & (x[1:] >= vdd / 2))[0]
        ev["sae"] += [float(t[j]) for j in idx]
    x = w["v(pchb)"]                                       # column precharge, active low
    idx = np.nonzero((x[:-1] > vdd / 2) & (x[1:] <= vdd / 2))[0]
    ev["pre"] += [float(t[j]) for j in idx]
    wl_ev = {k: max([wl_hi(tt) for tt in v] or [0.0]) for k, v in ev.items()}
    for k, v in wl_ev.items():
        if v > 0.1 * vdd:
            fails.append({"field": f"wl_on_at_{k}", "V": v})
    return {"strict_failures": fails, "n_strict_fail": len(fails), "commands": out,
            "wl_far_max_at_sae_V": wl_ev["sae"], "wl_far_max_at_precharge_V": wl_ev["pre"]}


def wl_edges(w, info):
    """far-end WL 50 % edges per sense / write command relative to the enable source edges."""
    cfg = info["cfg"]
    t, vdd = w["time"], cfg.vdd
    res = []
    for (s0, s1), p in zip(info["wins"], info["xp"]):
        t0, t1 = s0 * cfg.tick, (s1 + 1) * cfg.tick
        for n in ("aen", "ben"):
            x = w[f"v(in_{n})"] if f"v(in_{n})" in w else None
            if x is None:
                continue
            on = S.cross(t, x, vdd / 2, True, after=t0)
            if on is None or on > t1:
                continue
            off = S.cross(t, x, vdd / 2, False, after=on)
            rows = [r for r in range(cfg.rows) for wl in ([f"wl{r}", f"wlr{r}"] if cfg.split else [f"wl{r}"])
                    if np.max(w[far(cfg, wl)][(t >= t0) & (t <= t1 + 1e-9)]) > vdd / 2 and wl.endswith(str(r))]
            for wl in ([f"wl{r}" for r in range(cfg.rows)] + ([f"wlr{r}" for r in range(cfg.rows)] if cfg.split else [])):
                y = w[far(cfg, wl)]
                m = (t >= t0) & (t <= t1 + 1.5e-9)
                if np.max(y[m]) < vdd / 2:
                    continue
                won = S.cross(t, y, vdd / 2, True, after=t0)
                woff = S.cross(t, y, vdd / 2, False, after=won) if won else None
                res.append({"cmd": str(p), "en": n, "wl": wl, "on_ps": (won - on) * 1e12 if won else None,
                            "off_ps": (woff - off) * 1e12 if (woff and off) else None})
            break
    return res


def run_one(arch, corner, tag=""):
    cfg = cfg_for(arch, corner)
    P, mem = program()
    j, info = M.job(cfg, P, mem, tag=f"v23_{arch}_{corner}")
    probes(cfg, j)
    w = S.run(**j)
    ev = M.evaluate(w, info)
    st = strict(w, info)
    res = {"doc": __doc__, "arch": arch, "corner": corner, "cfg": {k: v for k, v in vars(cfg).items()},
           "guard_mV": GUARD_mV[corner], "program": [str(p) for p in P],
           "windows_ticks": info["wins"],
           "harness_evaluate": {k: v for k, v in ev.items() if k != "commands"},
           "per_command": [{k: v for k, v in m.items() if k not in ("res_hold_slack_ps",)} for m in ev["commands"]],
           "strict": st, "wl_edges": wl_edges(w, info)}
    mg = [m.get("sense_margin_min_mV") for m in ev["commands"] if m.get("sense_margin_min_mV") is not None]
    res["sense_margin_min_mV"] = min(mg) if mg else None
    res["sense_margin_ok"] = bool(mg) and min(mg) >= GUARD_mV[corner]
    res["PASS"] = st["n_strict_fail"] == 0 and res["sense_margin_ok"] and ev["n_mismatch"] == 0
    json.dump(res, open(os.path.join(OUT, f"verify23_{arch}_{corner}{tag}.json"), "w"), indent=1, default=str)
    print(arch, corner, "PASS" if res["PASS"] else "FAIL", "strict fails", st["n_strict_fail"],
          "harness mism", ev["n_mismatch"], "margin", res["sense_margin_min_mV"], "guard", GUARD_mV[corner],
          "WL@SAE", round(st["wl_far_max_at_sae_V"], 3), "WL@PRE", round(st["wl_far_max_at_precharge_V"], 3),
          "disturb", round(ev["disturb_max_V"], 3), "setup", ev["res_setup_slack_min_ps"], flush=True)
    return res


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    if sys.argv[1] == "run":
        arch = os.environ.get("V23_ARCH", "i21")
        corners = sys.argv[2:] or ["ss", "tt", "ff"]
        with ThreadPoolExecutor(len(corners)) as ex:
            list(ex.map(lambda c: run_one(arch, c), corners))
