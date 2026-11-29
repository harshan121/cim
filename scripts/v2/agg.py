"""Aggregate a premc_validate result file: pass counts and worst-case margins (deterministic).
  python3 agg.py results/v2/premc/validate_char45_I3.json"""
import json
import sys

R = json.load(open(sys.argv[1]))["results"]
keys = ["guard_low_min_mV", "guard_high_min_mV", "setup_slack_min_ps", "res_setup_slack_min_ps",
        "car_setup_slack_min_ps", "tag_setup_slack_min_ps", "ff_hold_slack_min_ps"]
print(f"runs {len(R)}  functional {sum(bool(r.get('functional_pass')) for r in R)}  "
      f"electrical@149 {sum(bool(r.get('electrical_pass_149')) for r in R)}  "
      f"mismatches {sum(r.get('mismatches', 0) for r in R)}  unresolved {sum(r.get('sa_unresolved', 0) for r in R)}")
d = max(R, key=lambda r: r.get("disturb_max_V") or 0)
print(f"disturb_max_V {d['disturb_max_V']:.3f} at {d['corner']} {d['vdd']} {d['temp']} {d.get('perturbation', '')}")
for k in keys:
    xs = [r for r in R if r.get(k) is not None]
    if xs:
        w = min(xs, key=lambda r: r[k])
        print(f"{k:24s} {w[k]:8.1f} at {w['corner']} {w['vdd']} {w['temp']} {w.get('program')} {w.get('perturbation', '')}")
e = [r["compute_energy_fJ"] for r in R if r.get("compute_energy_fJ")]
if e:
    print(f"compute_energy_fJ {min(e):.0f}..{max(e):.0f}")
for r in R:
    if not r.get("electrical_pass_149"):
        print("FAIL", r["corner"], r["vdd"], r["temp"], r.get("program"), r.get("pattern", ""), r.get("perturbation", ""),
              "mism", r.get("mismatches"), "glo", r.get("guard_low_min_mV"), "ghi", r.get("guard_high_min_mV"),
              "dist", r.get("disturb_max_V"), "first", r.get("first_causal"))
