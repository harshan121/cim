"""Architecture comparison A-L (deterministic evidence only; no Monte Carlo).

Values of A and I are read from the result files; the others are the stage-1/2 findings
(representative columns, envelope analyses, analytical estimates) documented in
docs/v2_design_decisions.md section 3. Every row carries its evidence level.

  python3 arch_compare.py -> characterization/v2_architecture_comparison.csv
"""
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")
PRE = os.path.join(REPO, "results", "v2", "premc")
MAIN = os.path.expanduser("~/cim-v0/results/v2/premc")


def load(p):
    return json.load(open(p))["results"] if os.path.exists(p) else None


def agg(R):
    if not R:
        return None
    g = lambda k: [r[k] for r in R if r.get(k) is not None]
    return {"runs": len(R), "func": sum(bool(r.get("functional_pass")) for r in R),
            "elec": sum(bool(r.get("electrical_pass_149")) for r in R),
            "dist": max(g("disturb_max_V")), "glo": min(g("guard_low_min_mV")), "ghi": min(g("guard_high_min_mV")),
            "res": min(g("res_setup_slack_min_ps")) if g("res_setup_slack_min_ps") else None,
            "e": (min(g("compute_energy_fJ")), max(g("compute_energy_fJ")))}


def fmt_pass(a):
    return f"{a['elec']}/{a['runs']} electrical, {a['func']}/{a['runs']} functional" if a else "not run"


def main():
    A45, Ap, A9 = (agg(load(os.path.join(MAIN, f))) for f in
                   ("validate_char45_B.json", "validate_perturb_B.json", "validate_prim9_B.json"))
    As = agg(load(os.path.join(PRE, "validate_prim9_A_slack.json")))
    I45 = agg(load(os.path.join(PRE, "validate_char45_I3.json")))
    Ip = agg(load(os.path.join(PRE, "validate_perturb_I3.json")))
    I9 = agg(load(os.path.join(PRE, "validate_prim9_I3.json")))
    Ifa = agg(load(os.path.join(PRE, "validate_fa9_I3.json")))
    Ifa45 = agg(load(os.path.join(PRE, "validate_fa45_I3.json")))
    srow = json.load(open(os.path.join(PRE, "split_rows_summary.json")))
    i_rows = max(int(k) for k, v in srow.items() if isinstance(v, dict) and v.get("meets_tdev26_all"))
    a_res = f"{As['res']:+.0f} ps (9 corners, latch-pin metric)" if As and As["res"] is not None else \
        "not measured with the latch-pin metric"
    i45 = I45 or {}
    rows = [
        {"arch": "A", "name": "reference-based 6T two-row computation (WL 0.75 VDD)", "decision": "fallback",
         "evidence": "full-transient macro, 45 PVT + perturbations + 9-corner programs",
         "functional_coverage": "all V2 primitives (read/write, Boolean, ADD, carry, tag, masked writeback)",
         "pvt_45": fmt_pass(A45), "perturbations": fmt_pass(Ap), "programs_9corner": fmt_pass(A9),
         "worst_disturbance_V": round(A45["dist"], 3), "sensing_guard_low_high_mV": f"{A45['glo']:.0f} / {A45['ghi']:.0f}",
         "res_setup_slack": a_res, "two_row_cmd_ns": 4.6,
         "two_row_energy_fJ_45pvt": f"{A45['e'][0]:.0f}-{A45['e'][1]:.0f}",
         "storage_density": "foundry 6T tile 3.50 um2; 1 WL/row",
         "rows_per_bitline_selected_timing": 64, "max_rows_any_timing": 128,
         "layout_complexity": "low (standard 6T, 1 WL)",
         "reference_timing_complexity": "medium: generated VWL = 0.75 VDD + Vref; disturbance at 0.30 V limit",
         "manufacturing_robustness_est": "low-medium: no disturbance headroom at FS; Vref -50 mV / VWL +30 mV fail"},
        {"arch": "B/C", "name": "early / reconfigurable differential sensing (skewed SA)", "decision": "rejected",
         "evidence": "210-run skew sweep + passive-envelope analysis (stage 1)",
         "functional_coverage": "AND/NOR by SA threshold", "pvt_45": "not run",
         "sensing_guard_low_high_mV": "offset tolerance ~110 mV vs ~145 mV needed",
         "layout_complexity": "low", "reference_timing_complexity": "high: intentional SA threshold vs offset",
         "manufacturing_robustness_est": "insufficient (threshold window narrower than uncertainty)"},
        {"arch": "E", "name": "shared sense amplifier, two phases", "decision": "not pursued",
         "evidence": "analytical (stage 1) + kernel estimate",
         "two_row_cmd_ns": "A + 0.6-1.3 (estimate)", "layout_complexity": "low-medium (input mux)",
         "reference_timing_complexity": "medium: second phase on retained bitlines",
         "manufacturing_robustness_est": "as A plus bitline retention", "notes": "saves ~7 % column periphery; 6-14 % slower kernels than A"},
        {"arch": "F", "name": "two conventional reads + local digital ALU", "decision": "dominated by I",
         "evidence": "single-row full-VDD read measured (I READ); two-read kernel estimate",
         "two_row_cmd_ns": "~8.0 (2 x 4.0 ns single-row access, estimate)", "layout_complexity": "low (6T) + operand latch",
         "reference_timing_complexity": "low", "manufacturing_robustness_est": "high (single-row access)",
         "notes": "27-65 % slower kernels than I"},
        {"arch": "G", "name": "D6CIM-inspired short local bitlines (non-precharged)", "decision": "rejected (non-precharged); precharged variant -> I",
         "evidence": "representative split-WL column 4-64 cells, 45-PVT inverter VM",
         "worst_disturbance_V": "> 0.30 from 4-16 cells (charge sharing)",
         "sensing_guard_low_high_mV": "VDD - Vth high level below inverter VM at SS/SF",
         "layout_complexity": "medium (split WL + local readout)", "reference_timing_complexity": "low",
         "manufacturing_robustness_est": "insufficient in SG13G2 (no HVT/LVT pair)"},
        {"arch": "H", "name": "peripheral differential discharge bias", "decision": "deferred",
         "evidence": "ideal-source analysis on A envelopes (stage 1)",
         "reference_timing_complexity": "very high: replica timing + sampled / injected SA inputs",
         "layout_complexity": "medium-high", "manufacturing_robustness_est": "unknown"},
        {"arch": "I", "name": "split-WL 6T, simultaneous independent operand readout (WL = VDD)", "decision": "PRIMARY",
         "evidence": "full-transient macro, 45 PVT + perturbations + 9-corner programs + 64 FA transitions",
         "functional_coverage": "all V2 primitives, unchanged ISA (operand conversion in the column)",
         "pvt_45": fmt_pass(I45), "perturbations": fmt_pass(Ip), "programs_9corner": fmt_pass(I9),
         "fa_transitions_9corner": fmt_pass(Ifa), "fa_worst_45pvt": fmt_pass(Ifa45),
         "worst_disturbance_V": round(i45["dist"], 3) if i45 else "",
         "sensing_guard_low_high_mV": f"{i45['glo']:.0f} / {i45['ghi']:.0f}" if i45 else "",
         "res_setup_slack": (f"{min(x['res'] for x in (I9, Ifa, I45, Ifa45) if x and x['res'] is not None):+.0f} ps "
                             "(latch-pin metric, all runs)"),
         "two_row_cmd_ns": 4.0,
         "two_row_energy_fJ_45pvt": f"{i45['e'][0]:.0f}-{i45['e'][1]:.0f}" if i45 else "",
         "storage_density": "6T + 2nd WL track: 1.0-1.2 x tile (estimate, no layout); 2 WL drivers/row",
         "rows_per_bitline_selected_timing": i_rows, "max_rows_any_timing": 256,
         "layout_complexity": "medium (split WL cell, 2 drivers/row)",
         "reference_timing_complexity": "low: WL at VDD, single Vref; t_sa 28 register",
         "manufacturing_robustness_est": "medium-high: disturbance 0.2 V, perturbations pass; statistical margin pending"},
        {"arch": "J", "name": "read-isolated 8T", "decision": "not selected (fallback if 6T fails statistically)",
         "evidence": "representative read-port column 64-256 rows (stage 2)", "worst_disturbance_V": 0.003,
         "rows_per_bitline_selected_timing": "128 (RBL VDD/2 at 1.07 ns SS)", "max_rows_any_timing": 128,
         "storage_density": "8T, larger cell (no foundry tile)", "layout_complexity": "medium",
         "reference_timing_complexity": "low (single-ended)", "manufacturing_robustness_est": "high storage robustness",
         "notes": "one polarity per port: AND and NOR need two ports or two accesses"},
        {"arch": "K", "name": "dual independent read ports", "decision": "not selected",
         "evidence": "same read-port column as J", "worst_disturbance_V": 0.003,
         "storage_density": "10T-class, largest cell", "layout_complexity": "high",
         "reference_timing_complexity": "low", "notes": "I gives independent dual readout in the 6T footprint"},
        {"arch": "L", "name": "hybrid programmable CIM", "decision": "partly adopted (I is the hybrid)",
         "evidence": "I macro: conventional read/write + two-row Boolean + independent operands share peripherals",
         "notes": "no further mode added: no other mechanism showed an individual benefit"},
    ]
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(REPO, "characterization", "v2_architecture_comparison.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    for r in rows[:1] + rows[6:7]:
        print(r)


if __name__ == "__main__":
    main()
