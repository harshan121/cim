"""V2.2 full-array check: 32 x 64 SS (I+ i21fb, B2 conv21) against the stored 16 x 64 SS scale runs
and the reduced-circuit E3 results (e3_rows.json). No simulation.

  python3 scripts/v22/full22.py   -> results/v2.2/fullarray_32x64.json and a printed table

Full-array runs (scripts/v21/scale21.py, V2.1 Phase-13 program, every cell instantiated):
  I+  scale21.py i21fb  <R> 64 ss 1.08 -40 28 26 10 1
  B2  scale21.py conv21 <R> 64 ss 1.08 -40 25 14 10 0 16
Margin definition (macro21.evaluate): at SAE, min over columns of |BL - BLB| (B2) or
min(|BL - Vref|, |BLB - Vref|) (I+), worst over all sensing commands, no offset injected.

Disturbance: macro21's per-window metric excludes the cells a command writes only inside that command's own window.
The write WL pulse deliberately outlasts the scheduled window (it falls 0.55-0.60 ns after the window end at 16 rows,
0.82-0.99 ns at 32 rows), and at 32 rows the cell flip itself lands at ~the window boundary, so the tail of the
intended flip is counted as "disturbance" of the NEXT command (0.756 V). wave_check() recomputes the metric from the
stored waveforms excluding also the row written by the previous command ("disturb_corrected_V"), and reports per
write the signed q - qb of every flipped probed cell at the far-end WL fall (write completeness).
"""
import json
import os
import re
import sys

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
EVD = os.path.join(ROOT, "results", "v2.1", "evidence")
OUT = os.path.join(ROOT, "results", "v2.2")
RUNS = {"iplus": ("i21fb", "_rs"), "b2": ("conv21", "")}


def summ(arch, R):
    a, suf = RUNS[arch]
    p = os.path.join(EVD, f"scale_{a}_{R}x64_ss_1.08_-40{suf}", "summary.json")
    if not os.path.exists(p):
        return None
    s = json.load(open(p))
    cm = s["commands"]
    reads = [c for c in cm if "sense_margin_min_mV" in c]
    by_op = {}
    for c in cm:
        op = c["cmd"].split(",")[0].strip("('\" ")
        by_op.setdefault(op, []).append(c["energy_fJ"]["total"])
    return {"n_mismatch": s["n_mismatch"],
            "mismatches": [(m["i"], m["cmd"], m["field"], sum(x != y for x, y in zip(m["spice"], m["gold"])))
                           for m in s["mismatches"]],
            "sense_margin_min_mV": s["sense_margin_min_mV"],
            "sense_margin_by_cmd_mV": {c["cmd"]: round(c["sense_margin_min_mV"], 1) for c in reads},
            "disturb_max_V": s["disturb_max_V"],
            "res_setup_slack_min_ps": s["res_setup_slack_min_ps"],
            "opa_setup_slack_min_ps": s["opa_setup_slack_min_ps"],
            "energy_total_fJ": s["energy_total_fJ"],
            "energy_by_op_mean_fJ": {k: sum(v) / len(v) for k, v in by_op.items()},
            "time_total_ns": sum(c["time_ns"] for c in cm),
            "n_commands": len(cm)}


def wave_check(arch, R):
    sys.path[:0] = [os.path.join(ROOT, "scripts"), os.path.join(ROOT, "scripts", "v21"), os.path.join(ROOT, "scripts", "v2")]
    import macro21 as M
    import simlib as S
    a, suf = RUNS[arch]
    d = os.path.join(EVD, f"scale_{a}_{R}x64_ss_1.08_-40{suf}")
    if not os.path.exists(os.path.join(d, "waveforms.npz")):
        return None
    meta = json.load(open(os.path.join(d, "meta.json")))
    cfg = M.Cfg(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in meta["cfg"].items()})
    prog = [eval(p) for p in meta["program"]]
    _, wins, xp = M.schedule(cfg, prog)
    z = np.load(os.path.join(d, "waveforms.npz"))
    t, vdd = z["time"], cfg.vdd
    probe = sorted({tuple(map(int, k[3:].split("_"))) for k in z.files if k.startswith("v_q") and not k.startswith("v_qb")})
    wrow = [p[1] if p[0] in ("WRITE", "WB") else None for p in xp]
    dist, writes = [], []
    for i, ((s0, s1), p) in enumerate(zip(wins, xp)):
        t0, te = s0 * cfg.tick, (s1 + 1) * cfg.tick
        m = (t >= t0) & (t <= te)
        excl = {wrow[i], wrow[i - 1] if i else None}
        dm = 0.0
        for r, c in probe:
            if r in excl:
                continue
            q, qb = z[f"v_q{r}_{c}"][m], z[f"v_qb{r}_{c}"][m]
            dm = max(dm, float(np.max(np.minimum(q, qb))), float(np.max(vdd - np.maximum(q, qb))))
        dist.append(dm)
        if wrow[i] is not None:
            row = wrow[i]
            wls = [k for k in (f"v_wl{row}", f"v_wll{row}", f"v_wlr{row}") if k in z.files]
            falls = []
            for k in wls:
                up = S.cross(t, z[k], vdd / 2, True, after=t0)
                dn = S.cross(t, z[k], vdd / 2, False, after=up or t0)
                if dn:
                    falls.append(dn)
            tf = max(falls) if falls else None
            mw = (t >= t0) & (t <= te + 3e-9)
            worst, n = None, 0
            for c in range(cfg.cols):
                if (row, c) not in probe:
                    continue
                dq = z[f"v_q{row}_{c}"] - z[f"v_qb{row}_{c}"]
                if np.sign(dq[mw][0]) == np.sign(dq[mw][-1]) or tf is None:
                    continue
                n += 1
                v = float(np.sign(dq[mw][-1]) * np.interp(tf, t, dq))
                worst = v if worst is None else min(worst, v)
            writes.append({"i": i, "cmd": str(p[:2]), "wl_fall_after_window_end_ps": None if tf is None else (tf - te) * 1e12,
                           "flipped_probed": n, "min_signed_q_minus_qb_at_wl_fall_V": worst})
    return {"disturb_corrected_V": max(dist), "disturb_corrected_by_cmd_V": dist, "writes": writes}


def runlog(arch, R):
    p = os.path.join(OUT, f"fullarray_{RUNS[arch][0]}_{R}x64_ss.log")
    if not os.path.exists(p):
        return None
    t = open(p).read()
    g = lambda pat: (re.search(pat, t) or [None, None])[1]
    return {"max_rss_MB": (int(g(r"Maximum resident set size \(kbytes\): (\d+)")) / 1024
                           if g(r"Maximum resident set size \(kbytes\): (\d+)") else None),
            "elapsed": g(r"Elapsed \(wall clock\) time \(h:mm:ss or m:ss\): (\S+)")}


def main():
    e3 = json.load(open(os.path.join(OUT, "e3_rows.json")))["rows"]
    out = {"doc": __doc__, "runs": {}}
    for arch in RUNS:
        for R in (16, 32):
            s = summ(arch, R)
            fx = e3.get(f"{arch}|ss|{R}", {})
            out["runs"][f"{arch}|{R}"] = {
                "full": s, "proc": runlog(arch, R) if R == 32 else None, "wave": wave_check(arch, R),
                "fixture": {"pre_at_asbuilt_mV_traj": fx.get("pre_at_asbuilt_mV_traj"),
                            "pre_sense_min_mV_sig": (fx.get("signal") or {}).get("pre_sense_min_mV"),
                            "disturb_max_V": fx.get("disturb_max_V"),
                            "w_min_guarded_ns": (fx.get("guarded") or {}).get("w_min_ns"),
                            "slack_ns": fx.get("slack_ns")}}
    for arch in RUNS:
        a, b = out["runs"][f"{arch}|16"]["full"], out["runs"][f"{arch}|32"]["full"]
        if a and b:
            out["runs"][f"{arch}|32"]["delta_vs_16"] = {
                "margin_mV": b["sense_margin_min_mV"] - a["sense_margin_min_mV"],
                "energy_ratio": b["energy_total_fJ"] / a["energy_total_fJ"],
                "disturb_V": b["disturb_max_V"] - a["disturb_max_V"]}
    json.dump(out, open(os.path.join(OUT, "fullarray_32x64.json"), "w"), indent=1, default=str)
    for k, v in out["runs"].items():
        f = v["full"]
        print(k, "fixture", v["fixture"])
        if f:
            print("   full: mism", f["n_mismatch"], f["mismatches"], "margin %.1f" % f["sense_margin_min_mV"],
                  "disturb %.3f" % f["disturb_max_V"], "setup", f["res_setup_slack_min_ps"],
                  "E %.0f" % f["energy_total_fJ"], "T %.1f ns" % f["time_total_ns"])
            print("   margins", f["sense_margin_by_cmd_mV"])
        if v.get("wave"):
            print("   disturb corrected %.3f" % v["wave"]["disturb_corrected_V"],
                  [(w["i"], round(w["wl_fall_after_window_end_ps"] or 0), w["min_signed_q_minus_qb_at_wl_fall_V"] and
                    round(w["min_signed_q_minus_qb_at_wl_fall_V"], 3)) for w in v["wave"]["writes"]])
        if v.get("proc"):
            print("   proc", v["proc"])
        if v.get("delta_vs_16"):
            print("   delta", v["delta_vs_16"])


if __name__ == "__main__":
    main()
