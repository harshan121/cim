"""V2.3 freeze: timing diagrams of the frozen A2 macro from the stored verification waveforms (wave23.py).

Each figure is one command (or fused pair) of the verify23 program, cut from the transistor-level run of the
frozen circuit (64 rows x 4 columns + 60 virtual WL columns, W5, frozen schedule). Panels: control nets (at the
column, after the control buffers) and far-end wordlines; bitlines of two columns with their local Vref; column
datapath and state. Measured phase times are written to results/v2.3/fig23w_<corner>.json.
  python3 scripts/v23/fig23w.py [corner]  -> docs/research/fig/v23_t_<name>.svg
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
R = os.path.join(REPO, "results", "v2.3")
FIG = os.path.join(REPO, "docs", "research", "fig")
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
C = ["#257de0", "#f47230", "#00b894", "#ee7fac", "#f2a600", "#008a17", "#7b61ff", "#8c564b"]
plt.rcParams["svg.fonttype"] = "none"
plt.rcParams["font.family"] = "DejaVu Sans"

# (name, title, first command index, last command index, rows (wl / wlr far ends), columns, dest row)
DIAGRAMS = [
    ("write", "WRITE row 5 (unmasked) — normal SRAM write", 0, 0, [("wl", 5), ("wlr", 5)], (0, 1), 5),
    ("read", "READ row 17 → response data (external read, not fused)", 24, 24, [("wl", 17), ("wlr", 17)], (0, 1), None),
    ("op_logic_fused", "OP AND rows 0, 63 → row 10: Boolean sense + fused write", 2, 3, [("wl", 0), ("wlr", 63), ("wl", 10)], (0, 3), 10),
    ("op_add_fused", "OP ADD rows 0, 63 → row 13 (CAR = 0): arithmetic sense + fused write", 9, 10, [("wl", 0), ("wlr", 63), ("wl", 13)], (1, 3), 13),
    ("carry_chain", "carry propagation: ADD 0 + 63 → 13, then ADD 5 + 6 → 14 with the carry", 9, 12, [("wl", 0), ("wlr", 63), ("wl", 5), ("wlr", 6)], (1, 3), 14),
    ("conditional_wb", "READ row 63 → row 17 under TAG (conditional writeback)", 20, 21, [("wl", 63), ("wlr", 63), ("wl", 17)], (0, 2), 17),
    ("local_store_car", "LOCAL CAR ← 1, then CAR → row 16 (LOCAL RES ← CAR + fused write)", 17, 18, [("wl", 16), ("wlr", 16)], (0, 2), 16),
]


def load(corner):
    z = np.load(os.path.join(R, "waves", f"wave23_{corner}.npz"))
    return {k: z[k] for k in z.files}


def edges(t, x, thr, rising, t0, t1):
    m = (t >= t0) & (t <= t1)
    tt, xx = t[m], x[m]
    s = (xx[:-1] < thr) & (xx[1:] >= thr) if rising else (xx[:-1] > thr) & (xx[1:] <= thr)
    out = []
    for j in np.nonzero(s)[0]:
        out.append(float(tt[j] + (thr - xx[j]) * (tt[j + 1] - tt[j]) / (xx[j + 1] - xx[j])))
    return out


def plot(w, name, title, i0, i1, wls, cols, dest, corner, meas):
    wins = w["windows"]
    tick, vdd = float(w["tick"]), float(w["vdd"])
    t0, t1 = wins[i0][0] * tick, (wins[i1][1] + 1) * tick
    t = w["time"]
    m = (t >= t0 - 0.2e-9) & (t <= t1 + 0.2e-9)
    tn = (t[m] - t0) * 1e9
    fig, axs = plt.subplots(3, 1, figsize=(10, 9.2), sharex=True, gridspec_kw={"height_ratios": [1.5, 1, 1.2]})
    # (a) control + WL far ends (stacked digital-style traces)
    sig = [("pre (pchb̄)", "v(pchb)", True), ("enable aen", "v(aen)", False), ("enable ben", "v(ben)", False)]
    sig += [(f"{p}{r} far end", f"v({p}{r}_v)", False) for p, r in wls]
    sig += [("sae1", "v(sae1)", False), ("ck_res", "v(ck_res)", False), ("ck_car", "v(ck_car)", False),
            ("ck_tag", "v(ck_tag)", False), ("web", "v(web)", False), (f"wen{cols[0]}", f"v(wen{cols[0]})", False)]
    sig = [s for s in sig if s[1] in w]
    ax = axs[0]
    for k, (lab, key, inv) in enumerate(sig):
        y = w[key][m] / vdd
        off = (len(sig) - 1 - k) * 1.25
        ax.plot(tn, y + off, color=C[k % len(C)], lw=1.2)
        ax.text(-0.25, off + 0.3, lab, ha="right", va="center", fontsize=8, color=INK)
    ax.set_yticks([])
    ax.set_title(f"{title}  ({corner.upper()}, {vdd:.2f} V)", loc="left", fontsize=10.5, color=INK)
    # (b) bitlines vs Vref
    ax = axs[1]
    for j, c in enumerate(cols):
        ax.plot(tn, w[f"v(bl{c})"][m], color=C[2 * j], lw=1.3, label=f"bl{c}")
        ax.plot(tn, w[f"v(blb{c})"][m], color=C[2 * j + 1], lw=1.3, ls="--", label=f"blb{c}")
        ax.plot(tn, w[f"v(vref{c})"][m], color=INK2, lw=0.8, ls=":", label="Vref" if j == 0 else None)
    ax.set_ylabel("V", color=INK2)
    ax.legend(fontsize=7.5, ncol=5, loc="lower right", frameon=False)
    # (c) column datapath + state
    ax = axs[2]
    st = [(f"sa1o{cols[0]}", f"v(xu{cols[0]}.sa1o)"), (f"sa2o{cols[0]}", f"v(xu{cols[0]}.sa2o)"),
          (f"f{cols[0]}", f"v(f{cols[0]})"), (f"r{cols[0]}", f"v(r{cols[0]})"), (f"RES{cols[0]}", f"v(res{cols[0]})"),
          (f"CAR{cols[0]}", f"v(car{cols[0]})"), (f"TAG{cols[0]}", f"v(tag{cols[0]})")]
    if dest is not None:
        st += [(f"q{dest}_{c}", f"v(q{dest}_{c})") for c in cols]
    st = [s for s in st if s[1] in w]
    for k, (lab, key) in enumerate(st):
        off = (len(st) - 1 - k) * 1.25
        ax.plot(tn, w[key][m] / vdd + off, color=C[k % len(C)], lw=1.2)
        ax.text(-0.25, off + 0.3, lab, ha="right", va="center", fontsize=8, color=INK)
    ax.set_yticks([])
    ax.set_xlabel("time from command start (ns); dotted lines: command / part boundaries", color=INK2)
    for a in axs:
        for i in range(i0, i1 + 2):
            x = ((wins[i][0] if i <= i1 else wins[i1][1] + 1) * tick - t0) * 1e9
            a.axvline(x, color=INK2, lw=0.6, ls=":")
        a.grid(True, color=GRID, lw=0.6)
        for s in ("top", "right"):
            a.spines[s].set_visible(False)
    import textwrap
    txt = "\n".join(textwrap.wrap("measured: " + "; ".join(f"{k} {v}" for k, v in meas.items()), 150))
    fig.text(0.01, 0.005, txt, fontsize=7.5, color=INK2, va="bottom")
    fig.tight_layout(rect=(0.06, 0.06, 1, 1))
    fig.savefig(os.path.join(FIG, f"v23_t_{name}.svg"))
    plt.close(fig)


def measure(w, i0, i1, wls):
    wins = w["windows"]
    tick, vdd = float(w["tick"]), float(w["vdd"])
    t0, t1 = wins[i0][0] * tick, (wins[i1][1] + 1) * tick
    t = w["time"]
    r = {"window_ns": round((t1 - t0) * 1e9, 2)}
    sae = edges(t, w["v(sae1)"], vdd / 2, True, t0, t1)
    en_off = edges(t, w["v(aen)"], vdd / 2, False, t0, t1)
    en_on = edges(t, w["v(aen)"], vdd / 2, True, t0, t1)
    for p, row in wls:
        k = f"v({p}{row}_v)"
        on = edges(t, w[k], vdd / 2, True, t0, t1)
        off = edges(t, w[k], vdd / 2, False, t0, t1)
        if on and en_on:
            r[f"{p}{row} far on after enable (ps)"] = round((on[0] - en_on[0]) * 1e12)
        if off and en_off:
            r[f"{p}{row} far off after enable (ps)"] = round((off[0] - en_off[0]) * 1e12)
        if sae:
            r[f"{p}{row} at SAE (mV)"] = round(float(np.interp(sae[0], t, w[k])) * 1e3, 1)
    if sae and en_off:
        r["enable off → SAE (ps)"] = round((sae[0] - en_off[0]) * 1e12)
    if sae:
        r["min |line − Vref| at SAE (mV)"] = round(min(
            min(abs(float(np.interp(sae[0], t, w[f"v(bl{c})"])) - float(np.interp(sae[0], t, w[f"v(vref{c})"]))),
                abs(float(np.interp(sae[0], t, w[f"v(blb{c})"])) - float(np.interp(sae[0], t, w[f"v(vref{c})"]))))
            for c in range(4)) * 1e3, 1)
    return r


def main():
    corner = sys.argv[1] if len(sys.argv) > 1 else "tt"
    w = load(corner)
    os.makedirs(FIG, exist_ok=True)
    allm = {}
    for name, title, i0, i1, wls, cols, dest in DIAGRAMS:
        meas = measure(w, i0, i1, wls)
        allm[name] = meas
        plot(w, name if corner == "tt" else f"{name}_{corner}", title, i0, i1, wls, cols, dest, corner, meas)
    json.dump(allm, open(os.path.join(R, f"fig23w_{corner}.json"), "w"), indent=1)
    print(json.dumps(allm, indent=1))


if __name__ == "__main__":
    main()
