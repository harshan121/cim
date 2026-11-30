"""Row scaling: single-ended split-WL (I+) vs differential same-row (B2-like) development, one column.

  python3 scripts/v21/ctrl/rows21.py          -> results/v2.1/ctrl/rows21.json

Hypothesis: differential sensing (B2) reaches the 149 mV guard >= 2x faster than single-ended sensing against
Vref (I+), so B2 supports >= 2x the rows per column unit in the same development window.
Decision: t149 vs the measured SS development window (1.10 ns from the driver input, V2 audit).

Method: scripts/v2/splitcol.py job() / reduce() (unchanged; one column of N explicit sram6t_split cells, the
V2 column unit as load, 64-column distributed wordlines, dual-level drivers at VDD).
  single-ended (I+): stored V2 run results/v2/premc/split_rows.json, criterion re-applied here and checked
      against results/v2/premc/split_rows_summary.json (validation gate; no re-simulation)
  differential: same-row access (both wordlines of one row = an ordinary 6T differential read), new runs;
      criterion: |BL - BLB| >= 149 mV with the correct sign, held to the end of the 3 ns window; worst over
      data value and near / far row.
Approximation for B2: its single wordline carries both access gates; here each access gate has its own
wordline driver (same per-gate timing, half the gate load per driver). Wordline-driven, not bitline-limited
for N >= 64 (V2 data), so the effect on t149 is small; stated, not quantified.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts", "v2"))
import splitcol as SC        # noqa: E402
import arraygen as G         # noqa: E402
from common import S         # noqa: E402

NS = (16, 32, 64, 128, 256, 512)
GUARD = 0.149


def held_from(t, ok):
    """first time from which ok holds to the end."""
    if not ok[-1]:
        return None
    k = len(ok) - 1
    while k > 0 and ok[k - 1]:
        k -= 1
    return float(t[k])


def t149_single(r):
    vref = round(0.70 * r["vdd"], 4)
    t = np.array(r["t_ns"])
    ok = np.ones_like(t, dtype=bool)
    if r["L"] is not None:
        ok &= np.array(r["L"]) <= vref - GUARD
    if r["H"] is not None:
        ok &= np.array(r["H"]) >= vref + GUARD
    return held_from(t, ok)


def t149_diff(r):
    t = np.array(r["t_ns"])
    bl, blb = np.array(r["bl"]), np.array(r["blb"])
    a = r["a"]                    # same row: BL follows a, BLB follows not a
    d = (bl - blb) if a == 1 else (blb - bl)
    return held_from(t, d >= GUARD)


def main():
    out = {"single_ended_from_V2_run": {}, "differential": {}, "gate": {}}
    v2 = json.load(open(os.path.join(REPO, "results/v2/premc/split_rows.json")))
    summ = json.load(open(os.path.join(REPO, "results/v2/premc/split_rows_summary.json")))
    for c in ("tt", "ss"):
        for n in NS:
            ts = [t149_single(r) for r in v2 if r["n"] == n and r["corner"] == c]
            worst = None if any(x is None for x in ts) else round(max(ts), 2)
            out["single_ended_from_V2_run"][f"{c}_{n}"] = worst
            ref = summ.get(str(n), {}).get(f"t149_{c}_ns")
            out["gate"][f"{c}_{n}"] = {"recomputed": worst, "stored": ref, "match": worst == ref}
    gate_ok = all(g["match"] for g in out["gate"].values())
    print("validation gate (single-ended recomputation == stored V2 summary):", gate_ok)
    for k, g in out["gate"].items():
        print("  ", k, g)
    if not gate_ok:
        json.dump(out, open(os.path.join(REPO, "results/v2.1/ctrl/rows21.json"), "w"), indent=1)
        sys.exit("gate failed: criterion implementation differs from V2; differential runs not started")
    for c, vdd, temp in (("ss", 1.08, -40), ("tt", 1.2, 27)):
        o = G.Opts(corner=c, vdd=vdd, temp=temp, vwl=vdd, vref=round(0.70 * vdd, 4))
        for n in NS:
            ts, dist = [], []
            for va in (0, 1):
                for row in (0, n - 1):
                    j, info = SC.job(n, va, va, row, row, o, t_wl=3.0e-9, inv=False, tag="rows21")
                    r = SC.reduce(S.run(**j), info)
                    ts.append(t149_diff(r))
                    dist.append(max(r["disturb"]))
            worst = None if any(x is None for x in ts) else round(max(ts), 3)
            out["differential"][f"{c}_{n}"] = {"t149_ns": worst, "disturb_max_V": round(max(dist), 3)}
            print(f"diff {c} n={n}: t149 {worst} ns (single-ended {out['single_ended_from_V2_run'][f'{c}_{n}']} ns),"
                  f" disturb {max(dist):.3f} V", flush=True)
            json.dump(out, open(os.path.join(REPO, "results/v2.1/ctrl/rows21.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
