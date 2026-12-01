"""Summarize the capacitance test structures: ground vs coupling capacitance per engine, per-length values, and the
translation into the distributed-RC wire model of scal21 / macro21.

  python3 scripts/v21/pex/pex_summary21.py <pexwork_dir>   -> results/v2.1/pex/cap_summary.json (+ printed table)

Victim conductor VIC. Coupling = VIC-NL + VIC-NR (same-layer neighbours). Ground = VIC to PB (Metal2 below), PT
(Metal4 above) and substrate. Per-length interior values for the dense case: (C(100 um) - C(50 um)) / 50 um (end
effect removed); for the other structures the S3 end-effect fraction is applied as a correction and stated.
Model translation: C_scale = C_per_um / 0.15 fF/um x (2.81 / 2.4) (pitch), R from wire21 (sheet R x L / W, exact for a
drawn line; vias excluded). FasterCap = reference engine (field solver); 2.5D and MAGIC = cross-checks.
"""
import csv
import glob
import json
import os
import re
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
L = {"S1_iso": 50, "S2_plane": 50, "S3_dense": 50, "S3_dense_L2": 100, "S4_trunk": 50, "S5_column": 50}
GROUND = {"PB", "PT", "sub!", "sub", "VSUBS"}


def pairs_fc(d):
    f = glob.glob(os.path.join(d, "**", "*FasterCap_Expanded_Netlist.csv"), recursive=True)
    if not f:
        return None
    return [(r["Net1"], r["Net2"], float(r["Capacitance [fF]"])) for r in csv.DictReader(open(f[0]), delimiter=";")]


def pairs_25d(d):
    f = glob.glob(os.path.join(d, "**", "*k25d_pex_netlist.csv"), recursive=True)
    if not f:
        return None
    return [(r["Net1"], r["Net2"], float(r["Capacitance [fF]"])) for r in csv.DictReader(open(f[0]), delimiter=";")]


def pairs_magic(d):
    f = glob.glob(os.path.join(d, "**", "*.pex.spice"), recursive=True)
    if not f:
        return None
    out = []
    for line in open(f[0]):
        m = re.match(r"^C\S*\s+(\S+)\s+(\S+)\s+([\d.eE+-]+)f", line)
        if m:
            out.append((m.group(1), m.group(2), float(m.group(3))))
    return out


def victim(pairs):
    c = {"coupling": 0.0, "ground": 0.0, "by": {}}
    for a, b, v in pairs:
        if "VIC" not in (a, b) or a == b:
            continue
        o = b if a == "VIC" else a
        c["by"][o] = c["by"].get(o, 0) + v
        c["coupling" if o in ("NL", "NR") else "ground"] += v
    c["total"] = c["coupling"] + c["ground"]
    return c


def main():
    W = sys.argv[1]
    res = {}
    for s in L:
        for eng, fn in (("fastercap", pairs_fc), ("fastercap_galerkin", pairs_fc), ("fastercap_tol01", pairs_fc),
                        ("2.5D", pairs_25d), ("magic", pairs_magic)):
            sfx = {"fastercap": "fc", "fastercap_galerkin": "fcg", "fastercap_tol01": "fc_tol01", "2.5D": "25d",
                   "magic": "magic"}[eng]
            log = os.path.join(W, f"out_{s}_{sfx}.log")
            if eng.startswith("fastercap") and os.path.exists(log) and "didn't converge" in open(log).read():
                res.setdefault(s, {})[eng + "_NOT_CONVERGED"] = None
                continue
            p = fn(os.path.join(W, f"out_{s}_{sfx}"))
            if p:
                res.setdefault(s, {})[eng] = victim(p)
    # per-length values; end-effect from S3 (FasterCap preferred)
    per = {}
    for eng in ("fastercap", "fastercap_galerkin", "2.5D", "magic"):
        a, b = res.get("S3_dense", {}).get(eng), res.get("S3_dense_L2", {}).get(eng)
        if a and b:
            k = {q: (b[q] - a[q]) / 50.0 for q in ("total", "coupling", "ground")}
            endfrac = 1 - k["total"] * 50 / a["total"]          # fraction of the 50 um value that is end effect
            per[eng] = {"S3_interior_fF_per_um": k, "end_fraction_50um": endfrac}
    table = {}
    for s in L:
        if s == "S3_dense_L2":
            continue
        for eng, v in res.get(s, {}).items():
            if v is None:
                table.setdefault(s, {})[eng] = None
                continue
            ef = per.get(eng, per.get("fastercap", {})).get("end_fraction_50um", 0.0)
            cpu = v["total"] / L[s] * (1 - ef) if s != "S3_dense" else per.get(eng, {}).get(
                "S3_interior_fF_per_um", {}).get("total", v["total"] / L[s])
            table.setdefault(s, {})[eng] = {
                "C_total_fF": v["total"], "C_coupling_fF": v["coupling"], "C_ground_fF": v["ground"],
                "coupling_share": v["coupling"] / v["total"] if v["total"] else None,
                "C_per_um_fF": cpu, "C_scale_vs_model_incl_pitch": cpu / 0.15 * (2.81 / 2.4)}
    out = {"doc": __doc__, "raw_victim": res, "S3_per_length": per, "table": table}
    os.makedirs(os.path.join(REPO, "results", "v2.1", "pex"), exist_ok=True)
    json.dump(out, open(os.path.join(REPO, "results", "v2.1", "pex", "cap_summary.json"), "w"), indent=1)
    print(f"{'structure':12s} {'engine':9s} {'C tot fF':>8s} {'coupl':>7s} {'ground':>7s} {'share':>6s} {'fF/um':>7s} {'C x':>6s}")
    for s, d in table.items():
        for eng, v in d.items():
            if v is None:
                print(f"{s:12s} {eng}")
                continue
            print(f"{s:12s} {eng:9s} {v['C_total_fF']:8.2f} {v['C_coupling_fF']:7.2f} {v['C_ground_fF']:7.2f} "
                  f"{(v['coupling_share'] or 0):6.2f} {v['C_per_um_fF']:7.3f} {v['C_scale_vs_model_incl_pitch']:6.2f}")
    print("S3 end effect / interior:", json.dumps(per, indent=1))


if __name__ == "__main__":
    main()
