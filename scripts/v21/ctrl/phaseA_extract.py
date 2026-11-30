"""Control-distribution study, Phase A: timing reconstruction from EXISTING waveforms (no simulation).

  python3 scripts/v21/ctrl/phaseA_extract.py      -> results/v2.1/ctrl/phaseA.json (+ printed tables)

Definitions: propagation delay at 50 % VDD; rise slew 10-90 %, fall slew 90-10 %; pulse width at 50 %.
Receiver-valid for a register output: >= 90 % VDD (logic 1) or <= 10 % VDD (logic 0).
Sources of the ideal control stimulus (in_<net>) are known exactly from the stimulus definition
(PWL, 20 ps edges): only in_ck_res and in_sae1 were saved; ck_car launch times are taken from the
schedule. Tree-internal nodes (trunk taps, local-buffer inputs, cbuf mid-nodes) were not saved in any run.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts", "v21"))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import macro21 as M          # noqa: E402
import scale21               # noqa: E402

EV = os.path.join(REPO, "results", "v2.1", "evidence")


def xings(t, v, lvl, rising):
    s = v - lvl
    idx = np.nonzero((s[:-1] < 0) & (s[1:] >= 0) if rising else (s[:-1] > 0) & (s[1:] <= 0))[0]
    return [t[i] + (t[i + 1] - t[i]) * (lvl - v[i]) / (v[i + 1] - v[i]) for i in idx]


def first_after(lst, t0, t1=None):
    for x in lst:
        if x >= t0 and (t1 is None or x <= t1):
            return x
    return None


def pulses(t, src, leaf, vdd, t0=0.0):
    """Every rising edge of the source: launch, leaf 50 % rise/fall, slews, width, amplitude."""
    out = []
    sr = xings(t, src, vdd / 2, True)
    lr, lf = xings(t, leaf, vdd / 2, True), xings(t, leaf, vdd / 2, False)
    l10r, l90r = xings(t, leaf, 0.1 * vdd, True), xings(t, leaf, 0.9 * vdd, True)
    l90f, l10f = xings(t, leaf, 0.9 * vdd, False), xings(t, leaf, 0.1 * vdd, False)
    sf = xings(t, src, vdd / 2, False)
    for s in sr:
        if s < t0:
            continue
        r = first_after(lr, s, s + 1.5e-9)
        if r is None:
            out.append({"launch_ns": s * 1e9, "leaf_rise": None})
            continue
        f = first_after(lf, r)
        sfa = first_after(sf, s)
        a, b = first_after(l10r, r - 0.5e-9), first_after(l90r, r - 0.5e-9)
        c, d = first_after(l90f, f - 0.5e-9) if f else None, first_after(l10f, f - 0.5e-9) if f else None
        m = (t > r) & (t < (f or r + 0.5e-9))
        out.append({"launch_ns": s * 1e9, "delay_rise_ps": (r - s) * 1e12,
                    "delay_fall_ps": ((f - sfa) * 1e12) if (f and sfa) else None,
                    "slew_rise_10_90_ps": ((b - a) * 1e12) if (a and b) else None,
                    "slew_fall_90_10_ps": ((d - c) * 1e12) if (c and d) else None,
                    "width_src_ps": ((sfa - s) * 1e12) if sfa else None,
                    "width_leaf_ps": ((f - r) * 1e12) if f else None,
                    "vmax_leaf_V": float(v_max(leaf, m)), "leaf_rise_ns": r * 1e9})
    return out


def v_max(v, m):
    return v[m].max() if m.any() else float("nan")


def stats(xs):
    xs = [x for x in xs if x is not None]
    return {"n": len(xs), "min": min(xs), "median": float(np.median(xs)), "max": max(xs)} if xs else None


def main():
    res = {"definitions": __doc__}
    # ---------------- 16 x 64 SS -40 C, partial evidence
    d = os.path.join(EV, "scale_i21fb_16x64_ss_1.08_-40_rs_PARTIAL")
    z = np.load(os.path.join(d, "waveforms.npz"))
    t = z["time"]
    v = lambda n: z[f"v({n})"]
    cfg = M.Cfg(arch="i21fb", rows=16, cols=64, corner="ss", vdd=1.08, temp=-40, t_sa=28, t_dev=26, t_lset=10,
                wl_driver="inv2", group=16, gbuf_wn=2.4, lbuf_wn=2.4, read_single=True)
    vdd, tk = cfg.vdd, cfg.tick
    prog = scale21.program("i21fb", 16, 64)
    j, info = M.job(cfg, prog, M.random_mem(16, 64, seed=7))
    wins, xp, ticks = info["wins"], info["xp"], info["ticks"]
    # ck_res pulses: source in_ck_res -> leaves g0 / g3
    pr = {g: pulses(t, v("in_ck_res"), v(f"ck_res_g{g}"), vdd) for g in (0, 3)}
    for g in (0, 3):
        for p in pr[g]:
            k = int(round(p["launch_ns"] * 1e-9 / tk - 0.2))
            p["cmd"] = next((i for i, (s0, s1) in enumerate(wins) if s0 <= k <= s1), None)
    skew = [abs(a["leaf_rise_ns"] - b["leaf_rise_ns"]) * 1e3 for a, b in zip(pr[0], pr[3])
            if a.get("leaf_rise_ns") and b.get("leaf_rise_ns")]
    # ck_car: launch from the schedule (ideal source), leaves g0 / g3
    car_launch = [k * tk + cfg.edge / 2 for k in range(1, len(ticks)) if ticks[k]["ck_car"] and not ticks[k - 1]["ck_car"]]
    car = {}
    for g in (0, 3):
        lr = xings(t, v(f"ck_car_g{g}"), vdd / 2, True)
        car[g] = [(first_after(lr, s, s + 1.5e-9) - s) * 1e12 for s in car_launch if first_after(lr, s, s + 1.5e-9)]
    res["ss64_tree"] = {
        "ck_res_pulses_g0": pr[0], "ck_res_pulses_g3": pr[3],
        "ck_res_delay_rise_ps": {f"g{g}": stats([p.get("delay_rise_ps") for p in pr[g]]) for g in (0, 3)},
        "ck_res_delay_fall_ps": {f"g{g}": stats([p.get("delay_fall_ps") for p in pr[g]]) for g in (0, 3)},
        "ck_res_slew_rise_ps": {f"g{g}": stats([p.get("slew_rise_10_90_ps") for p in pr[g]]) for g in (0, 3)},
        "ck_res_slew_fall_ps": {f"g{g}": stats([p.get("slew_fall_90_10_ps") for p in pr[g]]) for g in (0, 3)},
        "ck_res_width_leaf_ps": {f"g{g}": stats([p.get("width_leaf_ps") for p in pr[g]]) for g in (0, 3)},
        "ck_res_width_src_ps": stats([p.get("width_src_ps") for p in pr[0]]),
        "ck_res_skew_g0_g3_ps": stats(skew),
        "ck_car_delay_rise_ps": {f"g{g}": stats(car[g]) for g in (0, 3)},
        "unavailable": ["groups 1-2 clocks (not saved)", "trunk taps / local-buffer inputs / cbuf mid-nodes",
                        "ck_tag leaves", "in_ck_car (launch from schedule instead)"]}
    # ---------------- command 12 (LOCAL RES <- CAR) column by column
    i12 = 12
    s0, s1 = wins[i12]
    tw0, tw1 = s0 * tk, (s1 + 1) * tk
    ts_check = (s1 + 10) * tk
    launch = next(p for p in pr[0] if p.get("cmd") == i12)["launch_ns"] * 1e-9
    gold = M.golden(cfg, xp, info["ic_mem"], info["ic_latch"])
    prev_res, new_res = gold[i12 - 1]["res"], gold[i12]["res"]
    cols = []
    t_su, t_h = M.latch_req(cfg)
    for c in range(64):
        g = c // 16
        row = {"col": c, "group": g, "res_before": prev_res[c], "res_after": new_res[c]}
        rr = v(f"r{c}")
        last = [x for x in xings(t, rr, vdd / 2, True) + xings(t, rr, vdd / 2, False) if tw0 - 1e-9 < x < tw1 + 0.6e-9]
        row["r_transitions_ns"] = [x * 1e9 for x in sorted(last)]
        row["r_at_check_V"] = float(np.interp(ts_check, t, rr))
        q = v(f"res{c}")
        if g in (0, 3):
            tc = first_after(xings(t, v(f"ck_res_g{g}"), vdd / 2, True), tw0)
            row["clk_leaf_ns"] = tc * 1e9
            before = [x for x in last if x <= tc]
            row["data_to_clk_sep_ps"] = (tc - before[-1]) * 1e12 if before else None
            if prev_res[c] != new_res[c]:
                rising = new_res[c] == 1
                q50 = first_after(xings(t, q, vdd / 2, rising), tc)
                qv = first_after(xings(t, q, (0.9 if rising else 0.1) * vdd, rising), tc)
                row.update({"switch": "0->1" if rising else "1->0", "clk_to_q50_ps": (q50 - tc) * 1e12,
                            "clk_to_valid_ps": (qv - tc) * 1e12, "valid_ns": qv * 1e9})
        else:
            row["timing"] = "clock not saved: no clk-to-Q (not extrapolated)"
            if prev_res[c] != new_res[c]:
                rising = new_res[c] == 1
                qv = first_after(xings(t, q, (0.9 if rising else 0.1) * vdd, rising), tw0)
                row.update({"switch": "0->1" if rising else "1->0", "valid_ns": qv * 1e9 if qv else None})
        row["q_at_check_V"] = float(np.interp(ts_check, t, q))
        cols.append(row)
    sw = [c for c in cols if "switch" in c]
    meas = [c for c in sw if "clk_to_q50_ps" in c]
    res["cmd12"] = {
        "window_ns": [tw0 * 1e9, tw1 * 1e9], "check_ns": ts_check * 1e9, "launch_ns": launch * 1e9,
        "select_change_ns": tw0 * 1e9, "strobe_tick_offset_from_start": int(round(launch / tk - s0)),
        "ticks": {"decode": 3, "t_lset": cfg.t_lset, "strobe": 1, "resp": 1, "total": s1 - s0 + 1},
        "t_setup_char_ps": t_su * 1e12, "t_hold_char_ps": t_h * 1e12,
        "n_switching": len(sw), "n_rising": sum(c["switch"] == "0->1" for c in sw),
        "n_falling": sum(c["switch"] == "1->0" for c in sw),
        "clk_leaf_ns": stats([c.get("clk_leaf_ns") for c in cols]),
        "data_to_clk_sep_ps": stats([c.get("data_to_clk_sep_ps") for c in cols]),
        "clk_to_q50_ps": {"0->1": stats([c["clk_to_q50_ps"] for c in meas if c["switch"] == "0->1"]),
                          "1->0": stats([c["clk_to_q50_ps"] for c in meas if c["switch"] == "1->0"])},
        "clk_to_valid_ps": {"0->1": stats([c["clk_to_valid_ps"] for c in meas if c["switch"] == "0->1"]),
                            "1->0": stats([c["clk_to_valid_ps"] for c in meas if c["switch"] == "1->0"])},
        "valid_all_switching_ns": stats([c.get("valid_ns") for c in sw]),
        "columns": cols}
    # earliest dependent use of RES after command 12: WB (writes RES) and OPR (A = RES)
    dep = []
    for i in range(i12 + 1, len(xp)):
        op = xp[i][0]
        if op in ("WB", "OPR"):
            a0, a1 = wins[i]
            if op == "WB":   # write data driven from RES while aen (WWL) is high: first aen tick
                k = next(k for k in range(a0, a1 + 1) if ticks[k]["aen"])
                what = "WB: write drivers driven from RES; first WWL (aen) tick"
            else:
                k = a0
                what = "OPR: RES selected as operand A from command start"
            dep.append({"cmd": i, "op": str(xp[i]), "use_ns": k * tk * 1e9, "what": what})
            break
    res["cmd12"]["first_dependent_use"] = dep
    res["cmd12"]["next_cmd"] = {"cmd": i12 + 1, "op": str(xp[i12 + 1]), "start_ns": wins[i12 + 1][0] * tk * 1e9}
    # ---------------- existing scaling evidence (ck_res source -> leaf, rising)
    scal = {}
    for name in ("scale_i21fb_16x8_tt_1.2_27_rs", "scale_i21fb_16x16_tt_1.2_27_rs", "scale_i21fb_16x32_tt_1.2_27_rs",
                 "scr_i21fb_tt_1.2_27_tuned", "scr_i21fb_ss_1.08_-40_tuned", "scr_i21fb_ss_1.08_-40_pvt"):
        f = os.path.join(EV, name, "waveforms.npz")
        if not os.path.exists(f):
            scal[name] = "waveforms not available"
            continue
        z0 = np.load(f)
        zz = {(k if k.startswith("v(") or k == "time" else "v(" + k[2:] + ")" if k.startswith("v_") else k): z0[k]
              for k in z0.keys()}
        meta = json.load(open(os.path.join(EV, name, "meta.json")))
        cf = meta["cfg"]
        leaves = sorted(k for k in zz.keys() if k.startswith("v(ck_res"))
        vd = cf["vdd"]
        row = {"cols": cf["cols"], "group": cf.get("group"), "virtual_cols": cf.get("virtual_cols"),
               "corner": cf["corner"], "vdd": vd, "temp": cf["temp"], "gbuf_wn": cf.get("gbuf_wn"),
               "lbuf_wn": cf.get("lbuf_wn"), "leaves": leaves}
        for lf in leaves:
            pp = pulses(zz["time"], zz["v(in_ck_res)"], zz[lf], vd)
            row[lf] = {"delay_rise_ps": stats([p.get("delay_rise_ps") for p in pp]),
                       "slew_rise_ps": stats([p.get("slew_rise_10_90_ps") for p in pp]),
                       "width_leaf_ps": stats([p.get("width_leaf_ps") for p in pp])}
        scal[name] = row
    res["scaling_existing"] = scal
    os.makedirs(os.path.join(REPO, "results", "v2.1", "ctrl"), exist_ok=True)
    json.dump(res, open(os.path.join(REPO, "results", "v2.1", "ctrl", "phaseA.json"), "w"), indent=1, default=float)
    T = res["ss64_tree"]
    C12 = res["cmd12"]
    print("SS64 ck_res rise delay", T["ck_res_delay_rise_ps"], "\n fall", T["ck_res_delay_fall_ps"],
          "\n slew r", T["ck_res_slew_rise_ps"], "\n slew f", T["ck_res_slew_fall_ps"], "\n width leaf",
          T["ck_res_width_leaf_ps"], "src", T["ck_res_width_src_ps"], "\n skew", T["ck_res_skew_g0_g3_ps"],
          "\n ck_car rise", T["ck_car_delay_rise_ps"])
    print("CMD12", {k: C12[k] for k in C12 if k != "columns"})
    for k, r in scal.items():
        print(k, r if isinstance(r, str) else {kk: (vv["delay_rise_ps"]["median"], vv["slew_rise_ps"]["median"]) if isinstance(vv, dict) and vv.get("delay_rise_ps") else vv for kk, vv in r.items() if kk.startswith("v(") or kk in ("cols", "group", "virtual_cols", "corner", "gbuf_wn")})


if __name__ == "__main__":
    main()
