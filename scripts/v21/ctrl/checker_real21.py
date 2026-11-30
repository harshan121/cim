"""Gate A, part 2: apply checker21 to the stored I+ 16 x 64 SS -40 C array waveforms (no simulation) and
compare with the manually reconstructed command 12 (docs/research/control_distribution_scaling.md, A4).

  python3 scripts/v21/ctrl/checker_real21.py [evidence_dir] [out.json]   -> results/v2.1/ctrl/checker_real21.json (default)
  Columns of every group whose clock was saved are checked (groups 0 and 3 in the original PARTIAL run).

Coverage: RES and CAR of the columns of groups 0 and 3 (the only groups whose clocks were saved).
D of RES = r (saved). D of CAR = OR(cout, cset); cout is saved, cset is not: for LOCAL CAR <- 1 the D is taken as
constant 1 (cset forces it), elsewhere D = cout. TAG leaves were not saved: TAG is not checked.
"""
import json
import os
import sys
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import macro21 as M          # noqa: E402
import scale21               # noqa: E402
import checker21 as K        # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))


class _Wave:
    """Accept both stored naming styles: 'v(x.y)' (recovered raw) and 'v_x_y' (save-only runs)."""
    def __init__(self, z):
        self.z, self.files = z, set(z.files)

    def key(self, k):
        if k in self.files:
            return k
        alt = k.replace("v(", "v_").replace(")", "").replace(".", "_")
        return alt if alt in self.files else None

    def __contains__(self, k):
        return self.key(k) is not None

    def __getitem__(self, k):
        kk = self.key(k)
        if kk is None:
            raise KeyError(k)
        return self.z[kk]


def launches(cfg, ticks, wins, net):
    out = []
    for k in range(1, len(ticks)):
        if ticks[k][net] and not ticks[k - 1][net]:
            i = next(i for i, (s0, s1) in enumerate(wins) if s0 <= k <= s1)
            out.append((i, max(k * cfg.tick, 2 * cfg.edge) + cfg.edge / 2))
    return out


def main():
    ev = sys.argv[1] if len(sys.argv) > 1 else "scale_i21fb_16x64_ss_1.08_-40_rs_PARTIAL"
    dst = sys.argv[2] if len(sys.argv) > 2 else "checker_real21.json"
    z = _Wave(np.load(os.path.join(REPO, "results/v2.1/evidence", ev, "waveforms.npz")))
    t = z["time"]
    cfg = M.Cfg(arch="i21fb", rows=16, cols=64, corner="ss", vdd=1.08, temp=-40, t_sa=28, t_dev=26, t_lset=10,
                wl_driver="inv2", group=16, gbuf_wn=2.4, lbuf_wn=2.4, read_single=True)
    vdd = cfg.vdd
    prog = scale21.program("i21fb", 16, 64)
    j, info = M.job(cfg, prog, M.random_mem(16, 64, seed=7))
    ticks, wins, xp = info["ticks"], info["wins"], info["xp"]
    gold = M.golden(cfg, xp, info["ic_mem"], info["ic_latch"])
    t_su, t_h = M.latch_req(cfg)
    out, summary = [], Counter()
    for reg, net in (("res", "ck_res"), ("car", "ck_car")):
        L = launches(cfg, ticks, wins, net)
        for n, (i, tl) in enumerate(L):
            nxt = L[n + 1][1] if n + 1 < len(L) else None
            prev = gold[i - 1][reg] if i else [0] * 64
            new = gold[i][reg]
            cats = Counter()
            rows = []
            groups = [g for g in range(4) if f"v(ck_{reg}_g{g})" in z] or [0, 3]
            for c in [c for c in range(64) if c // 16 in groups]:
                ck = z[f"v(ck_{reg}_g{c // 16})"] if reg == "res" else z[f"v(ck_car_g{c // 16})"]
                if reg == "res":
                    d = z[f"v(r{c})"]
                elif xp[i][0] == "LOCAL" and xp[i][2] == 1:
                    d = np.full_like(t, vdd)
                else:
                    d = z[f"v(xu{c}.cout)"]
                r = K.check_capture(t, ck, d, z[f"v({reg}{c})"], tl, (wins[i][1] + 1) * cfg.tick, prev[c], new[c],
                                    t_su, t_h, vdd, next_launch=nxt)
                cats[r["category"] + ("+glitch" if r.get("glitch") else "")] += 1
                rows.append({"col": c, **{k: (float(v) if isinstance(v, (float, np.floating)) else v)
                                          for k, v in r.items()}})
            summary.update(cats)
            sw = [x for x in rows if x["prev"] != x["new"] and x.get("settle")]
            out.append({"cmd": i, "op": str(xp[i]), "reg": reg, "categories": dict(cats),
                        "latest_settle_after_window_ps": (max(x["settle"] for x in sw) - (wins[i][1] + 1) * cfg.tick) * 1e12
                        if sw else None,
                        "min_setup_slack_ps": min(x["setup_slack"] for x in rows if "setup_slack" in x) * 1e12,
                        "min_hold_slack_ps": min(x["hold_slack"] for x in rows if "hold_slack" in x) * 1e12,
                        "rows": rows})
    json.dump({"summary": dict(summary), "events": out}, open(os.path.join(REPO, "results/v2.1/ctrl", dst), "w"),
              indent=1, default=float)
    print("overall:", dict(summary))
    for e in out:
        print(f"  {e['cmd']:2d} {e['op']:34s} {e['reg']}: {e['categories']}  settle-after-end "
              f"{e['latest_settle_after_window_ps'] if e['latest_settle_after_window_ps'] is None else round(e['latest_settle_after_window_ps'])} ps"
              f"  setup {e['min_setup_slack_ps']:.0f}  hold {e['min_hold_slack_ps']:.0f}")


if __name__ == "__main__":
    main()
