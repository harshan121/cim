"""Deterministic pre-Monte-Carlo co-optimization study (docs/v2_pre_mc_report.md).

  python3 premc.py e1        passive envelopes, screening PVT x compute WL/VDD ratio (SIM)
  python3 premc.py e1pos     source-row position and background data at the screening corners
  python3 premc.py e2        wordline schedules SIM / STAG / SEQ (both operand orders)
  python3 premc.py e7        single-row conventional reads (two-read digital baseline)
  python3 premc.py e1full    passive envelopes over all 45 PVT points at the shortlisted ratios
No Monte Carlo is run by this script (mismatch is never enabled).
Results: results/v2/premc/<stage>.json
"""
import json
import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import RESULTS                        # noqa: E402
import arraygen as G                              # noqa: E402
import envelope as E                              # noqa: E402

OUT = os.path.join(RESULTS, "premc")
SCREEN = [("tt", 1.2, 27), ("ss", 1.08, -40), ("ss", 1.08, 125), ("ff", 1.32, 125), ("ff", 1.32, -40),
          ("fs", 1.08, -40), ("sf", 1.08, -40), ("fs", 1.32, 125), ("sf", 1.32, 125)]
FULL = [(c, v, t) for c in ("tt", "ss", "ff", "fs", "sf") for v in (1.08, 1.2, 1.32) for t in (-40, 27, 125)]
RATIOS = [0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 1.00]


def opts(corner, vdd, temp, ratio, **kw):
    return G.Opts(corner=corner, vdd=vdd, temp=temp, vwl=round(ratio * vdd, 4), **kw)


def save(name, recs):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name + ".json")
    with open(p, "w") as f:
        json.dump(recs, f)
    print(p, len(recs))


def main(stage):
    if stage == "e1":
        pts = [(opts(c, v, t, r), {}) for c, v, t in SCREEN for r in RATIOS]
    elif stage == "e1pos":
        pts = []
        for c, v, t in SCREEN[:5]:
            for r in (0.80, 0.90):
                for ra, rb in ((0, 1), (14, 15), (0, 15), (15, 0)):
                    pts.append((opts(c, v, t, r), {"ra": ra, "rb": rb}))
                for bg in ("0", "1"):
                    pts.append((opts(c, v, t, r), {"background": bg}))
    elif stage == "e2":
        pts = []
        for c, v, t in SCREEN[:5]:
            for r in (0.80, 0.90, 1.00):
                o = opts(c, v, t, r)
                for w in (8, 12, 16):                       # pulse width, ticks (50 ps)
                    pts.append((o, {"sched": dict(kind="SIM", w=w)}))
                    pts.append((o, {"sched": dict(kind="STAG", w=w, delay=w // 2)}))
                    for order in ("ab", "ba"):
                        pts.append((o, {"sched": dict(kind="SEQ", w=w, delay=w + 1, order=order)}))
    elif stage == "e7":
        pts = [(opts(c, v, t, r), {"sched": dict(kind="ONE", w=40)}) for c, v, t in SCREEN
               for r in (0.80, 0.90, 1.00)]
    elif stage == "e1full":
        ratios = [float(x) for x in os.environ.get("PREMC_RATIOS", "0.80,0.85,0.90").split(",")]
        pts = [(opts(c, v, t, r), {}) for c, v, t in FULL for r in ratios]
    else:
        raise SystemExit(__doc__)
    os.makedirs(OUT, exist_ok=True)
    save(stage, E.run(pts, chunk=16, partial=os.path.join(OUT, f"partial_{stage}.json")))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
