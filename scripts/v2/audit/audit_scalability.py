"""Scalability audit table: what was simulated, what is extrapolated (deterministic).

Sources:
  rows      results/v2/premc/split_rows_summary.json (single representative split-WL column,
            16-512 rows, TT / SS / FF; t149 from the wordline-driver INPUT)            TL-measured
  wl width  results/v2/audit/splitwl_scale.json (one driver, 4-256 explicit split cells)  TL-measured
  macro     results/v2/audit/width_macro.json (16 x 4 macro + wordline load of C columns,
            + estimated control-line load of C columns; fa_worst program)       TL-measured,
            estimated loads
  budget    effective development window in the macro: t(WL 50 %) -> t(SAE 50 %), plus the
            measured driver delay (driver input -> WL 50 %) for comparison with the row t149

  python3 audit_scalability.py -> characterization/audit_scalability.csv
"""
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
AUD = os.path.join(REPO, "results", "v2", "audit")
PRE = os.path.join(REPO, "results", "v2", "premc")
CHAR = os.path.join(REPO, "characterization")


def main():
    rows = []
    wlr = json.load(open(os.path.join(AUD, "splitwl_scale.json")))
    drv = {(r["cols"], r["corner"], r["temp"]): r for r in wlr}
    mac = {(r["config"], r["corner"]): r for r in json.load(open(os.path.join(AUD, "width_macro.json")))}
    base_ss, base_tt = mac[("base_wl64_ctl4", "ss")], mac[("base_wl64_ctl4", "tt")]
    budget = {"ss": base_ss["t_wl_to_sae_min_ps"] / 1e3 + drv[(64, "ss", -40)]["t50_near_ps"] / 1e3,
              "tt": base_tt["t_wl_to_sae_min_ps"] / 1e3 + drv[(64, "tt", 27)]["t50_near_ps"] / 1e3}
    sr = json.load(open(os.path.join(PRE, "split_rows_summary.json")))
    for n in (16, 32, 64, 128, 256, 512):
        e = sr[str(n)]
        for c in ("tt", "ss", "ff"):
            t = e.get(f"t149_{c}_ns")
            b = budget.get(c, budget["tt"])
            rows.append({"study": "rows_per_bitline", "config": f"{n} rows", "corner": c,
                         "t149_from_driver_input_ns": t, "available_window_ns": round(b, 3) if c != "ff" else None,
                         "margin_ns": round(b - t, 3) if (t is not None and c != "ff") else None,
                         "disturb_max_V": e.get(f"disturb_max_{c}_V"), "upsets": e["upsets"],
                         "status": ("meets" if t is not None and c != "ff" and t <= b else
                                    "fails" if c != "ff" else "not compared (FF budget not measured)"),
                         "evidence": "TL-measured single column; window from the 16x4 macro (64-col WL)"})
    for r in wlr:
        rows.append({"study": "wordline_width", "config": f"{r['cols']} columns", "corner": r["corner"], "temp": r["temp"],
                     "t50_near_ps": round(r["t50_near_ps"], 1), "t50_far_ps": round(r["t50_far_ps"], 1),
                     "rise_10_90_far_ps": round(r["rise_10_90_far_ps"], 1), "far_settled_V": round(r["far_settled_V"], 3),
                     "wl_energy_fJ": round(r["wl_energy_fJ"], 1), "disturb_far_V": round(r["disturb_far_V"], 3),
                     "status": "settles to VDD", "evidence": "TL-measured, one split-WL driver + explicit cells"})
    for (cfg, c), r in mac.items():
        rows.append({"study": "macro_width", "config": cfg, "corner": c, "temp": r["temp"],
                     "wl_cols": r["wl_cols"], "ctl_cols": r["ctl_cols"], "mismatches": r["mismatches"],
                     "res_setup_slack_ps": r.get("res_setup_slack_min_ps"), "hold_slack_ps": r.get("ff_hold_slack_min_ps"),
                     "guard_low_mV": r.get("guard_low_min_mV"), "disturb_max_V": r.get("disturb_max_V"),
                     "t_wl_to_sae_ps": r.get("t_wl_to_sae_min_ps"), "sae_buffer_delay_ps": r.get("sae_buffer_delay_ps"),
                     "sae_slew_20_80_ps": r.get("sae_slew_20_80_ps"), "sae_peak_V": r.get("sae_peak_V"),
                     "ck_res_slew_20_80_ps": r.get("ck_res_slew_20_80_ps"),
                     "status": "pass" if r.get("electrical_pass_149") else "FAIL",
                     "first_causal": json.dumps(r.get("first_causal")) if r.get("first_causal") else r.get("evaluation_error"),
                     "evidence": "TL-measured macro; wordline load = lumped virtual columns; control load = ESTIMATED caps"})
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(CHAR, "audit_scalability.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print("available development window from driver input (ns):", {k: round(v, 3) for k, v in budget.items()})
    for r in rows:
        if r["study"] == "rows_per_bitline":
            print(r["config"], r["corner"], r["t149_from_driver_input_ns"], r["available_window_ns"], r["margin_ns"], r["status"])


if __name__ == "__main__":
    main()
