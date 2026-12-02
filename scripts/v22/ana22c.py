"""V2.2 continuation analysis: turns the cached simulations (results/v2.2/cache22.jsonl) into the E3 / E2 / E1 result
tables, the prediction checks and the inputs of the cost model. No simulation.

  python3 scripts/v22/ana22c.py   -> results/v2.2/e3_rows.json (exp22-compatible + extended), e2_vref.json,
                                     e1_summary.json, v22c_tables.json, and a printed summary

Definitions (unchanged from exp22 / col22):
  window w        WL-driver output 50 % -> SAE 50 %
  w149 (traj)     first window from which every SA input >= 149 mV (pre-sense, vos = 0), from the trajectory
  w_min (guarded) smallest 50 ps-grid window at which every data pattern decides correctly with an adverse 149 mV
                  offset at every SA input (measured, bracketed by a failing window 50 ps below)
  slack           as-built window - w_min (negative: the as-built window is too short)
  N_max           rows at which w_min(N) = window; piecewise-linear in N between measured rows (guarded); the
                  continuous estimate uses w149(N) from the trajectories (fit w149 = t0 + s N over the deepest rows)
  pre-sense margin  worst signed SA input at SAE, vos = 0 (signal run at the as-built window)
  dynamic margin  worst signed SA input between SAE and resolution (vos = 0); V_crit = largest adverse offset that
                  still decides correctly (spot checks)
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE]
import run22 as R        # noqa: E402
import col22 as C        # noqa: E402

OUT = R.OUT
G = R.G
WIN = C.WINDOW


def traj(a, c, n, cp="foundry", ag=("quiet", "quiet"), v=0.70, ab=(0, 0)):
    return R.get_traj(a, c, n, cp, ag, v, ab)


def at_w(tr, w, key):
    ws = np.array(tr["w_ns"])
    if w > ws[-1] + 1e-9:
        return None
    if key in ("bl", "blb", "vref", "disturb_max"):
        return float(np.interp(w, ws, tr[key]))
    return {k: float(np.interp(w, ws, d)) for k, d in tr["d"].items()}


def guarded(a, c, n, cp="foundry", ag=("quiet", "quiet"), v=0.70, g=G):
    """measured guarded w_min from every cached guarded run (any source)."""
    t = R.WMin(a, c, n, None, coupling=cp, agg=ag, vref=v, g=g)
    t._known()
    br = t.hi is not None and t.lo is not None and round(t.hi - t.lo, 3) <= 0.05 + 1e-9
    return {"w_min_ns": t.hi, "w_fail_ns": t.lo, "bracketed": br}


def sig(a, c, n, ab=(0, 0)):
    e = R.cache().get(R.case_key(C.Case(arch=a, n=n, corner=c, coupling="foundry", window_ns=WIN[a][c], a=ab[0],
                                        b=ab[1], vos=0.0), "sig"))
    return e["res"] if e else None


def pw_nmax(pts, window, tg=0.0):
    """rows at which the measured w_min(N) reaches window - tg (piecewise linear in N; extrapolation flagged)."""
    pts = sorted((n, w) for n, w in pts if w is not None)
    lim = window - tg
    if not pts:
        return None, "no data"
    if pts[0][1] > lim:
        return None, f"fails already at N = {pts[0][0]}"
    for (n0, w0), (n1, w1) in zip(pts, pts[1:]):
        if w0 <= lim < w1:
            return n0 + (lim - w0) * (n1 - n0) / (w1 - w0), "interpolated"
    if len(pts) >= 2:
        (n0, w0), (n1, w1) = pts[-2], pts[-1]
        if w1 > w0:
            return n1 + (lim - w1) * (n1 - n0) / (w1 - w0), "EXTRAPOLATED beyond the deepest measured N"
    return float(pts[-1][0]), "lower bound"


def fit_line(ns, ws):
    A = np.vstack([np.ones(len(ns)), ns]).T
    (t0, s), *_ = np.linalg.lstsq(A, np.array(ws), rcond=None)
    return float(t0), float(s)


def mech(a, tr, w, g=G):
    """failure mechanism at window w: which SA input is short of the guard and on which side."""
    d = at_w(tr, w, "d")
    if d is None:
        return None
    worst = min(d, key=d.get)
    side = "high (held line vs Vref)" if tr["high"][worst] else ("low (discharging line)" if a == "iplus"
                                                                  else "differential development")
    return {"worst_sa": worst, "side": side, "pre_mV": round(d[worst] * 1e3, 1),
            "short_of_guard": d[worst] < g}


# ------------------------------------------------------------------------------------------------ E3
def e3():
    rows = {}
    for (a, c), (ns, _) in R.E3_PLAN.items():
        for n in ns:
            tr = traj(a, c, n)
            gw = guarded(a, c, n)
            r = {"arch": a, "corner": c, "n": n, "window_asbuilt_ns": WIN[a][c]}
            if tr:
                r["w149_traj_ns"] = R.w_cross(tr, G)
                r["w102_traj_ns"] = R.w_cross(tr, R.G_SA)
                d0 = at_w(tr, WIN[a][c], "d")
                r["pre_at_asbuilt_mV_traj"] = {k: round(v * 1e3, 1) for k, v in d0.items()} if d0 else None
                r["disturb_max_V"] = max(tr["disturb_max"])
                r["bl0_V"] = tr["bl"][0]
                r["mechanism_at_asbuilt"] = mech(a, tr, WIN[a][c])
            r.update(guarded=gw)
            if a == "b2":
                r["guarded_g102"] = guarded(a, c, n, g=R.G_SA)
            wm = gw["w_min_ns"]
            r["slack_ns"] = round(WIN[a][c] - wm, 3) if wm is not None else None
            s0 = sig(a, c, n)
            if s0:
                sas = [k for k in ("sa1", "sa2", "sa") if k in s0]
                ss = [sig(a, c, n, ab) for ab in ((0, 0), (0, 1), (1, 0))] if a == "iplus" else [s0]
                ss = [x for x in ss if x]
                r["signal"] = {
                    "correct_vos0": all(x["correct"] for x in ss),
                    "pre_sense_min_mV": round(min(x[k]["pre_sense_V"] for x in ss for k in sas) * 1e3, 1),
                    "dyn_min_mV": round(min(x[k]["dyn_min_V"] for x in ss for k in sas) * 1e3, 1),
                    "kick_sa_input_mV": round(min(x[k]["kick_V"] for x in ss for k in sas) * 1e3, 1),
                    "t_resolve_ps_max": max((x[k]["t_resolve_ps"] or 1e9) for x in ss for k in sas),
                    "vref_kick_mV": round(min(x["vref_kick_min_V"] for x in ss) * 1e3, 1) if a == "iplus" else None,
                    "disturb_V": max(x["disturb_V"] for x in ss),
                    "restore_energy_fJ": {f"{x['a']}{x['b']}": round(x["restore_energy_fJ"], 2) for x in ss},
                    "wl_energy_fJ": round(ss[0]["energy_fJ"]["Vwl"], 1),
                    "sa_energy_fJ": round(ss[0]["energy_fJ"]["Vsa"], 1),
                    "vref_energy_fJ": round(ss[0]["energy_fJ"].get("Vref", 0.0), 1),
                }
            rows[f"{a}|{c}|{n}"] = r
    # row capacity
    nmax = {}
    for (a, c), (ns, _) in R.E3_PLAN.items():
        pts = [(n, rows[f"{a}|{c}|{n}"]["guarded"]["w_min_ns"]) for n in ns]
        tp = [(n, rows[f"{a}|{c}|{n}"].get("w149_traj_ns")) for n in ns]
        tp = [(n, w) for n, w in tp if w is not None]
        deep = [p for p in tp if p[0] >= 128] or tp[-2:]
        t0, s = fit_line([p[0] for p in deep], [p[1] for p in deep]) if len(deep) >= 2 else (None, None)
        out = {"wmin_guarded_ns": dict((str(n), w) for n, w in pts),
               "w149_traj_ns": dict((str(n), round(w, 4)) for n, w in tp),
               "fit_deep": {"t0_ns": t0, "slope_ps_per_row": s * 1e3 if s else None, "rows": [p[0] for p in deep]}}
        for lab, win in (("own", WIN[a][c]), ("iplus_window", WIN["iplus"][c]), ("b2_window", WIN["b2"][c])):
            for tg in (0.0, 0.1):
                nm, note = pw_nmax(pts, win, tg)
                out[f"{lab}_tg{int(tg * 1000)}"] = {"window_ns": win, "n_max_guarded": nm, "note": note,
                                                    "n_max_traj_fit": (win - tg - t0) / s if s else None}
        nmax[f"{a}|{c}"] = out
    return rows, nmax


def predictions(rows, nmax):
    """validate / reject the analytical predictions of rootcause22 on the real columns (foundry wire C)."""
    P = {}
    # slope ratio vs swing ratio
    for c in ("ss", "tt", "ff"):
        si = nmax[f"iplus|{c}"]["fit_deep"]["slope_ps_per_row"]
        sb = nmax[f"b2|{c}"]["fit_deep"]["slope_ps_per_row"]
        bl0 = rows[f"iplus|{c}|128"].get("bl0_V")
        vdd = C.CORNERS[c][0]
        dv_se = bl0 - (0.70 * vdd - G) if bl0 else None
        P[f"slope_ratio_{c}"] = {"iplus_ps_per_row": si, "b2_ps_per_row": sb,
                                 "measured_ratio": si / sb if si and sb else None,
                                 "swing_ratio_pred": dv_se / G if dv_se else None,
                                 "rootcause_pred": {"ss": 3.33, "tt": 3.52}.get(c)}
    # rows at equal (I+) window and at own windows
    for c in ("ss", "tt", "ff"):
        ni = nmax[f"iplus|{c}"]["own_tg0"]
        nb = nmax[f"b2|{c}"]["iplus_window_tg0"]
        nbo = nmax[f"b2|{c}"]["own_tg0"]
        P[f"rows_{c}"] = {
            "iplus_at_own_window": ni, "b2_at_iplus_window": nb, "b2_at_own_window": nbo,
            "ratio_equal_window_guarded": (nb["n_max_guarded"] / ni["n_max_guarded"])
            if ni["n_max_guarded"] and nb["n_max_guarded"] else None,
            "ratio_equal_window_traj": (nb["n_max_traj_fit"] / ni["n_max_traj_fit"])
            if ni["n_max_traj_fit"] and nb["n_max_traj_fit"] else None,
            "ratio_own_windows_guarded": (nbo["n_max_guarded"] / ni["n_max_guarded"])
            if ni["n_max_guarded"] and nbo["n_max_guarded"] else None,
            "rootcause_pred": {"ss": "139 vs 500 rows (3.6x) at the I+ window"}.get(c)}
    # margin ratio at 16 rows (own windows)
    for c in ("ss", "tt", "ff"):
        si, sb = rows[f"iplus|{c}|16"].get("signal"), rows[f"b2|{c}|16"].get("signal")
        if si and sb:
            P[f"margin16_{c}"] = {"iplus_pre_mV": si["pre_sense_min_mV"], "b2_pre_mV": sb["pre_sense_min_mV"],
                                  "ratio_pre": sb["pre_sense_min_mV"] / si["pre_sense_min_mV"],
                                  "iplus_dyn_mV": si["dyn_min_mV"], "b2_dyn_mV": sb["dyn_min_mV"],
                                  "ratio_dyn": sb["dyn_min_mV"] / si["dyn_min_mV"],
                                  "rootcause_pred": {"ss": "2.55x pre (944 / 370), 4.1x during regeneration",
                                                     "tt": "3.05x pre (1261 / 413)"}.get(c)}
    # margin vs rows at equal (I+) window: B2 pre-sense from its trajectory at the I+ window
    eq = {}
    for c in ("ss",):
        for n in (16, 64, 128, 256):
            ti, tb = traj("iplus", c, n), traj("b2", c, n)
            if ti and tb:
                di, db = at_w(ti, WIN["iplus"][c], "d"), at_w(tb, min(WIN["iplus"][c], tb["w_ns"][-1]), "d")
                eq[str(n)] = {"iplus_mV": round(min(di.values()) * 1e3, 1), "b2_mV": round(min(db.values()) * 1e3, 1),
                              "b2_window_used_ns": min(WIN["iplus"][c], tb["w_ns"][-1])}
    P["margin_equal_window_ss"] = eq
    return P


# ------------------------------------------------------------------------------------------------ E2
def e2():
    out = {}
    for c, ns in R.E2_N.items():
        for v in (0.70,) + R.E2_VREF:
            pts, prj = [], []
            for n in (ns if c == "ff" else ns):
                gw = guarded("iplus", c, n, v=v)
                tr = traj("iplus", c, n)
                p = R.w_cross(tr, G, v) if tr else None
                trv = traj("iplus", c, n, v=v) if v in (0.80, 0.86) and c == "ss" else None
                hi_margin = None
                if tr:
                    d = at_w(tr, WIN["iplus"][c], "d")
                    sh = (v - 0.70) * C.CORNERS[c][0]
                    hi_margin = min(d[k] - sh for k in d if tr["high"][k]) * 1e3
                out[f"{c}|{v}|{n}"] = {"guarded": gw, "w149_projected_ns": p,
                                       "w149_direct_traj_ns": R.w_cross(trv, G) if trv else None,
                                       "high_side_margin_at_asbuilt_mV_proj": hi_margin}
                pts.append((n, gw["w_min_ns"]))
                prj.append((n, p))
            nm, note = pw_nmax(pts, WIN["iplus"][c])
            nm_p, note_p = pw_nmax(prj, WIN["iplus"][c])
            out[f"{c}|{v}|nmax"] = {"n_max_guarded": nm, "note": note, "n_max_projected": nm_p, "note_proj": note_p}
    # high-side ceiling: largest Vref with high-side pre-sense >= 149 mV at the as-built window, deepest rows
    ceil = {}
    for c in ("ss", "tt", "ff"):
        for n in (16, 128, 256):
            tr = traj("iplus", c, n)
            if not tr:
                continue
            d = at_w(tr, WIN["iplus"][c], "d")
            hm = min(d[k] for k in d if tr["high"][k])
            ceil[f"{c}|{n}"] = round(0.70 + (hm - G) / C.CORNERS[c][0], 4)
    out["high_side_ceiling_x_vdd"] = ceil
    return out


# ------------------------------------------------------------------------------------------------ E1
def e1():
    cs = R.e1_cases() + R.e1c_cases()
    tab = {}
    missing = 0
    for s, c in cs:
        e = R.cache().get(R.case_key(c, "std"))
        if not e:
            missing += 1
            continue
        r = e["res"]
        k = f"{c.arch}|{c.corner}|{c.n}|{c.coupling}|{s}"
        t = tab.setdefault(k, {"dyn_min_mV": 1e9, "pre_min_mV": 1e9, "guarded_ok": True, "vos0_ok": True,
                               "disturb_V": 0.0, "n": 0})
        t["n"] += 1
        if c.vos == 0:
            t["dyn_min_mV"] = min(t["dyn_min_mV"], R._mindyn(r) * 1e3)
            t["pre_min_mV"] = min(t["pre_min_mV"], R._minpre(r) * 1e3)
            t["vos0_ok"] &= r["correct"]
        else:
            t["guarded_ok"] &= r["correct"]
        t["disturb_V"] = max(t["disturb_V"], r["disturb_V"])
    for t in tab.values():
        t["dyn_min_mV"] = round(t["dyn_min_mV"], 1)
        t["pre_min_mV"] = round(t["pre_min_mV"], 1)
    wm = {}
    for a, cp, ag in R.E1W:
        gw = guarded(a, "ss", 128, cp=cp, ag=ag)
        tr = traj(a, "ss", 128, cp=cp, ag=ag)
        wm[f"{a}|{cp}|{ag[0]},{ag[1]}"] = {"guarded": gw, "w149_traj_ns": R.w_cross(tr, G) if tr else None,
                                           "window_ns": WIN[a]["ss"]}
    # e1_coupling.json: superset of the stopped run's file (its 231 cases are among these, unchanged)
    full = []
    for sname, c in cs:
        e = R.cache().get(R.case_key(c, "std"))
        if e:
            full.append(dict(e["res"], scenario=sname, source=e["source"]))
    old = json.load(open(os.path.join(OUT, "e1_coupling.json")))
    json.dump({"doc": old["doc"] + "\n[continuation] cases from cache22 (run22.py e1); 'source' gives the run.",
               "coupling": old["coupling"], "cases": full, "wmin": wm},
              open(os.path.join(OUT, "e1_coupling.json"), "w"), indent=1, default=float)
    return {"cases_missing": missing, "cases_total": len(cs), "table": tab, "wmin_ss128": wm}


def kbl():
    """bitline restore energy of a sense command relative to the 16-row column at its as-built window, MEASURED.
    The restore replaces the swing present when precharge re-enables, which includes the discharge that continues
    after SAE until the wordline has turned off (WL-driver delay wd). So E(N, w) = E_restore(N, w0) x S(N, w) / S(N, w0)
    with S(N, w) = VDD - V_BL(w + wd) from the trajectory (the expected-high line's small kick is a common factor);
    C_eff = E_restore / (VDD x measured total line swing at restore start). Keys 'arch|N|extra_ticks' (window
    w0 + 50 ps x ticks), the form ana22.capacity_cost uses. SS, pattern 00 (one discharging line)."""
    out, basis = {}, {}
    for a in ("iplus", "b2"):
        s16 = sig(a, "ss", 16)
        if not s16:
            continue
        e16 = s16["restore_energy_fJ"]
        w0 = WIN[a]["ss"]
        vdd = C.CORNERS["ss"][0]
        for n in (16, 64, 128, 256, 512):
            sn, tr = sig(a, "ss", n), traj(a, "ss", n)
            if not sn or not tr:
                continue
            wd = tr["wd_delay_ps"] * 1e-3
            dv_meas = (vdd - sn["bl_pre_restore"]) + (vdd - sn["blb_pre_restore"])
            b0 = at_w(tr, w0 + wd, "bl")
            basis[f"{a}|{n}"] = {"E_restore_fJ": sn["restore_energy_fJ"], "swing_at_restore_V": dv_meas,
                                 "C_eff_fF": sn["restore_energy_fJ"] / (vdd * dv_meas),
                                 "traj_swing_at_w0_plus_wd_V": None if b0 is None else vdd - b0}
            if b0 is None:      # trajectory too short for w0 + wd: only the as-built window (0 extra ticks) is measured
                out[f"{a}|{n}|0"] = sn["restore_energy_fJ"] / e16
                continue
            for ext in range(0, 41):
                b = at_w(tr, w0 + 0.05 * ext + wd, "bl")
                if b is None:
                    break
                out[f"{a}|{n}|{ext}"] = sn["restore_energy_fJ"] * (vdd - b) / (vdd - b0) / e16
    json.dump({"doc": kbl.__doc__, "k_bitline": out, "basis": basis}, open(os.path.join(OUT, "kbl22.json"), "w"),
              indent=1)
    return basis


def vcrit():
    """V_crit spot checks (run22.py vcrit): largest adverse offset still decided correctly at the as-built window,
    10 mV grid, pattern 00 (I+: the offset is adverse on both SAs, so V_crit is the weaker side's)."""
    out = {}
    for a in ("iplus", "b2"):
        for c in ("ss", "ff"):
            for n in (16, 128):
                ok, bad = [], []
                for k, e in R.cache().items():
                    kk = json.loads(k)
                    if kk[-1] == "std" and kk[:6] == [a, n, c, round(WIN[a][c], 3), 0, 0] and kk[6] == "foundry" \
                            and kk[7] == "quiet" and abs(kk[9] - 0.70) < 1e-9:
                        (ok if e["res"]["correct"] else bad).append(kk[10])
                if ok or bad:
                    out[f"{a}|{c}|{n}"] = {"vcrit_V_lo": max(ok) if ok else None, "vcrit_V_hi": min(bad) if bad else None}
    return out


def main():
    VC = vcrit()
    print("vcrit", VC)
    print("kbl basis", json.dumps(kbl(), default=lambda x: round(x, 3)))
    rows, nmax = e3()
    P = predictions(rows, nmax)
    E2 = e2()
    E1 = e1()
    # exp22-compatible e3_rows.json (used by ana22.capacity_cost)
    wmin = {}
    for k, r in rows.items():
        a, c, n = k.split("|")
        wmin[f"{a}|{c}|{n}|foundry|0.7|{G}|quiet,quiet"] = {"result": r["guarded"]["w_min_ns"]}
    for a in ("iplus", "b2"):
        for n in (64, 128, 256):
            wmin[f"{a}|ss|{n}|none|0.7|{G}|quiet,quiet"] = {"result": guarded(a, "ss", n, cp="none")["w_min_ns"]}
    json.dump({"doc": __doc__, "windows": WIN, "coupling": C.COUPLING, "wmin": wmin, "rows": rows, "nmax": nmax,
               "predictions": P, "vcrit": VC}, open(os.path.join(OUT, "e3_rows.json"), "w"), indent=1, default=float)
    json.dump({"doc": __doc__, "results": E2}, open(os.path.join(OUT, "e2_vref.json"), "w"), indent=1, default=float)
    json.dump({"doc": __doc__, **E1}, open(os.path.join(OUT, "e1_summary.json"), "w"), indent=1, default=float)
    print(json.dumps({"nmax": {k: {kk: (vv if not isinstance(vv, dict) else {x: y for x, y in vv.items()})
                                    for kk, vv in v.items() if kk.endswith("tg0") or kk == "fit_deep"}
                               for k, v in nmax.items()}, "pred": P}, indent=1, default=lambda x: round(x, 4))[:12000])


if __name__ == "__main__":
    main()
