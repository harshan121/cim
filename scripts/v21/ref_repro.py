"""V2.1 Phase 0: reproduce a minimal reference set of the validated selected design (I_ref = column
unit r, t_dev 26, t_sa 28, WL = VDD, Vref 0.70 VDD) and of architecture A, keeping generated
netlists, simulator logs and raw waveforms (results/v2.1/evidence/ref_*).

Cases (each compared with the validated record it reproduces):
  ref_I_tt_char        TT 1.2 V 27 C   characterization program (WRITE, two-row AND, READ, TAG_SET,
                                       NOT, masked WRITEBACK with half-selected columns, READ)
  ref_I_tt_prim        TT              all primitives incl. local state (CARRY_SET / GET, TAG_SET, RESET)
  ref_I_tt_kernel      TT              2-bit add, signed compare, masked accumulate (Python kernels)
  ref_I_ss_faworst     SS 1.08 V -40 C 36-command worst-case full-adder sequence (worst passing setup)
  ref_I_ff_char        FF 1.32 V 125 C characterization program (worst storage disturbance)
  ref_A_tt_char        architecture A, TT, characterization program

  python3 scripts/v21/ref_repro.py  -> results/v2.1/evidence/ref_*/, results/v2.1/ref_repro.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts", "v2"))
sys.path.insert(0, HERE)
import arraygen as G                               # noqa: E402
import macro_tb as M                               # noqa: E402
import char_v2 as C                                # noqa: E402
import array_tests as AT                           # noqa: E402
import fa_transitions as FT                        # noqa: E402
import premc_validate as P                         # noqa: E402
import evidence as EV                              # noqa: E402

PRE = os.path.join(REPO, "results", "v2", "premc")


def opt(arch, c, v, t):
    if arch == "I":
        return G.Opts(corner=c, vdd=v, temp=t, vwl=v, vref=round(0.70 * v, 4), t_dev=26, t_sa=28,
                      wl_wp=3.0, wl_wn=1.5, split_wl=True, col_variant="r")
    return G.Opts(corner=c, vdd=v, temp=t, vwl=round(0.75 * v, 4), vref=round(0.70 * v, 4), t_dev=40,
                  wl_wp=3.0, wl_wn=1.5)


CASES = [("ref_I_tt_char", "I", ("tt", 1.2, 27), "char", ("validate_char45_I3.json", "char", "q0")),
         ("ref_I_tt_prim", "I", ("tt", 1.2, 27), "primitives", ("validate_prim9_I3.json", "primitives", None)),
         ("ref_I_tt_kernel", "I", ("tt", 1.2, 27), "kernel", ("validate_prim9_I3.json", "kernel", None)),
         ("ref_I_ss_faworst", "I", ("ss", 1.08, -40), "fa_worst", ("validate_fa45_I3.json", "fa_worst", None)),
         ("ref_I_ff_char", "I", ("ff", 1.32, 125), "char", ("validate_char45_I3.json", "char", "q0")),
         ("ref_A_tt_char", "A", ("tt", 1.2, 27), "char", ("validate_char45_B.json", "char", "q0"))]


def job(arch, pvt, prog):
    o = opt(arch, *pvt)
    if prog == "char":
        return C.point_job(o, pattern="q0", tag="ref")
    p = {"primitives": AT.primitives(16, 4), "kernel": AT.kernel_program(16, 4), "fa_worst": FT.worst(4)[0]}[prog]
    return M.job(p, 16, 4, o, tag="ref")


def validated(fname, prog, pat, pvt):
    p = os.path.join(PRE, fname)
    if not os.path.exists(p):
        p = None
        import subprocess
        txt = subprocess.run(["git", "-C", REPO, "show", f"99cedf4:results/v2/premc/{fname}"], capture_output=True,
                             text=True).stdout
        R = json.loads(txt)["results"]
    else:
        R = json.load(open(p))["results"]
    for r in R:
        if r["corner"] == pvt[0] and abs(r["vdd"] - pvt[1]) < 1e-6 and r["temp"] == pvt[2] and r.get("program") == prog \
                and (pat is None or r.get("pattern") == pat):
            return r
    return None


KEYS = ["mismatches", "sa_unresolved", "guard_low_min_mV", "guard_high_min_mV", "disturb_max_V",
        "res_setup_slack_min_ps", "car_setup_slack_min_ps", "ff_hold_slack_min_ps", "compute_energy_fJ",
        "functional_pass", "electrical_pass_149"]


def main():
    jobs = [job(a, pvt, prog) for _, a, pvt, prog, _ in CASES]
    names = [c[0] for c in CASES]

    def reduce(i, w):
        info = jobs[i][1]
        ev = M.evaluate(w, info)
        s = P.summarize_any(ev, info)
        s["per_command"] = [{k: v for k, v in m.items() if not isinstance(v, (list, dict)) or k in ("energy_fJ", "rows")}
                            for m in ev["metrics"]]
        return s
    metas = [{"case": c[0], "arch": c[1], "pvt": c[2], "program": c[3],
              "program_text": [x.text() for x in jobs[i][1]["program"]], "opts": jobs[i][1]["o"].__dict__}
             for i, c in enumerate(CASES)]
    res = EV.run_keep([j for j, _ in jobs], names, reduce=reduce, metas=metas)
    out = []
    for c, s in zip(CASES, res):
        v = validated(c[4][0], c[4][1], c[4][2], c[2])
        row = {"case": c[0], "reproduced": {k: s.get(k) for k in KEYS},
               "validated": {k: (v or {}).get(k) for k in KEYS}, "validated_file": c[4][0]}
        row["identical"] = all((row["reproduced"][k] is None and row["validated"][k] is None) or
                               (isinstance(row["reproduced"][k], (int, float)) and row["validated"][k] is not None and
                                abs(row["reproduced"][k] - row["validated"][k]) <= 1e-6 * max(1, abs(row["validated"][k])))
                               for k in KEYS if row["validated"][k] is not None)
        out.append(row)
        print(c[0], "identical" if row["identical"] else "DIFFERS", {k: (round(x, 2) if isinstance(x, float) else x)
                                                                     for k, x in row["reproduced"].items()})
    json.dump(out, open(os.path.join(REPO, "results", "v2.1", "ref_repro.json"), "w"), indent=1, default=float)


if __name__ == "__main__":
    main()
