"""Summarize full-adder transition screens: python3 fa_summary.py <validate_*.json> ..."""
import json
import sys

for f in sys.argv[1:]:
    R = json.load(open(f))["results"]
    print("==", f.split("/")[-1])
    for r in R:
        cb = {k: v for k, v in (r.get("causal_bits") or {}).items() if v}
        print(f"  {r['corner']} {r['vdd']} {r['temp']:>4} {r['program']:9s} mism {r['mismatches']:3d} unres {r['sa_unresolved']} "
              f"res_su {r['res_setup_slack_min_ps'] or 0:7.1f} car_su {r['car_setup_slack_min_ps'] or 0:7.1f} "
              f"tag_su {r['tag_setup_slack_min_ps'] or 0:7.1f} hold {r['ff_hold_slack_min_ps'] or 0:6.1f} causal {cb}")
    w = sorted([e | {"pvt": f"{r['corner']} {r['temp']}"} for r in R for e in r.get("worst_setup", [])],
               key=lambda e: e["slack_ps"])[:2]
    for e in w:
        print("   worst", e["slack_ps"], e["latch"], e["instr"], e["pvt"], e.get("path_ps"))
