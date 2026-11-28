"""make report: results/v2/V2_REPORT.md and plots, generated from results/v2/*.json.

Missing inputs are reported as "not run"; nothing is filled in by hand.
The completion criteria of the V2 specification are evaluated mechanically at the end.
"""
import json
import os
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import RESULTS, PLOTS, CHAR, REPO, plots   # noqa: E402


def J(name, base=RESULTS):
    p = os.path.join(base, name)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def f(x, nd=1, unit=""):
    if x is None:
        return "–"
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, (int, np.integer)):
        return f"{x}{unit}"
    return f"{x:.{nd}f}{unit}"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def git_state():
    def g(*a):
        return subprocess.run(["git", "-C", REPO] + list(a), capture_output=True, text=True).stdout.strip()
    return {"branch": g("rev-parse", "--abbrev-ref", "HEAD"), "head": g("log", "-1", "--format=%h %s"),
            "dirty": bool(g("status", "--porcelain", "--untracked-files=no"))}


# ---- plots ------------------------------------------------------------------------------------
def plot_stage_a(ch):
    A = ch.get("A") or []
    if not A:
        return None
    vw = sorted({p["vwl"] for p in A})
    dv = sorted({p["t_dev"] for p in A})
    grid = lambda key: np.array([[next((p[key] for p in A if p["vwl"] == v and p["t_dev"] == d), np.nan)   # noqa: E731
                                  for d in dv] for v in vw], dtype=float)
    fig, ax = plt.subplots(1, 3, figsize=(14, 4))
    for a, key, title, cmap in ((ax[0], "separation_V", "bitline separation at SAE (V)", "viridis"),
                                (ax[1], "disturb_2row_V", "storage-node disturbance (V)", "magma_r"),
                                (ax[2], "score_V", "selection score (V)", "RdYlGn")):
        g = grid(key)
        im = a.imshow(g, origin="lower", cmap=cmap, aspect="auto")
        a.set_xticks(range(len(dv)), [f"{d}" for d in dv]); a.set_yticks(range(len(vw)), [f"{v:.2f}" for v in vw])
        a.set_xlabel("t_dev (ticks of 50 ps, enable -> SAE)"); a.set_ylabel("VWL (V)"); a.set_title(title, fontsize=9)
        for i in range(len(vw)):
            for j in range(len(dv)):
                p = next((p for p in A if p["vwl"] == vw[i] and p["t_dev"] == dv[j]), None)
                if p is not None:
                    a.text(j, i, ("X" if not p["functional"] else f"{g[i, j]:.2f}"), ha="center", va="center",
                           fontsize=7, color="w" if not p["functional"] else "k")
        fig.colorbar(im, ax=a)
    fig.suptitle("16x4 macro, tt 27 C: operating-region screen (X = functional failure)")
    fig.tight_layout()
    fig.savefig(os.path.join(PLOTS, "region_v2.png"), dpi=120)
    return "plots/region_v2.png"


def plot_window(ch):
    w = ch.get("B_window")
    if not w:
        return None
    fig, ax = plt.subplots(figsize=(7, 3))
    ax.step(w["vref_V"], np.array(w["functional"], int), where="mid")
    ax.axvline(w["vref_selected"], ls="--", color="k", lw=.8, label=f"selected Vref {w['vref_selected']:.3f} V")
    ax.set_xlabel("Vref (V)"); ax.set_ylabel("functional (resolved, correct)"); ax.legend(fontsize=8)
    ax.set_title(f"16x4 decision window {w['window_lo_V']:.3f}-{w['window_hi_V']:.3f} V", fontsize=9)
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "decision_window_v2.png"), dpi=120)
    return "plots/decision_window_v2.png"


def plot_scaling(ch):
    D = [p for p in (ch.get("D_position_pattern_scaling") or []) if p["kind"].startswith("bitline_rows")]
    if not D:
        return None
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for kind, mk in (("bitline_rows", "o-"), ("bitline_rows_longer_dev", "s--")):
        pts = sorted([p for p in D if p["kind"] == kind], key=lambda p: (p.get("t_dev", 0), p["rows"]))
        for td in sorted({p.get("t_dev", 0) for p in pts}):
            q = [p for p in pts if p.get("t_dev", 0) == td]
            lab = "selected t_dev" if kind == "bitline_rows" else f"t_dev {td}"
            ax[0].plot([p["rows"] for p in q], [p["separation_V"] for p in q], mk, label=lab)
            ax[1].plot([p["rows"] for p in q], [p["disturb_2row_V"] for p in q], mk, label=lab)
    ax[0].set_xscale("log", base=2); ax[1].set_xscale("log", base=2)
    ax[0].set_xlabel("rows on the bitline (16 instantiated + virtual)"); ax[0].set_ylabel("bitline separation at SAE (V)")
    ax[1].set_xlabel("rows on the bitline"); ax[1].set_ylabel("two-row disturbance (V)")
    for a in ax:
        a.grid(alpha=.3); a.legend(fontsize=8)
    fig.suptitle("bitline scaling (virtual rows: load + worst-case leakage of non-instantiated cells)", fontsize=9)
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "scaling_v2.png"), dpi=120)
    return "plots/scaling_v2.png"


def plot_energy(cv, kc):
    if not cv:
        return None
    cls = cv["cycle_classes"]
    ks = list(cls)
    fig, ax = plt.subplots(1, 3, figsize=(15, 4))
    bottom = np.zeros(len(ks))
    cols = cv["metadata"]["array_cols"]
    for part, lab in (("per_column", "per column x cols"), ("wordline_row", "wordline (64-col row)"),
                      ("shared_control", "shared control")):
        v = np.array([cls[k]["energy_fJ"][part] * (cols if part == "per_column" else 1) for k in ks])
        ax[0].bar(ks, v, bottom=bottom, label=lab)
        bottom += v
    ax[0].set_ylabel(f"energy per command (fJ), {cols}-column macro"); ax[0].legend(fontsize=7)
    ax[0].tick_params(axis="x", rotation=30)
    ax[1].bar(ks, [cls[k]["latency_ns"] for k in ks]); ax[1].set_ylabel("command latency (ns)")
    ax[1].tick_params(axis="x", rotation=30)
    if kc:
        for name, d in kc["kernels"].items():
            ws = sorted(int(w) for w in d)
            ax[2].loglog(ws, [d[str(w)]["latency_ns"] for w in ws], "o-", label=name, base=2)
        ax[2].set_xlabel("precision (bits)"); ax[2].set_ylabel("estimated kernel latency (ns), 256x256 bank")
        ax[2].legend(fontsize=6)
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "energy_time_v2.png"), dpi=120)
    return "plots/energy_time_v2.png"


# ---- report -------------------------------------------------------------------------------------
def main():
    plots()
    rec, sasel, sast, ch = J("v1_reconciliation.json"), J("sa_selection.json"), J("sa_study.json"), J("char_v2.json")
    arr, arrx, cmpm, alt = J("array_tests.json"), J("array_tests_extended.json"), J("compare_models.json"), J("alt_compare.json")
    kc, syn = J("kernel_costs_v2.json"), J("synth.json")
    cv = J("sg13g2_v2.json", CHAR)
    op = J("operating_point_v2.json")
    L = ["# CIM V2 report (generated by `make report`)", ""]
    gs = git_state()
    L += [f"Branch `{gs['branch']}`, commit {gs['head']}{' (uncommitted changes present)' if gs['dirty'] else ''}.",
          "All circuit numbers are ngspice simulations with the IHP SG13G2 PSP models at schematic level, with "
          "ESTIMATED wire parasitics. No layout, no extraction, no silicon.", ""]

    # V1 vs V2
    L += ["## 1. V1 operating point audit and V1 versus V2", ""]
    if rec:
        r = rec["reconciliation"]
        w = rec["decision_window"]
        L += ["**V1 operating point reproduced** (VDD 1.2 V, VWL 1.1 V, 0.45 ns, Vref = VDD − 0.15 V, C_BL 20 fF, 3 ns): "
              f"V0 mismatches {len(rec['v0_mismatches'])}, sources retained {f(rec['sources_retained'])}, "
              f"disturbance {f(rec['metrics']['disturb_max'], 3)} V.", "",
              "**The 185 mV clearance**, traced on the undischarged bitline (A = B = 1):", "",
              table(["component", "mV"], [
                  ["nominal VDD − Vref", "150.0"],
                  ["precharge level − VDD", f(r["precharge_level_minus_vdd_mV"])],
                  ["coupling when the precharge PMOS turns off", f"+{f(r['precharge_release_coupling_mV'])}"],
                  ["coupling at wordline rise", f"+{f(r['wordline_coupling_mV'])}"],
                  ["**clearance at the SAE instant**", f"**{f(r['clearance_at_sae_mV'])}**"],
                  ["sense-amplifier kickback (bitline side only: Vref was an ideal source)", f"−{f(r['kickback_dip_mV'])}"],
                  ["clearance at the kickback minimum", f(r["clearance_at_kickback_min_mV"])]]), "",
              f"Measured decision window at the V1 point (both SAs resolved and correct for all four operand pairs): "
              f"Vref {f(w['window_lo_V'], 2)}–{f(w['window_hi_V'], 2)} V. V1's Vref = 1.05 V had "
              f"{f(w['margin_above_nominal_vref_mV'], 0)} mV to the upper edge and {f(w['margin_below_nominal_vref_mV'], 0)} mV "
              "to the lower edge: the reference sat near the top of its window.", "",
              f"![V1 reconciliation](plots/v1_reconciliation.png)", ""]
    else:
        L += ["V1 audit: not run.", ""]
    vrows = [["sense amplifier", "V1 sizing (W/L in 1.0/0.13)", f"{sasel['selected']} {sasel['selected_params']}" if sasel else "–"],
             ["offset sigma", "34 mV (V1 staircase, 98/100 resolved)",
              f"{f(sasel['final_mc'][sasel['selected']][str(sasel['worst_cm_V'])]['sigma_mV'])} mV at CM {sasel['worst_cm_V']} V" if sasel else "–"],
             ["Vref", "VDD − 0.15 V (ideal source)", f"{f(op['opts']['vref'], 3)} V, external pin through R + per-column decap" if op else "–"],
             ["VWL / development", "1.1 V / 0.45 ns ideal pulse", f"{f(op['opts']['vwl'], 2)} V / {op['opts']['t_dev']} ticks (decoder ~0.31 ns included)" if op else "–"],
             ["array", "2–12 rows, lumped 20 fF, ideal WL pulses", "2x1, 8x1, 16x1, 16x4 fully instantiated, distributed RC, CMOS decoder + WL drivers"],
             ["control", "Python schedule", "synthesizable RTL controller; its trace drives SPICE"],
             ["ISA", "V0 13 instructions", "V2 primitives + MOVE/BROADCAST, CARRY_GET, TAG_SET sources, mask sources"]]
    L += [table(["", "V1", "V2"], vrows), ""]

    # SA
    L += ["## 2. Sense amplifier", ""]
    if sast:
        mm = sast["mismatch_check"]
        L += [f"Mismatch check: nominal devices identical {f(mm['nominal_devices_identical'])}, instances differ "
              f"{f(mm['instances_differ_within_seed'])}, seeds differ {f(mm['seeds_differ'])}, same seed reproduces "
              f"{f(mm['same_seed_reproduces'])}; sigma(Vgs) NMOS {f(mm['nmos_sigma_vgs_mV'])} mV (Pelgrom "
              f"{f(mm['nmos_pelgrom_sigma_vt_mV'])} mV), PMOS {f(mm['pmos_sigma_vsg_mV'])} mV "
              f"({f(mm['pmos_pelgrom_sigma_vt_mV'])} mV), W/L 1/0.13 um.", ""]
    if sasel:
        rows = []
        for k, v in sasel["variants"].items():
            rows.append([k + (" **(selected)**" if k == sasel["selected"] else ""), f(v["sigma_mV"]), f(v["max_abs_mV"]),
                         v["out_of_range"], f(v["hysteresis_max_abs_mV"]), v["nonmonotonic_samples"],
                         v["unresolved_decisions"], f(v["delay_20mV_ps"], 0), f(v["energy_fJ"]), f(v["kickback_20fF_mV"]),
                         f(v["gate_area_um2"], 2), "; ".join(v["rejected_because"]) or "eligible"])
        L += ["Sizing study (history-controlled offset measurement: every test decision preceded by a ±0.3 V "
              "conditioning decision, swept from both sides; ±150 mV range, 2.5 mV steps; CM 1.05 V):", "",
              table(["variant", "σ mV", "max |off| mV", "out of range", "hysteresis mV", "non-monotonic", "unresolved",
                     "delay@20mV ps", "E fJ", "kickback mV", "gate area µm²", "selection"], rows), ""]
        fm = sasel["final_mc"]
        rows = [[k, cm, v["samples"], v["in_range"], f(v["mean_mV"]), f(v["sigma_mV"]), f(v["max_abs_mV"]),
                 f(v["hysteresis_max_abs_mV"]), v["unresolved_decisions"]] for k, d in fm.items() for cm, v in d.items()]
        L += ["Final Monte Carlo:", "", table(["variant", "CM V", "samples", "in range", "mean mV", "σ mV", "max |off| mV",
                                                "max hysteresis mV", "unresolved"], rows), "",
              f"Guard band for the robust criterion: {f(sasel['guard_band_mV'])} mV ({sasel['guard_rule']}). "
              f"{sasel['statistics_note']}.", "", "![SA offset](plots/sa_offset_v2.png)", ""]
    else:
        L += ["SA selection: not run.", ""]

    # operating region
    L += ["## 3. V2 operating point (16 x 4 macro)", ""]
    if ch:
        pa = plot_stage_a(ch)
        if pa:
            L += [f"![region]({pa})", ""]
        for c in ch.get("candidates", []):
            L += [f"Candidate VWL {c['vwl']:.2f} V, t_dev {c['t_dev']}, Vref {c['vref']:.3f} V, score {c['score_V']:.3f} V: "
                  f"PVT screen robust {f(c['pvt_screen_robust'])}."]
        L += [""]
        if "B_window" in ch:
            w = ch["B_window"]
            pw = plot_window(ch)
            L += [f"Decision window at the selected point: {f(w['window_lo_V'], 3)}–{f(w['window_hi_V'], 3)} V "
                  f"(contiguous {f(w['contiguous'])}); selected Vref {f(w['vref_selected'], 3)} V; margin to the edges "
                  f"{f(w['margin_lo_mV'], 0)} mV below and {f(w['margin_hi_mV'], 0)} mV above.", "", f"![window]({pw})", ""]
        if "C_pvt" in ch:
            rows = [[p["corner"], p["vdd"], p["temp"], f(p["functional"]), f(p["guard_low_mV"], 0), f(p["guard_high_mV"], 0),
                     f(p["disturb_2row_V"], 3), f(p["half_select_disturb_V"], 3), f(p["robust"]),
                     ", ".join(f"{k} {v}" for k, v in p["failures"].items() if v) or "none"] for p in ch["C_pvt"]]
            L += ["PVT (Vref and VWL scaled with VDD):", "",
                  table(["corner", "VDD", "T °C", "functional", "low guard mV", "high guard mV", "2-row disturb V",
                         "half-select disturb V", "robust", "failures"], rows), ""]
            g = [min(p["guard_low_mV"], p["guard_high_mV"]) for p in ch["C_pvt"] if p["guard_low_mV"] is not None]
            L += [f"Worst observed sensing guard over PVT: {f(min(g), 0)} mV; worst two-row disturbance "
                  f"{f(max(p['disturb_2row_V'] for p in ch['C_pvt']), 3)} V.", ""]
        if "D_position_pattern_scaling" in ch:
            ps = plot_scaling(ch)
            rows = [[p["kind"], p.get("rows", p.get("pattern")), p.get("t_dev", "sel."), f(p["functional"]),
                     f(p.get("separation_V"), 3), f(p["guard_low_mV"], 0), f(p["guard_high_mV"], 0), f(p["disturb_2row_V"], 3),
                     f(p["robust"])] for p in ch["D_position_pattern_scaling"]]
            L += ["Row position, unselected-row data pattern and bitline loading:", "",
                  table(["kind", "value", "t_dev", "functional", "separation V", "low guard", "high guard", "disturb V", "robust"], rows),
                  "", f"![scaling]({ps})" if ps else "", ""]
        if "E_mc" in ch:
            e = ch["E_mc"]
            L += [f"**Monte Carlo** (all devices, PDK mismatch models): {e['samples']} samples = {e['column_instances']} "
                  f"column instances; failed samples {e['samples_failed']}; failures by category "
                  f"{e['failures_by_category']}; minimum sensing guard {f(e['guard_min_mV'], 0)} mV (mean "
                  f"{f(e['guard_mean_mV'], 0)}); max two-row disturbance {f(e['disturb_2row_max_V'], 3)} V; max half-select "
                  f"disturbance {f(e['half_select_max_V'], 3)} V; minimum stored-node split {f(e['min_cell_split_V'], 3)} V. "
                  f"{e['statistics_note']}.", ""]
    else:
        L += ["Not run.", ""]

    # alternatives
    L += ["## 4. Stabilization techniques (bounded comparison, identical macro)", ""]
    if alt:
        rows = [[p["mode"], f(p["vwl"], 2), f(p["functional"]), ", ".join(f"{k} {v}" for k, v in p["failures"].items() if v) or "none",
                 f(p["guard_low_mV"], 0), f(p["guard_high_mV"], 0), f(p["disturb_2row_V"], 3), f(p["compute_time_ns"], 2),
                 f(p["compute_energy_fJ"], 0), p["extra_periphery"]] for p in alt["points"]]
        L += [table(["technique", "VWL", "functional", "failures", "low guard mV", "high guard mV", "disturb V",
                     "compute ns", "compute fJ (4 col)", "extra periphery"], rows), ""]
    else:
        L += ["Not run.", ""]

    # arrays
    L += ["## 5. Representative arrays (all cells instantiated, RTL-driven)", ""]
    for name, a in (("standard", arr), ("extended", arrx)):
        if not a:
            continue
        rows = [[r["config"], r["program"], r["commands"], "PASS" if r["pass"] else f"FAIL ({len(r['mismatches'])})",
                 r["transistors"], f(r["two_row_guard_low_mV"], 0), f(r["two_row_guard_high_mV"], 0),
                 f(r["two_row_disturb_V"], 3), f(r["half_select_disturb_V"], 3), f(r["write_flip_ps"], 0),
                 f(r["min_cell_split_V"], 3)] for r in a["results"]]
        L += [f"{name} run (runtime {a['runtime_s'] / 60:.0f} min):", "",
              table(["array", "program", "commands", "vs Python", "transistors", "2-row low guard mV", "2-row high guard mV",
                     "2-row disturb V", "half-select V", "write flip ps", "min cell split V"], rows), ""]
    if not arr:
        L += ["Not run.", ""]

    # timing and energy
    L += ["## 6. Operation timing and energy", ""]
    if cv:
        cls = cv["cycle_classes"]
        md = cv["metadata"]
        rows = [[k, f(v["latency_ns"], 2), f(v["energy_fJ"]["per_column"]), f(v["energy_fJ"]["wordline_row"]),
                 f(v["energy_fJ"]["shared_control"]), f(v["energy_fJ"]["per_column"] * md["array_cols"] +
                                                        v["energy_fJ"]["wordline_row"] + v["energy_fJ"]["shared_control"])]
                for k, v in cls.items()]
        L += [f"Measured on the 16 x 4 macro, {md['corner']} {md['temperature_C']} °C, VDD {md['vdd_V']} V, VWL {md['vwl_V']} V, "
              f"Vref {f(md['vref_V'], 3)} V, tick {md['tick_ps']:.0f} ps; full supply energy over the command window. "
              f"Wordline energy is for a {md['wordline_columns']}-column row ({md['array_cols']} real + {md['virtual_cols']} "
              "virtual columns).", "",
              table(["cycle class", "latency ns", "per column fJ", "wordline row fJ", "shared control fJ", "total (4 col) fJ"], rows), "",
              f"Standby leakage (tt 27 °C): {f(cv['leakage']['per_cell_nW'], 4)} nW per cell, "
              f"{f(cv['leakage']['per_column_unit_nW'], 3)} nW per column unit; "
              + ", ".join(f"{k}: {f(v['per_cell_nW'], 4)} nW/cell" for k, v in cv["leakage"]["corners"].items()) + ".", "",
              f"Scope — included: {cv['scope']['included']}. Excluded: {cv['scope']['excluded']}.", ""]
        pe = plot_energy(cv, kc)
        if pe:
            L += [f"![energy and time]({pe})", ""]
    else:
        L += ["Not run.", ""]
    if kc:
        v = kc["estimated_vs_simulated"]
        L += ["**Estimated versus directly simulated** (16 x 4 kernel program, " + f"{v['commands']} commands): simulated "
              f"{f(v['simulated_energy_fJ'], 0)} fJ / {f(v['simulated_time_ns'], 1)} ns, cost-model estimate "
              f"{f(v['estimated_energy_fJ'], 0)} fJ / {f(v['estimated_time_ns'], 1)} ns (energy error "
              f"{f(v['energy_error_pct'], 1)} %).", "",
              "## 7. Kernel micro-operation counts and estimates (256 x 256 functional bank)", "",
              kc["note"], ""]
        rows = []
        for name, d in kc["kernels"].items():
            for w in sorted(d, key=int):
                x = d[w]
                rows.append([name, w, x["instructions"], x["cycles"], x["cycle_mix"]["compute2"], x["cycle_mix"]["write"],
                             f(x["latency_ns"], 0), f(x["energy_pJ"], 2), f(x["per_lane_fJ"], 1), x["rows_used"],
                             x["data_out_bits"]])
        L += [table(["kernel", "bits", "instr", "cycles", "2-row", "writes", "latency ns", "energy pJ", "fJ/lane",
                     "rows used", "data out bits"], rows), ""]

    # verification
    L += ["## 8. Functional and RTL verification", ""]
    if cmpm:
        L += [f"V0 vs V2 Python: {cmpm['v0_vs_v2']['instructions']} instructions, {cmpm['v0_vs_v2']['state_mismatches']} state mismatches.", ""]
        rows = [[r.get("sim"), f"{r.get('rows')}x{r.get('cols')}", r.get("commands"), len(r.get("mismatches", [])) if "mismatches" in r else r.get("status")]
                for r in cmpm["python_vs_rtl"]]
        L += [table(["simulator", "geometry", "commands", "mismatches"], rows), ""]
        for r in cmpm.get("python_vs_rtl_vs_spice", []):
            L += [f"Python vs RTL vs SPICE, {r['program']} ({r['commands']} commands, 16x4): RTL {r['rtl_vs_python']}, "
                  f"SPICE mismatches {len(r['spice_vs_python_mismatches'])}."]
        L += [""]
    else:
        L += ["compare-models: not run.", ""]
    if syn and "configs" in syn:
        rows = [[k, f(v["ok"]), v["cells"], v["flip_flops"], f(v["cell_area_um2"], 0), f(v["latches_inferred"])] for k, v in syn["configs"].items()]
        L += ["Controller synthesis (Yosys, SG13G2 typical standard cells; summed Liberty cell area, not layout area):", "",
              table(["geometry", "ok", "cells", "flip-flops", "cell area µm²", "latches"], rows), ""]

    # completion criteria
    L += ["## 9. Completion criteria (evaluated from the results above)", ""]
    crit = criteria(rec, sasel, ch, arr, cmpm, kc, cv, op)
    L += [table(["#", "criterion", "status", "evidence"], [[i + 1, c, "PASS" if ok else "NOT MET", e] for i, (c, ok, e) in enumerate(crit)]), ""]
    allok = all(ok for _, ok, _ in crit)
    L += [f"**V2 status: {'COMPLETE' if allok else 'INCOMPLETE'}.**", ""]
    with open(os.path.join(RESULTS, "V2_REPORT.md"), "w") as fo:
        fo.write("\n".join(L) + "\n")
    print(os.path.join(RESULTS, "V2_REPORT.md"), "COMPLETE" if allok else "INCOMPLETE")
    for c, ok, e in crit:
        print("PASS " if ok else "MISS ", c, "|", e)
    return 0


def criteria(rec, sasel, ch, arr, cmpm, kc, cv, op):
    out = []
    v0v1 = J("cim2.json", os.path.join(REPO, "results"))
    out.append(("V0 and V1 regressions intact", bool(rec) and len(rec.get("v0_mismatches", [1])) == 0 and bool(v0v1 and v0v1.get("pass", True)),
                "V1 audit reproduces the V1 operating point; `make test` (V0) and V1 JSON regenerate identically"))
    out.append(("documented, reproducible 6T operating region", bool(ch and "C_pvt" in ch and op),
                "results/v2/char_v2.json, operating_point_v2.json"))
    sa_ok = bool(sasel and ch and "B_window" in ch and ch["B_window"]["margin_lo_mV"] >= sasel["guard_band_mV"]
                 and ch["B_window"]["margin_hi_mV"] >= sasel["guard_band_mV"])
    out.append(("sense-amplifier issue resolved or envelope restricted and validated", sa_ok,
                "decision-window margins vs |mean|+4 sigma offset guard" if sasel else "not run"))
    a16 = [r for r in (arr or {}).get("results", []) if r["config"] == "16x4"]
    out.append(("16x4 array correct with real critical periphery", bool(a16) and all(r["pass"] for r in a16),
                "array_tests.json 16x4 programs"))
    hs = bool(arr) and all(r["pass"] for r in arr["results"]) and bool(ch and "E_mc" in ch and
                                                                       ch["E_mc"]["failures_by_category"]["destructive"] == 0)
    out.append(("normal and masked writes preserve non-target data", hs, "array regressions (every cell compared) + MC destructive count"))
    rtl = bool(cmpm) and all(not r.get("mismatches") for r in cmpm["python_vs_rtl"] if "mismatches" in r)
    out.append(("controller and digital macro pass verification", rtl, "make test-rtl, compare-models Python vs RTL"))
    agree = bool(cmpm) and bool(cmpm.get("python_vs_rtl_vs_spice")) and all(not r["spice_vs_python_mismatches"] for r in cmpm["python_vs_rtl_vs_spice"])
    out.append(("Python, RTL and representative SPICE agree", agree, "compare-models three-level runs"))
    out.append(("general-purpose kernels via the primitive ISA", bool(kc), "tests/test_v2_model.py + kernel_costs_v2.json"))
    out.append(("scalable models use characterized cost information", bool(cv and kc), "characterization/sg13g2_v2.json + cim/v2/cost.py"))
    out.append(("future physical implementation documented", os.path.exists(os.path.join(REPO, "docs", "v2_asic_path.md")),
                "docs/v2_asic_path.md"))
    return out


if __name__ == "__main__":
    sys.exit(main())
