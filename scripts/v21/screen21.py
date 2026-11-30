"""V2.1 Stage B / C screening of the column candidates in the common harness (16 x 4 physical macro,
64-column wordline, flat control buffers - the validated macro's conditions).

  python3 screen21.py <arch> <corner> <vdd> <temp> [t_sa] [t_dev] [tag] [t_lset] [t_sa_load] [read_single] [dvref_mV]

dvref_mV: Vref perturbation (absolute offset from the nominal 0.70 x VDD; perturbation tests only).

Program (per architecture, only natively supported operations):
  writes of rows 0 / 15 holding all four operand combinations across the 4 columns
  OP2 AND OR XOR XNOR NAND NOR (RES), AND -> TAG
  CAR<-0, ADD, CAR<-1, ADD, WB, READ
  native: CAR<-1, SUB, CAR<-1, CMPSUB (carry only)
  local transfers: RES<-CAR, TAG<-CAR, TAG<-1, RES<-0
  masked WB (TAG), READ
  feedback (i21fb, conv21): OPR XOR, OPR AND, OPR ADD chain, WB, READ
Evidence: results/v2.1/evidence/scr_<arch>_<corner>_<vdd>_<temp>[_tag]/
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import macro21 as M                               # noqa: E402
import evidence as EV                             # noqa: E402


def program(arch):
    p = [("WRITE", 0, (0, 0, 1, 1), None), ("WRITE", 15, (0, 1, 0, 1), None)]
    p += [("OP2", 0, 15, fn, "logic") for fn in ("AND", "OR", "XOR", "XNOR", "NAND", "NOR")]
    p += [("OP2", 0, 15, "AND", "tag"), ("LOCAL", "CAR", 0), ("OP2", 0, 15, None, "add"),
          ("LOCAL", "CAR", 1), ("OP2", 0, 15, None, "add"), ("WB", 3, None), ("READ", 3)]
    if arch not in ("iref", "i21d"):
        p += [("LOCAL", "CAR", 1), ("OP2", 0, 15, None, "sub"), ("LOCAL", "CAR", 1), ("OP2", 0, 15, None, "cmpsub")]
    p += [("LOCAL", "RES", "CAR"), ("LOCAL", "TAG", "CAR"), ("WB", 5, "TAG"), ("LOCAL", "TAG", 1),
          ("LOCAL", "RES", 0), ("WB", 6, None), ("READ", 5)]
    if arch in ("i21fb", "conv21"):
        p += [("READ", 0), ("OPR", 15, "XOR", "logic"), ("OPR", 3, "AND", "logic"), ("LOCAL", "CAR", 0),
              ("OPR", 15, None, "add"), ("WB", 7, None), ("READ", 7)]
    return p


def main():
    arch, corner = sys.argv[1], sys.argv[2]
    vdd, temp = float(sys.argv[3]), int(float(sys.argv[4]))
    tsa = int(sys.argv[5]) if len(sys.argv) > 5 else 28
    tdev = int(sys.argv[6]) if len(sys.argv) > 6 else 26
    tag = sys.argv[7] if len(sys.argv) > 7 else ""
    tlset = int(sys.argv[8]) if len(sys.argv) > 8 else 8
    tsal = int(sys.argv[9]) if len(sys.argv) > 9 else 0
    rs = len(sys.argv) > 10 and sys.argv[10] == "1"
    kv = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)          # key=value Cfg overrides (studies)
    sys.argv = [a for a in sys.argv if "=" not in a]
    dvref = float(sys.argv[11]) if len(sys.argv) > 11 else 0.0
    cfg = M.Cfg(arch=arch, rows=16, cols=4, corner=corner, vdd=vdd, temp=temp, virtual_cols=60, t_sa=tsa, t_dev=tdev,
                t_lset=tlset, t_sa_load=tsal, read_single=rs,
                vref_ratio=0.70 + dvref / 1000.0 / vdd, **{k: int(v) for k, v in kv.items()})
    prog = program(arch)
    mem = M.random_mem(16, 4)
    j, info = M.job(cfg, prog, mem, tag="scr")
    name = f"scr_{arch}_{corner}_{vdd}_{temp}" + (f"_{tag}" if tag else "")

    def reduce(i, w):
        ev = M.evaluate(w, info)
        ev["cfg"] = cfg.__dict__
        return ev
    res = EV.run_keep([j], [name], reduce=reduce, workers=1,
                      metas=[{"cfg": cfg.__dict__, "program": [str(x) for x in prog]}])[0]
    print(name, "mismatches", res["n_mismatch"], "setup", res["res_setup_slack_min_ps"], "hold",
          res["res_hold_slack_min_ps"], "opa", res.get("opa_setup_slack_min_ps"), "margin", res["sense_margin_min_mV"], "disturb", round(res["disturb_max_V"], 3))
    for m in res["mismatches"][:6]:
        print("   ", m)


if __name__ == "__main__":
    main()
