"""Figures for the V2.3 documents from results/v2.3/*.json.

  python3 scripts/v23/fig23.py
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
R = os.path.join(REPO, "results", "v2.3")
FIG = os.path.join(REPO, "docs", "research", "fig")
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
CLS = {"00": BLUE, "11": ORANGE, "01": AQUA, "10": MAGENTA}
plt.rcParams["svg.fonttype"] = "none"
plt.rcParams["font.family"] = "DejaVu Sans"


def ax_(ax, title, xl, yl):
    ax.set_title(title, loc="left", fontsize=10.5, color=INK)
    ax.set_xlabel(xl, color=INK2, fontsize=9)
    ax.set_ylabel(yl, color=INK2, fontsize=9)
    ax.grid(True, color=GRID, lw=0.8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=INK2, labelsize=8)


def save(fig, name):
    os.makedirs(FIG, exist_ok=True)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, name))
    png = os.environ.get("V23_PNG")
    if png:
        fig.savefig(os.path.join(png, name.replace(".svg", ".png")), dpi=110)
    plt.close(fig)


def fig_phaseA_full(A, key="iplus|16", cmd_i=2):
    r = A["full"].get(key)
    if not r:
        return
    c = next(x for x in r["commands"] if x["i"] == cmd_i)
    ws = np.array(c["w_ns"])
    fig, axs = plt.subplots(1, 3, figsize=(13.5, 3.9), dpi=100)
    for k, v in c["classes"].items():
        lab = f"A,B = {k[0]},{k[1]} ({v['n_cols']} cols)"
        axs[0].fill_between(ws, np.array(v["dmin"]) * 1e3, np.array(v["dmax"]) * 1e3, color=CLS[k], alpha=0.35)
        axs[0].plot(ws, np.array(v["dmin"]) * 1e3, color=CLS[k], lw=1.6, label=lab)
        axs[1].fill_between(ws, np.array(v["cmmin"]) * 1e3, np.array(v["cmmax"]) * 1e3, color=CLS[k], alpha=0.35)
        axs[1].plot(ws, np.array(v["cmmin"]) * 1e3, color=CLS[k], lw=1.6, label=lab)
    for ax in axs[:2]:
        ax.axvline(c["window_asbuilt_ns"], color=INK2, ls="--", lw=1)
        ax.text(c["window_asbuilt_ns"] + 0.01, ax.get_ylim()[1] * 0.92 if ax is axs[1] else 900, "SAE (as built)",
                fontsize=7.5, color=INK2)
    ax_(axs[0], f"D = BL - BLB, {key.replace('|', ' ')}x64 SS, {c['cmd'][:22]}", "window from WL-driver 50 % (ns)",
        "D (mV)")
    ax_(axs[1], "Common mode (BL + BLB) / 2", "window (ns)", "VCM (mV)")
    axs[0].legend(fontsize=7.5, frameon=False, loc="lower left")
    # feasible threshold intervals
    pl, ph = (np.array(x) * 1e3 for x in c["pos_interval"])
    nl, nh = (np.array(x) * 1e3 for x in c["neg_interval"])
    axs[2].fill_between(ws, pl, ph, where=ph > pl, color=ORANGE, alpha=0.3, label="AND threshold T+ interval")
    axs[2].fill_between(ws, nl, nh, where=nh > nl, color=BLUE, alpha=0.3, label="NOR threshold T- interval")
    for g, ls in ((0.075, ":"), (0.149, "--")):
        e = c["earliest_diff_ns"][f"{g * 1e3:.0f}"]
        if e is not None:
            axs[2].axvline(e, color=INK, ls=ls, lw=1, label=f"earliest, G = {g * 1e3:.0f} mV: {e:.2f} ns")
    axs[2].axvline(c["window_asbuilt_ns"], color=INK2, ls="--", lw=1)
    axs[2].set_xlim(0, min(ws[-1], 0.6))
    ax_(axs[2], "Feasible differential thresholds (nominal)", "window (ns)", "threshold (mV)")
    axs[2].legend(fontsize=7, frameon=False, loc="lower left")
    save(fig, f"v23a_diff_{key.replace('|', '_')}x64.svg")


def fig_phaseA_rows(A):
    T = A["traj"]
    fig, axs = plt.subplots(1, 2, figsize=(12.5, 4.0), dpi=100)
    for ax, corner in zip(axs, ("ss", "ff")):
        ns = sorted(r["n"] for k, r in T.items() if r["arch"] == "iplus" and r["corner"] == corner and r["vref_ratio"] == 0.7)
        get = lambda f, n: T[f"iplus|{n}|{corner}|0.7"][f]
        for g, col in (("75", AQUA), ("100", BLUE), ("149", ORANGE)):
            ax.plot(ns, [get("earliest_diff_ns", n)[g] for n in ns], marker="o", color=col, lw=2,
                    label=f"asym. differential, earliest, G = {g} mV")
        ax.plot(ns, [get("earliest_se_ns", n)["149"] for n in ns], marker="s", color=INK2, lw=2, ls="--",
                label="I+ single-ended (Vref 0.70), G = 149 mV")
        ax.plot(ns, [get("latest_cm_ns", n)["0.55"] for n in ns], marker="v", color=MAGENTA, lw=2,
                label="latest: mixed-01 VCM = 0.55 VDD")
        bk = [k for k in T if T[k]["arch"] == "b2" and T[k]["corner"] == corner]
        bn = sorted(T[k]["n"] for k in bk if T[k]["n"] <= 256)
        ax.plot(bn, [T[f"b2|{n}|{corner}|0.7"]["earliest_diff_read_ns"]["149"] for n in bn], marker="d", color=GREEN,
                lw=1.5, label="B2 balanced read, G = 149 mV")
        if corner == "ss":
            ax.axhline(1.03, color=INK2, lw=1, ls=":")
            ax.text(16, 1.06, "I+ as-built window 1.03 ns", fontsize=7.5, color=INK2)
        ax.set_xscale("log", base=2)
        ax.set_xticks(ns)
        ax.set_xticklabels([str(n) for n in ns])
        ax_(ax, f"Pre-sense decision windows vs rows, {corner.upper()} (reduced column, no SA)", "rows",
            "window (ns)")
        ax.legend(fontsize=7, frameon=False, loc="upper left")
    save(fig, "v23a_window_vs_rows.svg")


def main():
    pa = os.path.join(R, "phaseA.json")
    if os.path.exists(pa):
        A = json.load(open(pa))
        fig_phaseA_full(A, "iplus|16")
        fig_phaseA_full(A, "iplus|32")
        fig_phaseA_rows(A)


if __name__ == "__main__":
    main()
