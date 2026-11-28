"""Bounded comparison of stabilization techniques on the same 16 x 4 macro.

  baseline     simultaneous two-row activation with an underdriven wordline (VWL)
  sequential   consecutive short activation: WL_A alone, then WL_B alone, inside the
               same development window (the discharge of the first row is retained on
               the floating bitline and the second row can only discharge it further)
  sequential+  the same with each pulse as long as the baseline window (twice the
               development time)
Everything else is identical: technology models, cell sizes, bitline / wordline RC,
virtual loads, operand patterns, power-up pattern, environment, sense amplifiers,
Vref, and the RTL-generated control trace (only the wordline enables of the compute
command are edited). Short-pulse bitline boosting is not evaluated: the baseline
meets the V2 margin and disturbance requirements (docs/v2_architecture.md).
"""
import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, LEVEL, run_many, save, load     # noqa: E402
import arraygen as G                                   # noqa: E402
import char_v2 as C                                    # noqa: E402
import macro_tb as M                                   # noqa: E402


def expand(ev, n):
    """Change events -> per-tick pin states (ticks 0..n-1)."""
    st, cur, k = [], dict(ev[0][1]), 0
    evd = dict(ev)
    for t in range(n):
        if t in evd:
            cur = dict(evd[t])
        st.append(cur)
    return st


def compress(st):
    out, last = [], None
    for t, d in enumerate(st):
        if d != last:
            out.append((t, d))
            last = d
    return out


def sequential_trace(tr, cmd, double=False):
    """Edit the two-row activation of command `cmd`: WL_A alone, then WL_B alone.

    double=False: each row gets half of the development window (same latency).
    double=True:  each row gets the full window (development time doubled; later
                  events and completion ticks shift by one window).
    """
    n = tr["done"][-1][0] + 12
    st = expand(tr["ctl"], n)
    lo = tr["done"][cmd - 1][0] if cmd else 0
    both = [t for t in range(lo, tr["done"][cmd][0] + 1) if st[t]["wl_a_en"] and st[t]["wl_b_en"]]
    t0, t1 = both[0], both[-1] + 1
    w = t1 - t0
    a_only = dict(st[t0], wl_b_en=0)
    b_only = dict(st[t0], wl_a_en=0)
    if double:
        seg, shift = [a_only] * w + [b_only] * w, w
    else:
        seg, shift = [a_only] * (w // 2) + [b_only] * (w - w // 2), 0
    st = st[:t0] + seg + st[t1:]
    done = [(t + shift if t >= t0 else t, i) for t, i in tr["done"]]
    return dict(tr, ctl=compress(st), done=done)


def run(o, mode, ra=0, rb=15):
    prog = C.program(ra, rb)
    ic = C.pattern_ic(C.ROWS, C.COLS, "q0", ra, rb)
    tr = M.rtl_trace(prog, C.ROWS, C.COLS, o, tag="alt")
    if mode == "sequential":
        tr = sequential_trace(tr, 2)
    elif mode == "sequential+":
        tr = sequential_trace(tr, 2, double=True)
    stim = M.stimulus(tr["ctl"], C.ROWS, C.COLS, o)
    body = G.build(C.ROWS, C.COLS, o, stim, ic) + "\n.options interp"
    t_end = (tr["done"][-1][0] + 10) * o.tick
    info = {"trace": tr, "ic_mem": ic, "program": prog, "rows": C.ROWS, "cols": C.COLS, "o": o}
    j = dict(body=body, analysis=f"tran 1e-11 {t_end}", vectors=M.vectors(C.ROWS, C.COLS), tag="alt" + mode[:3],
             corner=o.corner, temp=o.temp, libs=G.V2_LIBS)
    return j, info


def main():
    try:
        op = load("operating_point_v2.json")["opts"]
    except FileNotFoundError:
        op = {}
    base = G.Opts(**{"dvref": 0.30, **op})
    vwls = [1.0, 1.1, 1.2] if LEVEL != "quick" else [base.vwl]
    pts = [(replace(base, vwl=v), m) for v in vwls for m in ("baseline", "sequential", "sequential+")]
    jobs = [run(o, m) for o, m in pts]
    res = run_many([j for j, _ in jobs])
    out = {"level": LEVEL, "base_opts": {k: v for k, v in vars(base).items()}, "points": []}
    for (o, m), (j, info), w in zip(pts, jobs, res):
        ev = M.evaluate(w, info)
        s = C.summarize(ev, info)
        comp = ev["metrics"][2]
        out["points"].append({"vwl": o.vwl, "mode": m, **{k: s[k] for k in (
            "functional", "failures", "guard_high_mV", "guard_low_mV", "disturb_2row_V", "v_bl", "v_blb")},
            "compute_time_ns": comp["time_ns"], "compute_energy_fJ": comp["energy_fJ"]["total"],
            "t_wl_to_sae_ps": comp.get("t_wl_to_sae_ps"),
            "extra_periphery": {"baseline": "none (dual-port row select already needed for 2-row ops)",
                                "sequential": "per-port wordline timing (one more control phase); no new devices",
                                "sequential+": "as sequential, plus a second development phase"}[m]})
        p = out["points"][-1]
        print(m, o.vwl, p["functional"], p["failures"], round(p["guard_low_mV"] or 0), round(p["guard_high_mV"] or 0),
              round(p["disturb_2row_V"], 3), round(p["compute_time_ns"], 2), round(p["compute_energy_fJ"], 1))
    save("alt_compare.json", out)


if __name__ == "__main__":
    main()
