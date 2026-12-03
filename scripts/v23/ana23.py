"""V2.3 analysis of the isolated SA screen (sa23.py screen) and Monte Carlo (sa23.py mc). No simulation.

Per variant and corner, from the staircase results (30 fF floating lines, output load 3 fF / rail):
  T(CM)          dynamic threshold (0 -> 1 transition of D = inp - inn) at each input common mode, mV
  T_nom          threshold at CM = 0.9 VDD (precharged lines, the decision region of an early window)
  dT_cm          T spread over CM in [cm_lo, 1.0] VDD where the SA still decides monotonically
  cm_floor       lowest probed CM (fraction of VDD) from which every higher CM gives a monotone staircase with
                 at most 4 decisions unresolved at the end of the evaluation (metastable band <= +/-10 mV)
  corner "ss1n"  SS re-screen with a 1.0 ns evaluation (sa23.py screen_ss); used for SS in the corner span
  T_corner_span  spread of T_nom over SS / TT / FF (systematic variation of the asymmetry)
  delay / kick / energy at T + 50 mV and T + 100 mV, standby leakage
  python3 scripts/v23/ana23.py  -> results/v2.3/phaseB.json
"""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(REPO, "results", "v2.3")


def load():
    d = {}
    for f in sorted(os.listdir(OUT)):
        if f.startswith("sa23") and f.endswith(".jsonl"):
            for line in open(os.path.join(OUT, f)):
                e = json.loads(line)
                d[e["key"]] = e["res"]
    return d


def screen_table(rs):
    nom = [r for r in rs if r.get("seed") is None and r.get("both") and r.get("c_line_fF") == 30.0]
    by = {}
    for r in nom:
        c = r["corner"] + ("1n" if abs(r.get("t_ev", 0.45e-9) - 0.45e-9) > 1e-13 else "")
        by.setdefault((r["var"], c), {})[r["cm_frac"]] = r
    out = {}
    for (var, corner), cms in sorted(by.items()):
        ok = {f: r for f, r in cms.items() if "error" not in r and r.get("mono_up") and r.get("mono_dn")
              and r.get("T_up_mV") is not None}
        res_ok = {f: r for f, r in ok.items() if r.get("unresolved", 99) <= 4}
        fl = sorted(res_ok)
        # floor: lowest CM from which every higher probed CM is also good
        floor = None
        allf = sorted(cms)
        for f in allf:
            if all(g in res_ok for g in allf if g >= f):
                floor = f
                break
        rec = {"T_mV": {f: cms[f].get("T_up_mV") for f in allf},
               "hyst_mV": {f: cms[f].get("hyst_mV") for f in allf},
               "unresolved": {f: cms[f].get("unresolved") for f in allf},
               "errors": [f for f in allf if "error" in cms[f]],
               "cm_floor": floor}
        r9 = cms.get(0.9) or {}
        rec["T_nom_mV"] = r9.get("T_up_mV")
        if floor is not None:
            ts = [cms[f]["T_up_mV"] for f in allf if f >= floor]
            rec["dT_cm_mV"] = max(ts) - min(ts)
            ts6 = [cms[f]["T_up_mV"] for f in allf if f >= max(floor, 0.6)]
            rec["dT_cm_0.6_mV"] = max(ts6) - min(ts6) if ts6 else None
        at = r9.get("at") or {}
        for o in ("+50", "+100"):
            if o in at:
                rec[f"delay{o}_ps"] = at[o]["delay_ps"]
                rec[f"kick{o}_mV"] = [at[o]["kick_inp_mV"], at[o]["kick_inn_mV"]]
                rec[f"energy{o}_fJ"] = at[o]["energy_fJ"]
        rec["energy_mean_fJ"] = r9.get("energy_mean_fJ")
        rec["leak_nA"] = r9.get("leak_nA")
        rec["kick_abs_max_mV"] = r9.get("kick_abs_max_mV")
        out[f"{var}|{corner}"] = rec
    # corner span of the threshold
    vars_ = sorted({k.split("|")[0] for k in out})
    span = {}
    for v in vars_:
        ts = {c: out.get(f"{v}|{c}", {}).get("T_nom_mV") for c in ("ss", "tt", "ff")}
        if out.get(f"{v}|ss1n", {}).get("T_nom_mV") is not None:
            ts["ss"] = out[f"{v}|ss1n"]["T_nom_mV"]
        good = [x for x in ts.values() if x is not None]
        span[v] = {"T_nom_mV": ts, "corner_span_mV": (max(good) - min(good)) if len(good) == 3 else None}
    return out, span


def main():
    rs = list(load().values())
    tab, span = screen_table(rs)
    mc = None
    p = os.path.join(OUT, "sa23_mc.json")
    if os.path.exists(p):
        mc = {k: {a: b for a, b in v.items() if a != "T_mV"} for k, v in json.load(open(p)).items()}
    json.dump({"doc": __doc__, "screen": tab, "corner_span": span, "mc": mc},
              open(os.path.join(OUT, "phaseB.json"), "w"), indent=1)
    print(f"{'variant':24s} {'c':2s} {'T@0.9':>6s} {'T(cm .3..1.0)':52s} floor dTcm dT.6 d+50 d+100 E+50 kick+50 leak")
    for k, r in tab.items():
        v, c = k.split("|")
        ts = " ".join(f"{(r['T_mV'][f] if r['T_mV'][f] is not None else float('nan')):6.1f}" for f in sorted(r["T_mV"]))
        f = lambda x, n=0: "  -  " if x is None else f"{x:.{n}f}"
        print(f"{v:24s} {c:2s} {f(r['T_nom_mV'], 1):>6s} {ts:52s} {f(r['cm_floor'], 1):>4s} {f(r.get('dT_cm_mV')):>4s} "
              f"{f(r.get('dT_cm_0.6_mV')):>4s} {f(r.get('delay+50_ps')):>4s} {f(r.get('delay+100_ps')):>4s} "
              f"{f(r.get('energy+50_fJ')):>4s} {r.get('kick+50_mV') and [round(x) for x in r['kick+50_mV']]} "
              f"{f(r.get('leak_nA'))} {r['errors'] or ''}")
    print("corner span of T_nom:")
    for v, s in span.items():
        print(f"  {v:24s} {s}")
    if mc:
        print("MC:")
        for k, v in mc.items():
            print(" ", k, v)


if __name__ == "__main__":
    main()
