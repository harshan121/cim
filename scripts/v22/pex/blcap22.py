"""Reduce the bitline-structure extractions (blstruct22.py + run_bl.sh) to per-row capacitances for col22.

  python3 scripts/v22/pex/blcap22.py <pexwork_v22_dir>   -> results/v2.2/e1_blcap.json

Per row = (C(32 rows) - C(16 rows)) / 16 (end effects removed). Victim = BL of the centre column.
  cc_in   BL <-> BLB (same column)
  cc_out  BL <-> lines of the neighbouring columns (LBL, LBLB, RBL, RBLB; summed: one aggressor per side in col22)
  cg      everything else (supply shields S*, WL straps, substrate) -> AC ground in col22
Sets: foundry (FasterCap collocation; Galerkin and 2.5D reported as cross-checks), unshielded (supply lines removed),
minpitch (the earlier S3_dense structure: min width / min space neighbours, cap_summary.json, FasterCap), none
(the schematic model, 0.18 fF to ground). In col22 the minpitch / unshielded coupling to BLB is cc_in and to the far
side neighbour is cc_out.
"""
import csv
import glob
import json
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
NEIGH = {"LBL", "LBLB", "RBL", "RBLB"}


def pairs(d):
    f = glob.glob(os.path.join(d, "**", "*FasterCap_Expanded_Netlist.csv"), recursive=True) + \
        glob.glob(os.path.join(d, "**", "*k25d_pex_netlist.csv"), recursive=True)
    if not f:
        return None
    return [(r["Net1"], r["Net2"], float(r["Capacitance [fF]"])) for r in csv.DictReader(open(f[0]), delimiter=";")]


def victim(p):
    c = {"cc_in": 0.0, "cc_out": 0.0, "cg": 0.0}
    for a, b, v in p:
        if "BL" not in (a, b) or a == b:
            continue
        o = b if a == "BL" else a
        c["cc_in" if o == "BLB" else "cc_out" if o in NEIGH else "cg"] += v
    c["total"] = sum(c.values())
    return c


def main():
    W = sys.argv[1]
    raw, conv = {}, {}
    for s in ("BLF", "BLU"):
        for n in (16, 32):
            for eng in ("fc", "fcg", "25d"):
                log = os.path.join(W, f"out_{s}_{n}_{eng}.log")
                p = pairs(os.path.join(W, f"out_{s}_{n}_{eng}"))
                if p:
                    raw[f"{s}_{n}_{eng}"] = victim(p)
                if os.path.exists(log):
                    conv[f"{s}_{n}_{eng}"] = "didn't converge" not in open(log).read()
    per = {}
    for s, name in (("BLF", "foundry"), ("BLU", "unshielded")):
        for eng in ("fc", "fcg", "25d"):
            a, b = raw.get(f"{s}_16_{eng}"), raw.get(f"{s}_32_{eng}")
            if a and b:
                per[f"{name}_{eng}"] = {k: (b[k] - a[k]) / 16.0 for k in a}
    rows = {}
    for name in ("foundry", "unshielded"):
        src = per.get(f"{name}_fc") or per.get(f"{name}_fcg")
        if src:
            rows[name] = {k: round(max(v, 0.0), 4) for k, v in src.items() if k != "total"}
    cs = json.load(open(os.path.join(REPO, "results", "v2.1", "pex", "cap_summary.json")))
    t = cs["table"]["S3_dense"]["fastercap"]
    tot = t["C_per_um_fF"] * 1.07
    cpl = tot * t["coupling_share"]
    rows["minpitch"] = {"cc_in": round(cpl / 2, 4), "cc_out": round(cpl / 2, 4), "cg": round(tot - cpl, 4)}
    rows["none"] = {"cc_in": 0.0, "cc_out": 0.0, "cg": 0.18}
    out = {"doc": __doc__, "raw_victim_fF": raw, "converged": conv, "per_row_all_engines_fF": per, "per_row_fF": rows}
    os.makedirs(os.path.join(REPO, "results", "v2.2"), exist_ok=True)
    json.dump(out, open(os.path.join(REPO, "results", "v2.2", "e1_blcap.json"), "w"), indent=1)
    print(json.dumps({"per_row_fF": rows, "converged": conv, "all": per}, indent=1))


if __name__ == "__main__":
    main()
