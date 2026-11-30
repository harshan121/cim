"""Architecture-independent completion extraction from a stored full-array run (no simulation).

  python3 scripts/v21/ctrl/completion21.py <evidence_dir> [...]  -> results/v2.1/ctrl/completion21_<evidence_dir>.json

Uses only register OUTPUTS (res<c>, car<c>, tag<c>: saved for every column in every scale21 / contract21 run), so it
applies to I+ and B2 alike. For every command i and register X whose golden value changes in some column:
  latest valid time = the last entry into the final 10 / 90 % VDD band of X, over all switching columns, searched
  from the command start to the next strobe launch of X + 0.15 ns (shorter than any clock-tree delay, so a later
  capture of X cannot be confused with this one), or to the end of the next command if X is not strobed again.
Reported relative to the command's own window end (positive = valid after the window: the completion overrun).
Correctness of the captured values is NOT judged here (M.evaluate / checker21 do that); a column whose final value
differs from the golden value is listed as 'not_settled_to_gold'.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import macro21 as M          # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
STROBE = {"res": "ck_res", "car": "ck_car", "tag": "ck_tag"}


def get(z, k):
    for kk in (k, k.replace("v(", "v_").replace(")", "").replace(".", "_")):
        if kk in z.files:
            return z[kk]
    return None


def main():
    for ev in sys.argv[1:]:
        d = os.path.join(REPO, "results", "v2.1", "evidence", ev)
        meta = json.load(open(os.path.join(d, "meta.json")))
        cf = meta.get("cfg") or meta.get("meta", {}).get("cfg")
        cfg = M.Cfg(**{k: v for k, v in cf.items() if k in M.Cfg.__dataclass_fields__})
        prog = [eval(p) for p in (meta.get("program") or meta.get("meta", {}).get("program"))]
        ticks, wins, xp = M.schedule(cfg, prog)
        z = np.load(os.path.join(d, "waveforms.npz"))
        t = z["time"]
        vdd, tk, C = cfg.vdd, cfg.tick, cfg.cols
        mem = M.random_mem(cfg.rows, C, seed=7)
        gold = M.golden(cfg, xp, mem, None)
        strobe_cmds = {r: {next(i for i, (a, b) in enumerate(wins) if a <= k <= b)
                           for k in range(1, len(ticks)) if ticks[k].get(n) and not ticks[k - 1].get(n)}
                       for r, n in STROBE.items()}
        launches = {r: [k for k in range(1, len(ticks)) if ticks[k].get(n) and not ticks[k - 1].get(n)]
                    for r, n in STROBE.items()}
        out = []
        for i, p in enumerate(xp):
            we = (wins[i][1] + 1) * tk
            for reg in ("res", "car", "tag"):
                if i not in strobe_cmds[reg]:
                    continue
                prev = gold[i - 1][reg] if i else [0] * C
                new = gold[i][reg]
                cols = [c for c in range(C) if prev[c] != new[c]]
                if not cols:
                    out.append({"i": i, "cmd": str(p), "reg": reg, "switching": 0})
                    continue
                t0 = wins[i][0] * tk
                # search until the NEXT strobe launch of this register (+ 0.15 ns, less than any tree delay), or the
                # end of the next command if the register is not strobed again before then
                nxt = [k * tk for k in launches[reg] if k * tk > (wins[i][1] + 1) * tk - 2 * tk and k > wins[i][1]]
                t1 = (nxt[0] + 0.15e-9) if nxt else ((wins[i + 1][1] + 1) * tk if i + 1 < len(wins) else t[-1])
                m = (t >= t0) & (t <= t1)
                tt = t[m]
                lat, bad = -np.inf, []
                for c in cols:
                    v = get(z, f"v({reg}{c})")
                    if v is None:
                        continue
                    v = v[m]
                    fin = int(v[-1] > vdd / 2)
                    if fin != new[c]:
                        bad.append(c)
                        continue
                    inb = (v > 0.9 * vdd) if fin else (v < 0.1 * vdd)
                    k = len(inb) - 1
                    while k > 0 and inb[k - 1]:
                        k -= 1
                    lat = max(lat, tt[k])
                out.append({"i": i, "cmd": str(p), "reg": reg, "switching": len(cols),
                            "window_ticks": wins[i][1] - wins[i][0] + 1,
                            "valid_after_window_end_ps": (lat - we) * 1e12 if np.isfinite(lat) else None,
                            "not_settled_to_gold": bad})
        res = {"evidence": ev, "arch": cfg.arch, "pvt": [cfg.corner, cfg.vdd, cfg.temp], "commands": out}
        json.dump(res, open(os.path.join(REPO, "results", "v2.1", "ctrl", f"completion21_{ev}.json"), "w"), indent=1, default=float)
        print(ev)
        for o in out:
            if o["switching"]:
                print(f"  {o['i']:2d} {o['cmd']:36s} {o['reg']} n={o['switching']:2d} win {o['window_ticks']:3d}t "
                      f"valid {o['valid_after_window_end_ps'] if o['valid_after_window_end_ps'] is None else round(o['valid_after_window_end_ps'])} ps"
                      + (f"  NOT GOLD {o['not_settled_to_gold']}" if o["not_settled_to_gold"] else ""))


if __name__ == "__main__":
    main()
