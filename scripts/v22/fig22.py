"""Figures for docs/research/v22_sensing_experimental_validation.md from results/v2.2/*.json.

  python3 scripts/v22/fig22.py   [V22_PNG=<dir> for raster previews]
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
R = os.path.join(REPO, "results", "v2.2")
FIG = os.path.join(REPO, "docs", "research", "fig")
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
NS = (16, 32, 64, 128, 256, 512)
plt.rcParams["svg.fonttype"] = "none"
plt.rcParams["font.family"] = "DejaVu Sans"
MK = dict(lw=2, ms=7, marker="o")


def ax_(title, xl, yl, logx=False, size=(6.4, 3.9), ax=None, fig=None):
    if ax is None:
        fig, ax = plt.subplots(figsize=size, dpi=100)
    ax.set_title(title, loc="left", fontsize=10.5, color=INK)
    ax.set_xlabel(xl, color=INK2, fontsize=9)
    ax.set_ylabel(yl, color=INK2, fontsize=9)
    if logx:
        ax.set_xscale("log", base=2)
        ax.set_xticks(NS)
        ax.set_xticklabels([str(n) for n in NS])
    ax.grid(True, color=GRID, lw=0.8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=INK2, labelsize=8)
    return fig, ax


def save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, name), format="svg")
    if os.environ.get("V22_PNG"):
        fig.savefig(os.path.join(os.environ["V22_PNG"], name.replace(".svg", ".png")), format="png")
    plt.close(fig)


def load(n):
    p = os.path.join(R, n)
    return json.load(open(p)) if os.path.exists(p) else None


def fig_e3():
    """E3 (continuation): measured guarded w_min (markers) and trajectory w149 (lines) against rows; margins."""
    e3 = load("e3_rows.json")
    if not e3 or "rows" not in e3:
        return
    W = e3["windows"]
    rows = e3["rows"]
    fig, axs = plt.subplots(1, 3, figsize=(11.5, 3.9), dpi=100, sharey=True)
    for ax, c in zip(axs, ("ss", "tt", "ff")):
        ax_(f"{c.upper()}", "rows per bitline", "window (ns)" if c == "ss" else "", ax=ax, fig=fig)
        for a, col, lab in (("iplus", ORANGE, "I+"), ("b2", BLUE, "B2")):
            rs = sorted((r["n"], r) for k, r in rows.items() if r["arch"] == a and r["corner"] == c)
            xs = [n for n, r in rs if r["guarded"]["w_min_ns"]]
            ax.plot(xs, [r["guarded"]["w_min_ns"] for n, r in rs if r["guarded"]["w_min_ns"]], ls="none",
                    marker="o", ms=7, color=col, label=f"{lab} guarded w_min (measured)")
            xf = [n for n, r in rs if r["guarded"]["w_min_ns"] is None and r["guarded"]["w_fail_ns"]]
            ax.plot(xf, [r["guarded"]["w_fail_ns"] for n, r in rs if r["n"] in xf], ls="none", marker="^", ms=7,
                    mfc="none", color=col)
            xt = [n for n, r in rs if r.get("w149_traj_ns")]
            ax.plot(xt, [r["w149_traj_ns"] for n, r in rs if r.get("w149_traj_ns")], color=col, lw=1.5,
                    label=f"{lab} trajectory w149")
            ax.axhline(W[a][c], color=col, lw=1, ls="--")
        ax.text(10, W["iplus"][c] + 0.03, "I+ as built", fontsize=7.5, color=INK2)
        ax.text(10, W["b2"][c] + 0.03, "B2 as built", fontsize=7.5, color=INK2)
        ax.set_xlim(0, 530)
    axs[0].legend(frameon=False, fontsize=7.5, loc="upper left", bbox_to_anchor=(0.0, 0.88))
    fig.suptitle("E3: development window needed for a correct decision with a 149 mV adverse offset (foundry coupling)",
                 x=0.01, ha="left", fontsize=10.5, color=INK)
    save(fig, "v22e_wmin_vs_rows.svg")
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.8), dpi=100, sharey=True)
    for ax, c in zip(axs, ("ss", "ff")):
        ax_(f"Worst SA input at the as-built window, {c.upper()} (vos = 0)", "rows per bitline",
            "SA input (mV)" if c == "ss" else "", ax=ax, fig=fig)
        for a, col, lab in (("iplus", ORANGE, "I+"), ("b2", BLUE, "B2")):
            rs = sorted((r["n"], r) for r in rows.values() if r["arch"] == a and r["corner"] == c and r.get("signal"))
            ax.plot([n for n, _ in rs], [r["signal"]["pre_sense_min_mV"] for _, r in rs], color=col,
                    label=f"{lab} pre-sense", **MK)
            ax.plot([n for n, _ in rs], [r["signal"]["dyn_min_mV"] for _, r in rs], color=col, lw=1.5, ls="--",
                    marker="s", ms=5, mfc="none", label=f"{lab} during regeneration")
        ax.axhline(149, color=INK2, lw=1, ls=":")
        ax.axhline(0, color=INK, lw=0.8)
        ax.text(500, 160, "149 mV guard", fontsize=8, color=INK2, ha="right")
    axs[0].legend(frameon=False, fontsize=7.5)
    save(fig, "v22e_margin_vs_rows.svg")


def fig_e2():
    e2 = load("e2_vref.json")
    if not e2 or "results" not in e2:
        return
    r = e2["results"]
    vs = sorted({float(k.split("|")[1]) for k in r if k.count("|") == 2 and k.endswith("nmax")})
    fig, ax = ax_("E2: I+ rows inside the as-built window vs reference (149 mV guard)", "Vref / VDD",
                  "rows per bitline (N_max)", size=(6.8, 3.9))
    for c, col in (("ss", ORANGE), ("ff", AQUA)):
        y = [r.get(f"{c}|{v}|nmax", {}).get("n_max_guarded") for v in vs]
        yp = [r.get(f"{c}|{v}|nmax", {}).get("n_max_projected") for v in vs]
        ax.plot([v for v, x in zip(vs, y) if x], [x for x in y if x], color=col, label=f"{c.upper()} measured (guarded)",
                **MK)
        ax.plot([v for v, x in zip(vs, yp) if x], [x for x in yp if x], color=col, lw=1.2, ls="--",
                label=f"{c.upper()} trajectory projection")
    ax.plot([0.70, 0.80, 0.86], [139, 186, 230], ls="none", marker="x", ms=8, color=INK2,
            label="root-cause prediction (SS)")
    ax.legend(frameon=False, fontsize=7.5)
    save(fig, "v22e_vref_rows.svg")


def fig_e1():
    e1 = load("e1_coupling.json")
    if not e1:
        return
    cases = e1["cases"]
    scen = ["quiet", "cell_both", "cell_left", "fall_late_both", "fall_late_left", "fall_regen_left",
            "rise_early_both", "rise_late_left"]
    cps = [("none", INK2), ("foundry", BLUE), ("unshielded", YELLOW), ("minpitch", ORANGE)]
    archs = [a for a in ("iplus", "b2") if any(r["arch"] == a for r in cases)]
    fig, axs = plt.subplots(1, len(archs), figsize=(6.8 * len(archs), 4.3), dpi=100, sharey=True, squeeze=False)
    axs = axs[0]
    for ax, a in zip(axs, archs):
        ax_(("I+" if a == "iplus" else "B2") + ", 128 rows, SS, as-built window (E1)", "", "worst dynamic SA input (V)",
            ax=ax, fig=fig)
        for j, (cp, col) in enumerate(cps):
            xs, ys = [], []
            for i, s in enumerate(scen):
                rs = [r for r in cases if r["arch"] == a and r["n"] == 128 and r["corner"] == "ss" and r["coupling"] == cp
                      and r["scenario"] == s and r["vos"] == 0.0]
                if not rs:
                    continue
                keys = ("sa1", "sa2") if a == "iplus" else ("sa",)
                ys.append(min(r[k]["dyn_min_V"] for r in rs for k in keys))
                xs.append(i + (j - 1.5) * 0.17)
            ax.plot(xs, ys, ls="none", marker="o", ms=7, color=col, label=cp)
        ax.set_ylim(-0.25, None)
        ax.set_xticks(range(len(scen)))
        ax.set_xticklabels(scen, rotation=35, ha="right", fontsize=7.5)
        ax.axhline(0.149, color=INK2, lw=1, ls="--")
        ax.axhline(0.0, color=INK, lw=0.8)
        ax.text(len(scen) - 0.6, 0.16, "149 mV guard", fontsize=8, color=INK2, ha="right")
    axs[0].legend(frameon=False, fontsize=8, title="coupling set", title_fontsize=8, loc="lower left")
    save(fig, "v22e_coupling.svg")


def fig_waves():
    wv = load("waves.json")
    if not wv:
        return
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.9), dpi=100, sharey=True)
    for ax, a in zip(axs, ("iplus", "b2")):
        ax_(("I+" if a == "iplus" else "B2") + ": bitlines and SA input around SAE, SS, foundry coupling",
            "time from WL-driver input (ns)", "V", ax=ax, fig=fig)
        cols = {16: BLUE, 128: AQUA, 256: ORANGE}
        for r in wv:
            if r["arch"] != a or r["coupling"] != "foundry" or r["agg_l"] != "quiet" or r["vref_ratio"] != 0.7:
                continue
            if (a == "iplus" and (r["a"], r["b"]) != (1, 1)) or (a == "b2" and r["a"] != 1):
                continue
            w = r["wave"]
            col = cols.get(r["n"])
            if not col:
                continue
            ax.plot(w["t_ns"], w["v(bl)"], color=col, lw=1.8, label=f"{r['n']} rows: BL")
            ax.plot(w["t_ns"], w["v(blb)"], color=col, lw=1.2, ls=":")
            if a == "iplus":
                ax.plot(w["t_ns"], w["v(vref_c)"], color=col, lw=1, ls="--")
        ax.legend(frameon=False, fontsize=7.5, loc="lower left")
    save(fig, "v22e_waves.svg")


def fig_e4():
    e4 = load("e4_standby.json")
    if not e4:
        return
    g = {(r["arch"], r["n"], r["corner"], r["pre_on"]): r for r in e4["results"]}
    orgs = [("B2 1x256", "b2", 256, 1), ("I+ 1x256", "iplus", 256, 1), ("I+ 2x128", "iplus", 128, 2), ("I+ 4x64", "iplus", 64, 4)]
    blocks = [("cells", ["Vcell"], BLUE), ("bitline precharge", ["Vpre"], AQUA), ("row drivers", ["Vwl"], YELLOW),
              ("registers", ["Vlat"], MAGENTA), ("logic / carry / SA / write / Vref", ["Vlog", "Vcar", "Vsa", "Vwc", "Vddw", "Vref"], ORANGE)]
    fig, ax = ax_("E4: standby power of 16 kb (64 lanes), FF 1.32 V 125 C, precharge held on", "", "uW")
    bottom = [0.0] * len(orgs)
    for lab, rails, col in blocks:
        vals = [k * sum(g[(a, n, "ff", True)]["bank_uW"][r] for r in rails) for _, a, n, k in orgs]
        ax.bar([o[0] for o in orgs], vals, bottom=bottom, color=col, label=lab, width=0.55, edgecolor="white", linewidth=1.5)
        bottom = [b + v for b, v in zip(bottom, vals)]
    for i, b in enumerate(bottom):
        ax.text(i, b + 4, f"{b:.0f}", ha="center", fontsize=9, color=INK)
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, fontsize=7.5, loc="upper left")
    save(fig, "v22e_standby.svg")


def fig_duty():
    an = load("ana22.json")
    if not an or "duty_energy_ratio" not in an.get("capacity", {}):
        return
    cur = an["capacity"]["duty_energy_ratio"]
    fig, ax = ax_("Energy per workload, I+ / B2 1x256, vs duty cycle (geomean of 42 workloads)", "duty cycle",
                  "energy ratio I+ / B2")
    ax.set_xscale("log")
    for name, col in (("I+_1x256", BLUE), ("I+_2x128", AQUA), ("I+_4x64", ORANGE)):
        for corner, ls in (("ff", "-"), ("tt", "--")):
            ds = sorted({float(k.split("|")[1]) for k in cur if k.startswith(corner)})
            ys = [cur[f"{corner}|{d}"].get(name) for d in ds]
            ax.plot(ds, ys, color=col, ls=ls, lw=2, marker="o", ms=5, label=f"{name.replace('_', ' ')} {corner.upper()}")
    ax.axhline(1.0, color=INK2, lw=1)
    ax.legend(frameon=False, fontsize=7.5, ncol=2)
    save(fig, "v22e_duty.svg")


if __name__ == "__main__":
    for f in (fig_e3, fig_e2, fig_e1, fig_waves, fig_e4, fig_duty):
        f()
