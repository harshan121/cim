"""Row-width loading of the selected architecture-I macro (transistor-level measured with
estimated loads; deterministic, no Monte Carlo).

The validated 16 x 4 macro loads each wordline with 64 columns (4 explicit + 60 virtual) but
its shared control lines (SAE, precharge, latch strobes, function selects, write controls, pair)
with only the 4 explicit column units. This study keeps the circuit and its buffers unchanged
and adds the load of non-instantiated columns:
  wordline     virtual_cols = C - 4 (lumped RC + gate load, as in the validated macro)
  control      per extra column, a lumped capacitor on each buffered control net equal to the
               gate width that one column unit hangs on that net x 1.3 fF/um (the measured
               access-gate load of parasitics.json: 0.39 fF / 2 x 0.15 um) + 0.36 fF of wire
               (2.4 um column pitch x 0.15 fF/um, parasitics.json)  -- an ESTIMATE
The 4 explicit columns sit at the driver end of every line, so far-end column timing is not
seen here (splitwl_scale.py covers the far-end wordline).

Program: the 36-command worst-case full-adder sequence of the 45-PVT runs (fa_worst).

  python3 width_macro.py -> results/v2/audit/width_macro.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from common import S, RESULTS, run_eval          # noqa: E402
import arraygen as G                              # noqa: E402
import macro_tb as M                              # noqa: E402
import premc_validate as P                        # noqa: E402
import fa_transitions as FT                       # noqa: E402

OUT = os.path.join(RESULTS, "audit")
CG = 1.3e-15            # F per um of gate width (parasitics.json wordline gate load)
CW = 2.4 * 0.15e-15     # wire per column per control line
# gate width (um) one column_unit_v2r hangs on each buffered control net
GATE_UM = {"sae": 6.4, "pchb": 1.5, "ck_res": 2.7, "ck_car": 2.7, "ck_tag": 2.7, "clr": 1.5,
           "we": 1.2, "wsrc": 1.8, "mtag": 1.8, "pair": 2.4,
           **{s: 1.2 for s in G.SELECTS}}
CONFIGS = [("base_wl64_ctl4", 64, 4), ("wl128_ctl4", 128, 4), ("wl256_ctl4", 256, 4),
           ("wl16_ctl16", 16, 16), ("wl64_ctl64", 64, 64), ("wl128_ctl128", 128, 128)]


def opts(c, v, t, wl_cols):
    return G.Opts(corner=c, vdd=v, temp=t, vwl=v, vref=round(0.70 * v, 4), t_dev=26, t_sa=28, wl_wp=3.0,
                  wl_wn=1.5, split_wl=True, col_variant="r", virtual_cols=wl_cols - 4)


def build(label, wl_cols, ctl_cols, c, v, t):
    o = opts(c, v, t, wl_cols)
    j, info = M.job(FT.worst(4)[0], 16, 4, o, tag="wmac")
    extra = ctl_cols - 4
    if extra:
        j = dict(j)
        j["body"] += "\n" + "\n".join(f"Cxl_{n} {n} 0 {extra * (w * CG + CW):.4e}" for n, w in GATE_UM.items())
    j["vectors"] = list(j["vectors"]) + ["v(in_sae)", "v(in_ck_res)"]
    meta = {"config": label, "wl_cols": wl_cols, "ctl_cols": ctl_cols, "corner": c, "vdd": v, "temp": t,
            "ctl_cap_added_fF": {n: round(extra * (w * CG + CW) * 1e15, 1) for n, w in GATE_UM.items()}}
    return j, info, meta


def slew(t, x, vdd, after):
    a = S.cross(t, x, 0.2 * vdd, True, after=after)
    b = S.cross(t, x, 0.8 * vdd, True, after=after)
    return (b - a) * 1e12 if a is not None and b is not None else None


def reduce(w, info, meta):
    o = info["o"]
    t = w["time"]
    try:
        ev = M.evaluate(w, info)
        s = P.summarize_any(ev, info)
        mt = ev["metrics"]
        err = None
    except Exception as e:                       # e.g. SAE never reaching VDD/2 inside a command window
        ev = M.evaluate(w, info, with_metrics=False)
        s = {"mismatches": len(ev["mismatches"]), "functional_pass": int(not ev["mismatches"]),
             "electrical_pass_149": 0}
        mt = []
        err = f"metrics failed: {type(e).__name__}: {e}"
    twl = [x["t_wl_to_sae_ps"] for x in mt if x.get("t_wl_to_sae_ps") is not None]
    sad = [x.get("sa_delay_max_ps") for x in mt if x.get("sa_delay_max_ps") is not None]
    # buffer delay / slew of SAE and ck_res at the first sense command
    cw = next(x for x in M.command_windows(info) if x["sae_on"] is not None)
    sae_peak = float(max(w["v(sae)"]))
    t0 = cw["sae_on"] * o.tick - 0.1e-9
    d_in = S.cross(t, w["v(in_sae)"], o.vdd / 2, True, after=t0)
    d_out = S.cross(t, w["v(sae)"], o.vdd / 2, True, after=t0)
    c_in = S.cross(t, w["v(in_ck_res)"], o.vdd / 2, True, after=t0)
    c_out = S.cross(t, w["v(ck_res)"], o.vdd / 2, True, after=t0)
    keep = ("mismatches", "sa_unresolved", "guard_low_min_mV", "guard_high_min_mV", "guard_high_eval_min_mV",
            "disturb_max_V", "res_setup_slack_min_ps", "res_hold_slack_min_ps", "car_setup_slack_min_ps",
            "tag_setup_slack_min_ps", "ff_hold_slack_min_ps", "sa_delay_max_ps", "first_causal", "per_op",
            "functional_pass", "electrical_pass_149")
    return {**meta, **{k: s.get(k) for k in keep}, "evaluation_error": err, "sae_peak_V": sae_peak,
            "t_wl_to_sae_min_ps": min(twl) if twl else None, "t_wl_to_sae_max_ps": max(twl) if twl else None,
            "sae_buffer_delay_ps": (d_out - d_in) * 1e12 if d_in and d_out else None,
            "sae_slew_20_80_ps": slew(t, w["v(sae)"], o.vdd, t0),
            "ck_res_buffer_delay_ps": (c_out - c_in) * 1e12 if c_in and c_out else None,
            "ck_res_slew_20_80_ps": slew(t, w["v(ck_res)"], o.vdd, t0)}


def main():
    pts = [build(lb, wc, cc, "ss", 1.08, -40) for lb, wc, cc in CONFIGS]
    pts += [build(lb, wc, cc, "tt", 1.2, 27) for lb, wc, cc in CONFIGS if lb in ("base_wl64_ctl4", "wl128_ctl128")]
    if len(sys.argv) > 1 and sys.argv[1] == "smoke":
        pts = pts[:1]
    res = run_eval([p[0] for p in pts], lambda i, w: reduce(w, pts[i][1], pts[i][2]), chunk=3,
                   partial=os.path.join(OUT, "partial_width_macro.json"))
    with open(os.path.join(OUT, "width_macro.json" if len(pts) > 1 else "width_macro_smoke.json"), "w") as f:
        json.dump(res, f, indent=1, default=float)
    for r in res:
        print({k: (round(v, 1) if isinstance(v, float) else v) for k, v in r.items() if k != "ctl_cap_added_fF"})


if __name__ == "__main__":
    main()
