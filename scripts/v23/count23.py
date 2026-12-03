"""V2.3 final device accounting from the ACTUAL generated netlists (brief §3 of the freeze task).

For each compared option (A0 / A1 / A2 / B0 / B1, configurations exactly as scripts/v23/ppa23.py OPTS) the netlist
body is produced by macro21.build (the same function that produced the simulated netlists), flattened through the
library subcircuits macro21.job includes, and every MOS device is classified by its instance path:

  per column  : bitcells (XC*), column unit blocks (XU<c>.*), Vref tap decap (XVT<c>)
  per row     : row gates (XRS / XRR / XSA<r> / XSB<r>), WL drivers (XWD_*)
  shared/bank : predecoders (XPD*), W5 group-enable gates (XLG* / XLB*), enable buffers (XB_*, XAB*),
                control-distribution buffers (XG_* / XL_*)

Two netlists per option:
  sim   64 rows x 4 columns + 60 virtual WL columns (the simulated circuit; virtual columns carry no devices)
  full  64 rows x 64 columns, no virtual columns (complete-macro complexity; generated, NOT simulated)

Reported: transistor count, NMOS / PMOS, sum W (um), sum W*L (um^2, gate-area proxy). Not layout area. Resistors /
capacitors of the generator are wire / Vref-routing models (estimated parasitics), listed separately.
  python3 scripts/v23/count23.py  -> results/v2.3/count23.json
"""
import json
import os
import re
import sys
from dataclasses import replace

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts")]
import macro21 as M          # noqa: E402
import audit23 as AU         # noqa: E402
import verify23 as V         # noqa: E402
import ppa23 as P            # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")

COLUMN_BLOCK = {   # column-unit sub-instance -> category of the brief's table
    "XPRE": "precharge", "XSA1": "sense amplifiers", "XSA2": "sense amplifiers", "XSA": "sense amplifiers",
    "XL": "boolean logic (lut4)", "XC": "arithmetic (carry21)", "XR": "result select (rsel21)",
    "XM": "operand mux / feedback (amux21)", "XOA": "operand storage (OPA)", "XOI": "operand storage (OPA)",
    "XRL": "RESULT register", "XCL": "CARRY register", "XTL": "TAG register",
}
WPATH_CTRL = {"XD", "XE", "XW", "XI"}     # wpath21: data select, enable select, NOR(web, en), wen inverter
ORDER = ["bitcells", "precharge", "sense amplifiers", "boolean logic (lut4)", "arithmetic (carry21)",
         "RESULT register", "CARRY register", "TAG register", "operand storage (OPA)",
         "operand mux / feedback (amux21)", "result select (rsel21)", "write drivers", "local write control",
         "reference (Vref tap decap)", "row gates", "WL drivers", "predecoders", "W5 group enable",
         "enable buffers", "control distribution"]
SCOPE = {"bitcells": "per column", "reference (Vref tap decap)": "per column", "row gates": "per row",
         "WL drivers": "per row", "predecoders": "shared", "W5 group enable": "shared", "enable buffers": "shared",
         "control distribution": "shared"}


def classify(path):
    top, *rest = path.split(".")
    if re.fullmatch(r"XC\d+_\d+", top):
        return "bitcells"
    if re.fullmatch(r"XU\d+", top):
        sub = rest[0]
        if sub == "XW":
            return "local write control" if rest[1] in WPATH_CTRL else "write drivers"
        return COLUMN_BLOCK[sub]
    if re.fullmatch(r"XVT\d+", top):
        return "reference (Vref tap decap)"
    if re.fullmatch(r"X(RS|RR|SA|SB)\d+", top):
        return "row gates"
    if top.startswith("XWD_"):
        return "WL drivers"
    if top.startswith("XPD"):
        return "predecoders"
    if re.fullmatch(r"XL[GB][ab]\d+", top):
        return "W5 group enable"
    if top.startswith("XB_") or top.startswith("XAB"):
        return "enable buffers"
    if top.startswith("XG_") or top.startswith("XL_"):
        return "control distribution"
    raise KeyError(path)


def flatten_netlist(body, subs):
    devs, rc = [], {"R": 0, "C": 0}
    for line in body.splitlines():
        tok = re.findall(r"\S+=\{[^}]*\}|\{[^}]*\}|\S+", line)
        if not tok:
            continue
        k = tok[0][0].upper()
        if k in "RC" and not tok[0].startswith("."):
            rc[k] += 1
            continue
        if k != "X":
            continue
        args = [t for t in tok[1:] if "=" not in t]
        kw = {t.split("=")[0]: t.split("=", 1)[1] for t in tok[1:] if "=" in t}
        model = args[-1]
        env = {kk: AU.ev(v, {}) for kk, v in kw.items()}
        sub = AU.flatten(subs, model, env, tok[0] + ".")
        devs += sub
    return devs, rc


def summ(devs):
    return {"T": len(devs), "nmos": sum(d["type"] == "n" for d in devs), "pmos": sum(d["type"] == "p" for d in devs),
            "sum_w_um": round(sum(d["w_um"] for d in devs), 2),
            "sum_wl_um2": round(sum(d["w_um"] * d["l_um"] for d in devs), 3)}


def account(name, rows, cols, vcols):
    arch, kw = P.OPTS[name]
    cfg = replace(V.cfg_for(arch, "tt", **kw), rows=rows, cols=cols, virtual_cols=vcols)
    prog, _ = V.program()
    ticks, wins, xp = M.schedule(cfg, [("WRITE", 0, (0,) * cols, None)])
    body = M.build(cfg, M.stimulus(cfg, ticks), {})
    subs = AU.parse()
    devs, rc = flatten_netlist(body, subs)
    cat = {}
    for d in devs:
        cat.setdefault(classify(d["path"]), []).append(d)
    out = {"arch": arch, "rowctl": cfg.rowctl, "rows": rows, "cols": cols, "virtual_cols": vcols,
           "total": summ(devs), "R_elements": rc["R"], "C_elements": rc["C"],
           "by_category": {k: summ(cat[k]) for k in ORDER if k in cat}}
    # per-unit normalisation
    pc = {k: v for k, v in cat.items() if SCOPE.get(k, "per column") == "per column"}
    out["per_column"] = {k: summ(v) | {"T": len(v) / cols} for k, v in pc.items()}
    out["per_column_unit_T"] = sum(len(v) for k, v in pc.items() if k not in ("bitcells", "reference (Vref tap decap)")) / cols
    out["per_column_unit_nmos"] = sum(sum(d["type"] == "n" for d in v) for k, v in pc.items()
                                      if k not in ("bitcells", "reference (Vref tap decap)")) / cols
    out["per_column_unit_sum_w_um"] = round(sum(d["w_um"] for k, v in pc.items()
                                                if k not in ("bitcells", "reference (Vref tap decap)") for d in v) / cols, 2)
    out["per_column_unit_sum_wl_um2"] = round(sum(d["w_um"] * d["l_um"] for k, v in pc.items()
                                                  if k not in ("bitcells", "reference (Vref tap decap)") for d in v) / cols, 3)
    out["per_row_T"] = sum(len(cat.get(k, [])) for k in ("row gates", "WL drivers")) / rows
    out["shared_T"] = sum(len(cat.get(k, [])) for k in ("predecoders", "W5 group enable", "enable buffers",
                                                          "control distribution"))
    out["peripheral_T"] = len(devs) - len(cat.get("bitcells", [])) - len(cat.get("reference (Vref tap decap)", []))
    return out


def main():
    res = {"doc": __doc__, "sim": {}, "full": {}}
    for n in P.OPTS:
        res["sim"][n] = account(n, 64, 4, 60)
        res["full"][n] = account(n, 64, 64, 0)
    json.dump(res, open(os.path.join(OUT, "count23.json"), "w"), indent=1)
    print(f"{'':34s}" + "".join(f"{n:>16s}" for n in P.OPTS))
    for k in ORDER:
        cells = []
        for n in P.OPTS:
            c = res["full"][n]["by_category"].get(k)
            cells.append(f"{c['T']:>7d} ({c['nmos']}/{c['pmos']})"[-16:].rjust(16) if c else f"{'-':>16s}")
        print(f"{k:34s}" + "".join(cells))
    for key in ("per_column_unit_T", "per_column_unit_nmos", "per_column_unit_sum_w_um", "per_column_unit_sum_wl_um2",
                "per_row_T", "shared_T", "peripheral_T"):
        print(f"{key:34s}" + "".join(f"{res['full'][n][key]:>16}" for n in P.OPTS))
    print(f"{'total T 64x64':34s}" + "".join(f"{res['full'][n]['total']['T']:>16d}" for n in P.OPTS))
    print(f"{'sim circuit T (64x4+60v)':34s}" + "".join(f"{res['sim'][n]['total']['T']:>16d}" for n in P.OPTS))


if __name__ == "__main__":
    main()
