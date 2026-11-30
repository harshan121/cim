"""Completion-timing budget and the before / after timing diagram (no simulation).

  python3 scripts/v21/ctrl/budget21.py -> results/v2.1/ctrl/budget21.json, docs/research/fig/cmd12_timing.svg

Inputs (all measured):
  * results/v2.1/evidence/scale_i21fb_16x64_ss_1.08_-40_rs/waveforms.npz (full array, SS, command 12 events)
  * results/v2.1/ctrl/checker_real21_rerun.json (full array, every capture: settle time vs window end)
  * results/v2.1/ctrl/dep21_<pvt>_{base,tight}.json (reduced 64-column circuit, SS / TT / FF)
For each primitive class: worst valid time after the command's own window end (k = 0), and the number of extra
ticks k needed for (a) valid by the command's OWN window end, (b) valid by the old harness check (window end
+ 10 ticks), each with guard band G. Every extra tick shifts completion by exactly one tick (measured 1:1:
t_lpost 0 / 4 / 8 -> 660 / 460 / 260 ps at SS).
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
R = os.path.join(REPO, "results", "v2.1", "ctrl")
TICK = 50.0
GUARDS = (0, 72, 100)      # ps: none / 10 % of launch->valid (722 ps) / interim 2-tick guard
HARNESS = 10 * TICK


def classes_dep(f):
    r = json.load(open(os.path.join(R, f)))
    out = {}
    for c in r["commands"]:
        if c["reg"] == "wb" or c.get("latest_settle_after_window_ps") is None:
            continue
        k = ("local" if "LOCAL" in c["cmd"] else "sense") + "_" + c["reg"]
        out[k] = max(out.get(k, -1e9), c["latest_settle_after_window_ps"])
    return out


def classes_arr():
    r = json.load(open(os.path.join(R, "checker_real21_rerun.json")))
    out = {}
    for e in r["events"]:
        if e["latest_settle_after_window_ps"] is None:
            continue
        k = ("local" if "LOCAL" in e["op"] else "sense") + "_" + e["reg"]
        out[k] = max(out.get(k, -1e9), e["latest_settle_after_window_ps"])
    return out


def need(x, g, ref):
    return max(0, math.ceil((x + g - ref) / TICK))


def main():
    src = {"array_ss": classes_arr(),
           "reduced_ss": classes_dep("dep21_ss_1.08_-40_base.json"),
           "reduced_ss_tight": classes_dep("dep21_ss_1.08_-40_tight.json"),
           "reduced_tt": classes_dep("dep21_tt_1.2_27_base.json"),
           "reduced_ff": classes_dep("dep21_ff_1.32_125_base.json")}
    worst = {}
    for s in src.values():
        for k, v in s.items():
            cls = k.split("_")[0]
            worst[cls] = max(worst.get(cls, -1e9), v)
    req = {cls: {f"G{g}": {"own_window": need(x, g, 0), "harness_+10": need(x, g, HARNESS)} for g in GUARDS}
           for cls, x in worst.items()}
    m2lite = {f"k4_margin_to_harness_ps": HARNESS + 4 * TICK - worst["local"],
              "k4_margin_to_own_window_ps": 4 * TICK - worst["local"]}
    out = {"tick_ps": TICK, "settle_after_window_ps_k0": src, "worst_ps": worst, "required_ticks": req,
           "m2_lite": m2lite}

    # ---- command 12 events (full array, SS) and the diagram
    z = np.load(os.path.join(REPO, "results/v2.1/evidence/scale_i21fb_16x64_ss_1.08_-40_rs/waveforms.npz"))
    t = z["time"]
    ev = [e for e in json.load(open(os.path.join(R, "checker_real21_rerun.json")))["events"]
          if e["cmd"] == 12 and e["reg"] == "res"][0]
    sw = [x for x in ev["rows"] if x["prev"] != x["new"] and x.get("settle")]
    worst_col = max(sw, key=lambda x: x["settle"])
    c = worst_col["col"]
    t_ws = 31.60e-9                          # window end (code; dependency_root_cause.md 2.1)
    vdd = 1.08
    v_src = z["v_in_ck_res"]
    i0 = np.nonzero((t > 31.3e-9) & (v_src > vdd / 2))[0][0]
    t_launch = t[i0]
    tc = worst_col["tc"]
    t_valid = worst_col["settle"]
    kl = req["local"]["G100"]["own_window"]
    events = {"launch_src_ns": t_launch * 1e9, "clk_at_pin_ns": tc * 1e9, "valid_worst_col_ns": t_valid * 1e9,
              "worst_col": c, "window_end_before_ns": t_ws * 1e9, "harness_check_before_ns": (t_ws + 0.5e-9) * 1e9,
              "window_end_after_ns": (t_ws + kl * TICK * 1e-12) * 1e9, "k_local": kl,
              "tree_ps": (tc - t_launch) * 1e12, "clk_to_valid_ps": (t_valid - tc) * 1e12,
              "overrun_before_ps": (t_valid - t_ws) * 1e12,
              "slack_after_ps": (t_ws + kl * TICK * 1e-12 - t_valid) * 1e12}
    out["cmd12_events"] = events
    json.dump(out, open(os.path.join(R, "budget21.json"), "w"), indent=1, default=float)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    m = (t > 30.7e-9) & (t < 33.6e-9)
    ns = t[m] * 1e9
    rows = [("strobe source (in_ck_res)", z["v_in_ck_res"]), ("clock at pins, group 0", z["v_ck_res_g0"]),
            ("clock at pins, group 3", z["v_ck_res_g3"]), (f"D = r{c} (worst column)", z[f"v_r{c}"]),
            (f"Q = res{c}", z[f"v_res{c}"])]
    fig, ax = plt.subplots(2, 1, figsize=(10, 6.2), sharex=True, gridspec_kw={"height_ratios": [3.2, 1]})
    for n, (lab, v) in enumerate(rows):
        off = (len(rows) - 1 - n) * 1.7
        ax[0].plot(ns, v[m] + off, lw=1.4, color="#1f4e79" if n < 3 else "#7a3e00")
        ax[0].text(30.72, off + 0.75, lab, fontsize=8)
    for x, lab, col in ((t_launch * 1e9, "strobe launch", "#555"), (tc * 1e9, "clock at pin", "#555"),
                        (t_valid * 1e9, "Q valid (10/90)", "#b00"), (t_ws * 1e9, "window end (k=0)", "#000"),
                        (t_ws * 1e9 + 0.5, "harness check (k=0)", "#888"),
                        (events["window_end_after_ns"], f"window end (k={kl})", "#070")):
        for a in ax:
            a.axvline(x, color=col, lw=0.9, ls="--" if "harness" in lab else "-")
        ax[0].text(x + 0.01, 8.2, lab, rotation=90, fontsize=7, va="top", color=col)
    ax[0].set_ylim(-0.2, 8.3)
    ax[0].set_yticks([])
    ax[0].set_title(f"Command 12 (LOCAL RES <- CAR), I+ 16x64 full array, SS 1.08 V -40 C (measured)")
    # budget bars
    y = 0.6
    ax[1].broken_barh([(t_launch * 1e9, (tc - t_launch) * 1e9)], (y, 0.3), color="#5b8bd0")
    ax[1].broken_barh([(tc * 1e9, (t_valid - tc) * 1e9)], (y, 0.3), color="#d08b5b")
    ax[1].text(t_launch * 1e9, y + 0.4, f"tree {events['tree_ps']:.0f} ps", fontsize=8)
    ax[1].text(tc * 1e9 + 0.02, y + 0.4, f"clk->valid {events['clk_to_valid_ps']:.0f} ps", fontsize=8)
    ax[1].broken_barh([(t_ws * 1e9, (t_valid - t_ws) * 1e9)], (0.1, 0.3), color="#b00")
    ax[1].text(t_ws * 1e9 + 0.02, -0.25, f"overrun k=0: +{events['overrun_before_ps']:.0f} ps", fontsize=8, color="#b00")
    ax[1].broken_barh([(t_valid * 1e9, events["slack_after_ps"] / 1e3)], (0.1, 0.3), color="#070")
    ax[1].text(t_valid * 1e9 + 0.02, -0.25 - 0.35, f"slack k={kl}: {events['slack_after_ps']:.0f} ps", fontsize=8,
               color="#070")
    ax[1].set_ylim(-0.8, 1.2)
    ax[1].set_yticks([])
    ax[1].set_xlabel("time (ns)")
    os.makedirs(os.path.join(REPO, "docs", "research", "fig"), exist_ok=True)
    fig.tight_layout()
    fig.savefig(os.path.join(REPO, "docs", "research", "fig", "cmd12_timing.svg"))
    if len(sys.argv) > 1:
        fig.savefig(sys.argv[1], dpi=110)
    print(json.dumps({"worst": worst, "required": req, "m2_lite": m2lite, "cmd12": events}, indent=1, default=float))


if __name__ == "__main__":
    main()
