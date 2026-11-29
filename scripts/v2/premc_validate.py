"""Full-transient deterministic validation of a candidate operating policy (no Monte Carlo).

Every run is the three-level chain (Python program -> RTL controller trace -> SG13G2 macro,
every cell / RES / CAR / TAG compared with the Python model after every command).

  python3 premc_validate.py char45  [tag]   characterization program at all 45 PVT points
  python3 premc_validate.py prim9   [tag]   primitive + kernel programs at the 9 screening points
  python3 premc_validate.py perturb [tag]   deterministic perturbations at the worst corners
  python3 premc_validate.py e6      [tag]   E6: source wordline deactivated before sensing
Policy from the environment (defaults = candidate B of docs/v2_design_decisions.md):
  PREMC_WL_RATIO   compute / read wordline level as a fraction of VDD   (0.75)
  PREMC_VREF_RATIO reference as a fraction of VDD                        (0.70)
  PREMC_TDEV       wordline-enable -> SAE, controller ticks of 50 ps      (40)
  PREMC_WL_WP      wordline driver PMOS width, um                         (3.0)
  PREMC_TSA        SAE -> capture strobe (t_sa), controller ticks              (Opts default 26)
  PREMC_COLVAR     split-WL column unit variant: s | d | r                    (s)
  PREMC_SPLIT      1 = architecture I (split-wordline array, column_unit_v2s)  (0)
Acceptance (functional and provisional electrical) per docs/v2_pre_mc_report.md.
"""
import json
import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import RESULTS, run_eval               # noqa: E402
import arraygen as G                                # noqa: E402
import macro_tb as M                                # noqa: E402
import char_v2 as C                                 # noqa: E402
import array_tests as A                             # noqa: E402
import premc as P                                   # noqa: E402

OUT = os.path.join(RESULTS, "premc")
WLR = float(os.environ.get("PREMC_WL_RATIO", "0.75"))
VRR = float(os.environ.get("PREMC_VREF_RATIO", "0.70"))
TDEV = int(os.environ.get("PREMC_TDEV", "40"))
WLWP = float(os.environ.get("PREMC_WL_WP", "3.0"))
TSA = int(os.environ["PREMC_TSA"]) if os.environ.get("PREMC_TSA") else None
GUARD = 149.0
D_LIM = 0.30


def opts(corner, vdd, temp, **kw):
    base = dict(corner=corner, vdd=vdd, temp=temp, vwl=round(WLR * vdd, 4), vref=round(VRR * vdd, 4),
                t_dev=TDEV, wl_wp=WLWP, wl_wn=WLWP / 2)
    if TSA is not None:
        base["t_sa"] = TSA
    if os.environ.get("PREMC_COLVAR"):
        base["col_variant"] = os.environ["PREMC_COLVAR"]
    if os.environ.get("PREMC_SPLIT") == "1":
        base["split_wl"] = True
    base.update(kw)
    return G.Opts(**base)


def per_op(mt, prog):
    """Mean latency (ns) and energy (fJ, all rails) per instruction kind for this run."""
    acc = {}
    for x, ins in zip(mt, prog):
        k = ins.op + ("_2row" if len(x.get("rows", [])) == 2 else "")
        a = acc.setdefault(k, [0, 0.0, 0.0, {}])
        a[0] += 1
        a[1] += x["time_ns"]
        a[2] += x["energy_fJ"]["total"]
        for rail, e in x["energy_fJ"].items():
            if rail != "total":
                a[3][rail] = a[3].get(rail, 0.0) + e
    return {k: {"n": n, "time_ns": t / n, "energy_fJ": e / n, "rails_fJ": {r: v / n for r, v in rl.items()}}
            for k, (n, t, e, rl) in acc.items()}


def summarize_any(ev, info):
    mt = ev["metrics"]
    cat = C.classify(ev, info)
    unres = sum(x.get("sa_unresolved", 0) for x in mt)
    sense = [x for x in mt if x.get("guard_low_mV") is not None or x.get("guard_high_mV") is not None]
    gl = [x["guard_low_mV"] for x in sense if x.get("guard_low_mV") is not None]
    gh = [x["guard_high_mV"] for x in sense if x.get("guard_high_mV") is not None]
    two = [x for x in mt if len(x.get("rows", [])) == 2]
    slack = [x["latch_setup_slack_ps"] for x in mt if x.get("latch_setup_slack_ps") is not None]
    half = [x["half_select_disturb_V"] for x in mt if x.get("masked_off_columns")]
    s = {
        "commands": len(info["program"]), "mismatches": len(ev["mismatches"]), "failures": cat,
        "sa_unresolved": unres,
        "guard_low_min_mV": min(gl) if gl else None, "guard_high_min_mV": min(gh) if gh else None,
        "guard_high_eval_min_mV": min((x["guard_high_min_during_eval_mV"] for x in sense
                                       if x.get("guard_high_min_during_eval_mV") is not None), default=None),
        "disturb_max_V": max((x.get("disturb_max_V", 0) for x in mt), default=0.0),
        "disturb_2row_max_V": max((x.get("disturb_max_V", 0) for x in two), default=None),
        "half_select_max_V": max(half) if half else None,
        "setup_slack_min_ps": min(slack) if slack else None,
        "sa_delay_max_ps": max((x.get("sa_delay_max_ps") or 0 for x in sense), default=None),
        "min_cell_split_V": ev["min_cell_split_V"],
        "compute_time_ns": two[0]["time_ns"] if two else None,
        "compute_energy_fJ": two[0]["energy_fJ"]["total"] if two else None,
        "per_op": per_op(mt, info["program"]),
    }
    # setup / hold slack at the destination flip-flop pins (includes the flip-flop's own setup
    # and hold requirement from latch_timing.json); per latch, minimum over columns and commands
    for n in ("res", "car", "tag"):
        for q in ("setup", "hold"):
            v = [min(y for y in x[f"{n}_{q}_slack_ps"] if y is not None) for x in mt
                 if x.get(f"{n}_{q}_slack_ps") and any(y is not None for y in x[f"{n}_{q}_slack_ps"])]
            s[f"{n}_{q}_slack_min_ps"] = min(v) if v else None
    s["ff_setup_slack_min_ps"] = min((s[f"{n}_setup_slack_min_ps"] for n in ("res", "car", "tag")
                                      if s[f"{n}_setup_slack_min_ps"] is not None), default=None)
    s["ff_hold_slack_min_ps"] = min((s[f"{n}_hold_slack_min_ps"] for n in ("res", "car", "tag")
                                     if s[f"{n}_hold_slack_min_ps"] is not None), default=None)
    # the five tightest capture events (any latch, any column) with their path timing
    worst = []
    for x in mt:
        for n in ("res", "car", "tag"):
            for c, v in enumerate(x.get(f"{n}_setup_slack_ps") or []):
                e = {"slack_ps": round(float(v), 1), "latch": n, "i": x["i"], "instr": x["instr"], "col": c}
                if x.get("path_ps"):
                    e["path_ps"] = x["path_ps"][c]
                worst.append(e)
    s["worst_setup"] = sorted(worst, key=lambda e: e["slack_ps"])[:5]
    cz = ev.get("causal")
    if cz:
        s["causal_bits"] = cz["causal_bits"]
        s["first_causal"] = cz["first_causal"]
        s["causal_commands"] = cz["causal_commands"]
        s["propagated_mismatch_commands"] = len(cz["propagated_mismatch_commands"])
    s["functional_pass"] = int(s["mismatches"] == 0 and unres == 0)
    s["electrical_pass_149"] = int(s["functional_pass"] and (s["guard_low_min_mV"] or -1) >= GUARD
                                   and (s["guard_high_min_mV"] or -1) >= GUARD and s["disturb_max_V"] <= D_LIM
                                   and (s["setup_slack_min_ps"] or -1) > 0
                                   and (s["ff_setup_slack_min_ps"] is None or s["ff_setup_slack_min_ps"] > 0)
                                   and (s["ff_hold_slack_min_ps"] is None or s["ff_hold_slack_min_ps"] > 0))
    return s


def early_off_job(o, k, pattern="q0", ra=0, rb=15):
    """Characterization program with every sensing wordline enable removed k ticks before SAE
    (the source cells are disconnected before regeneration; E6). Development length is set by
    the caller through o.t_dev (t_dev + k keeps the enable-on time unchanged)."""
    import alt_compare as AC
    prog = C.program(ra, rb)
    ic = C.pattern_ic(16, 4, pattern, ra, rb)
    tr = M.rtl_trace(prog, 16, 4, o, tag="e6")
    n = tr["done"][-1][0] + 12
    st = AC.expand(tr["ctl"], n)
    for t in range(1, n):
        if st[t]["sae"] and not st[t - 1]["sae"]:
            for u in range(max(0, t - k), t):
                st[u] = dict(st[u], wl_a_en=0, wl_b_en=0)
    tr = dict(tr, ctl=AC.compress(st))
    stim = M.stimulus(tr["ctl"], 16, 4, o)
    body = G.build(16, 4, o, stim, ic) + "\n.options interp"
    t_end = (tr["done"][-1][0] + 10) * o.tick
    j = dict(body=body, analysis=f"tran 1e-11 {t_end}", vectors=M.vectors(16, 4), tag="e6", corner=o.corner,
             temp=o.temp, libs=G.V2_LIBS)
    return j, {"trace": tr, "ic_mem": ic, "program": prog, "rows": 16, "cols": 4, "o": o}


def run_jobs(jobs, labels, chunk, partial=None):
    res = run_eval([j for j, _ in jobs], lambda i, w: summarize_any(M.evaluate(w, jobs[i][1]), jobs[i][1]),
                   chunk=chunk, partial=partial)
    return [{**lab, **r} for lab, r in zip(labels, res)]


def main(stage, tag):
    pol = {"wl_ratio": WLR, "vref_ratio": VRR, "t_dev_ticks": TDEV, "wl_wp_um": WLWP,
           "t_sa_ticks": TSA if TSA is not None else G.Opts().t_sa,
           "col_variant": os.environ.get("PREMC_COLVAR", "s") if os.environ.get("PREMC_SPLIT") == "1" else None,
           "split_wl": os.environ.get("PREMC_SPLIT") == "1"}
    jobs, labels = [], []
    if stage == "char45":
        pts = P.FULL
        if os.environ.get("PREMC_PTS"):          # e.g. "tt/1.2/27,ss/1.08/-40" (subset of the 45 points)
            want = [tuple(x.split("/")) for x in os.environ["PREMC_PTS"].split(",")]
            pts = [p for p in pts if (p[0], str(p[1]), str(p[2])) in want]
        for c, v, t in pts:
            o = opts(c, v, t)
            for pat in ("q0", "q1"):
                jobs.append(C.point_job(o, pattern=pat, tag="v45"))
                labels.append({"corner": c, "vdd": v, "temp": t, "program": "char", "pattern": pat})
        chunk = 16
    elif stage == "prim9":
        for c, v, t in P.SCREEN:
            o = opts(c, v, t)
            for pn, prog in (("primitives", A.primitives(16, 4)), ("kernel", A.kernel_program(16, 4))):
                jobs.append(M.job(prog, 16, 4, o, tag="vp9"))
                labels.append({"corner": c, "vdd": v, "temp": t, "program": pn})
        chunk = 6
    elif stage in ("fa9", "fa45"):
        # full-adder transitions (all 64 ordered state pairs) and mixed Boolean / arithmetic /
        # writeback sequence, 16 x 4 macro (identical operands in every column)
        import fa_transitions as FT
        pts = P.SCREEN if stage == "fa9" else P.FULL
        if os.environ.get("PREMC_CORNERS") == "slow":           # setup-critical corners only
            pts = [p for p in pts if p in [("ss", 1.08, -40), ("ss", 1.08, 125), ("fs", 1.08, -40), ("sf", 1.08, -40)]]
        progs = [("fa_tr1", FT.transitions(4, part=(0, 2))[0]), ("fa_tr2", FT.transitions(4, part=(1, 2))[0]),
                 ("fa_mixed", FT.mixed(4))] if stage == "fa9" else [("fa_worst", FT.worst(4)[0])]
        if os.environ.get("PREMC_FA_PROGS"):
            progs = [x for x in progs if x[0] in os.environ["PREMC_FA_PROGS"].split(",")]
        for c, v, t in pts:
            o = opts(c, v, t)
            for pn, prog in progs:
                jobs.append(M.job(prog, 16, 4, o, tag="vfa"))
                labels.append({"corner": c, "vdd": v, "temp": t, "program": pn})
        chunk = 10
    elif stage == "orig":
        # the original failing 49-command primitives program at SS / 1.08 V / -40 C
        o = opts("ss", 1.08, -40)
        jobs.append(M.job(A.primitives(16, 4), 16, 4, o, tag="vor"))
        labels.append({"corner": "ss", "vdd": 1.08, "temp": -40, "program": "primitives"})
        chunk = 1
    elif stage == "perturb":
        # deterministic sensitivity at the extreme corners: reference error, WL level error,
        # timing error, weaker wordline driver, reference-pin impedance, source-row position
        worst = [("ss", 1.08, -40), ("ff", 1.32, 125), ("fs", 1.32, 125), ("tt", 1.2, 27)]
        for c, v, t in worst:
            base = opts(c, v, t)
            vars_ = [("nominal", {}), ("vref-50mV", {"vref": base.vref - 0.05}), ("vref+50mV", {"vref": base.vref + 0.05}),
                     ("vwl-30mV", {"vwl": base.vwl - 0.03}), ("vwl+30mV", {"vwl": base.vwl + 0.03}),
                     ("tdev-4", {"t_dev": TDEV - 4}), ("tdev+8", {"t_dev": TDEV + 8}),
                     ("wldrv_half", {"wl_wp": WLWP / 2, "wl_wn": WLWP / 4})]
            for name, kw in vars_:
                jobs.append(C.point_job(replace(base, **kw), tag="vpt"))
                labels.append({"corner": c, "vdd": v, "temp": t, "program": "char", "perturbation": name})
            for ra, rb in ((0, 1), (14, 15)):
                jobs.append(C.point_job(base, ra=ra, rb=rb, tag="vpt"))
                labels.append({"corner": c, "vdd": v, "temp": t, "program": "char", "perturbation": f"rows {ra},{rb}"})
        chunk = 16
    elif stage == "e6":
        for c, v, t in [("ss", 1.08, -40), ("ff", 1.32, 125), ("fs", 1.32, 125), ("tt", 1.2, 27)]:
            base = opts(c, v, t)
            for name, k, dt in (("connected (baseline)", 0, 0), ("WL off 8 ticks before SAE", 8, 8),
                                ("WL off 12 ticks before SAE", 12, 12), ("WL off 8 ticks, same t_dev", 8, 0)):
                jobs.append(early_off_job(replace(base, t_dev=TDEV + dt), k) if k else C.point_job(base, tag="e6"))
                labels.append({"corner": c, "vdd": v, "temp": t, "program": "char", "isolation": name})
        chunk = 16
    else:
        raise SystemExit(__doc__)
    os.makedirs(OUT, exist_ok=True)
    res = run_jobs(jobs, labels, chunk, partial=os.path.join(OUT, f"partial_validate_{stage}_{tag}.json"))
    os.makedirs(OUT, exist_ok=True)
    name = f"validate_{stage}_{tag}.json"
    with open(os.path.join(OUT, name), "w") as f:
        json.dump({"policy": pol, "results": res}, f, indent=1)
    for r in res:
        print({k: (round(v, 1) if isinstance(v, float) else v) for k, v in r.items()
               if k not in ("failures",)}, r["failures"])
    print(name, "functional", sum(r["functional_pass"] for r in res), "/", len(res),
          "electrical@149", sum(r["electrical_pass_149"] for r in res), "/", len(res))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2] if len(sys.argv) > 2 else "B")
