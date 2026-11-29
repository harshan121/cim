"""Measured control-pin load of one V2.1 column unit (transistor level, TT / SS / FF).

One column unit is instantiated alone (bitlines on 16-row lumped capacitors, precharged); every
control pin is driven by its own ideal PWL source, toggled 0 -> VDD -> 0 in its own 2 ns slot while
all other pins hold their idle levels. The charge delivered by the pin's source over each edge
gives the effective switched capacitance C = |Q| / VDD (rising and falling separately: gate,
overlap, Miller and internal-node effects included). This replaces the gate-width x 1.3 fF/um
estimate of the audit's control-loading study.

  python3 pincap21.py -> results/v2.1/pincap21.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import macro21 as M                               # noqa: E402
import simlib as S                                # noqa: E402

OUT = os.path.join(M.REPO, "results", "v2.1")
SLOT = 2e-9
E = 30e-12
PINS = {
    "i21": ["pchb", "sae1", "sae2", "t0", "t1", "t2", "t3", "k2", "k3", "arith", "arithb", "kk", "ck_res", "ck_car",
            "cset", "ck_tag", "wsrc", "wsrcb", "mtag", "mtagb", "web"],
    "i21fb": ["pchb", "sae1", "sae2", "t0", "t1", "t2", "t3", "k2", "k3", "arith", "arithb", "kk", "selr", "selrb",
              "ck_res", "ck_car", "cset", "ck_tag", "wsrc", "wsrcb", "mtag", "mtagb", "web"],
    "conv21": ["pchb", "sae", "t0", "t1", "t2", "t3", "k2", "k3", "arith", "arithb", "kk", "selr", "selrb", "ck_opa",
               "ck_res", "ck_car", "cset", "ck_tag", "wsrc", "wsrcb", "mtag", "mtagb", "web"],
    "iref": ["pchb", "sae", "pair", "sel_and", "sel_nor", "sel_or", "sel_nand", "sel_xor", "sel_xnor", "sel_sum", "ck_res",
             "ck_car", "clr", "ck_tag", "we", "wsrc", "mtag"],
}
IDLE1 = {"pchb", "arithb", "selrb", "wsrcb", "mtagb", "web"}          # idle-high pins


def job(arch, corner, vdd, temp):
    pins = PINS[arch]
    L = [f"Vdd vdd 0 {vdd}", f"Vref vref 0 {round(0.7 * vdd, 4)}", "Vz z 0 0"]
    cb = 16 * M.SEG["bl_c_fF_per_row"] * 1e-15
    L += [f"Cbl bl 0 {cb}", f"Cblb blb 0 {cb}"]
    for k, p in enumerate(pins):
        t0 = (k + 1) * SLOT
        hi = p in IDLE1
        v0, v1 = (vdd, 0) if hi else (0, vdd)
        L.append(f"V_{p} {p} 0 " + S.pwl([(0, v0), (t0, v0), (t0 + E, v1), (t0 + SLOT / 2, v1), (t0 + SLOT / 2 + E, v0)]))
    sup = "vdd vdd vdd vdd vdd vdd vdd vdd vdd 0"
    if arch == "i21":
        L.append(f"XU bl blb pchb sae1 sae2 vref t0 t1 t2 t3 k2 k3 arith arithb kk ck_res ck_car cset ck_tag z z wsrc wsrcb "
                 f"mtag mtagb web f r res car tag wen vdd vdd vdd vdd vdd vdd vdd vdd 0 col_i21")
    elif arch == "i21fb":
        L.append(f"XU bl blb pchb sae1 sae2 vref t0 t1 t2 t3 k2 k3 arith arithb kk selr selrb ck_res ck_car cset ck_tag z z "
                 f"wsrc wsrcb mtag mtagb web f r res car tag wen {sup} col_i21fb")
    elif arch == "conv21":
        L.append(f"XU bl blb pchb sae t0 t1 t2 t3 k2 k3 arith arithb kk selr selrb ck_opa ck_res ck_car cset ck_tag z z "
                 f"wsrc wsrcb mtag mtagb web f r res car tag wen {sup} col_conv21")
    else:
        L.append("XU bl blb pchb sae vref pair sel_and sel_nor sel_or sel_nand sel_xor sel_xnor sel_sum ck_res ck_car clr "
                 "ck_tag we wsrc mtag z z s_and s_nor r res car tag wen vdd vdd vdd vdd 0 vdd vdd vdd vdd vdd vdd "
                 "column_unit_v2r_audit")
    L.append(f".ic v(bl)={vdd} v(blb)={vdd}")
    t_end = (len(pins) + 2) * SLOT
    vec = [f"i(V_{p})" for p in pins]
    return (dict(body="\n".join(L), analysis=f"tran 5p {t_end}", vectors=vec, tag="pcap", corner=corner, temp=temp,
                 libs=M.LIBS), {"arch": arch, "corner": corner, "vdd": vdd, "temp": temp, "pins": pins})


def reduce(w, info):
    t = w["time"]
    vdd = info["vdd"]
    out = {}
    for k, p in enumerate(info["pins"]):
        t0 = (k + 1) * SLOT
        q1 = S.energy(t, w[f"i(V_{p})"], 1.0, t0 - 0.1e-9, t0 + SLOT / 2 - 0.1e-9)          # charge (V = 1)
        q2 = S.energy(t, w[f"i(V_{p})"], 1.0, t0 + SLOT / 2 - 0.1e-9, t0 + SLOT - 0.1e-9)
        out[p] = {"C_first_edge_fF": abs(q1) / vdd * 1e15, "C_second_edge_fF": abs(q2) / vdd * 1e15}
    return {**{k: v for k, v in info.items() if k != "pins"}, "pins": out}


def main():
    from common import run_eval
    pts = [job(a, c, v, t) for a in ("iref", "i21", "i21fb", "conv21")
           for c, v, t in (("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125))]
    res = run_eval([j for j, _ in pts], lambda i, w: reduce(w, pts[i][1]), chunk=4)
    json.dump(res, open(os.path.join(OUT, "pincap21.json"), "w"), indent=1)
    for r in res:
        if r["corner"] == "tt":
            tot = sum(max(v.values()) for v in r["pins"].values())
            print(r["arch"], r["corner"], f"sum {tot:.1f} fF", {k: round(max(v.values()), 2) for k, v in r["pins"].items()})


if __name__ == "__main__":
    main()
