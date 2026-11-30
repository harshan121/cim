"""V2.1 Phase 13: physically instantiated arrays (every cell and every column unit explicit; no
virtual columns), hierarchical control distribution, 4 T wordline drivers.

  python3 scale21.py <arch> <rows> <cols> <corner> <vdd> <temp> [t_sa] [t_dev] [t_lset] [read_single] [t_sa_load]

Program: two-operand logic and arithmetic with near / far operand rows, native subtract and
carry-only compare, RES-feedback chain (I+, B2), local transfers, masked / unmasked writebacks,
reads, ordinary writes (write success of the 4 T driver). Every column of the accessed rows, plus
the first and last row, is checked against the golden model after every command.
Evidence: results/v2.1/evidence/scale_<arch>_<R>x<C>_<corner>_<vdd>_<temp>/
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import macro21 as M                               # noqa: E402
import evidence as EV                             # noqa: E402


def program(arch, R, C):
    far = R - 1
    mid = R // 2
    pat = lambda k: tuple((c >> k) & 1 for c in range(C))
    p = [("WRITE", 0, pat(0), None), ("WRITE", far, pat(1), None),
         ("OP2", 0, far, "XOR", "logic"), ("WB", mid, None),
         ("LOCAL", "CAR", 0), ("OP2", 0, far, None, "add"), ("OP2", mid, 1, None, "add"), ("WB", 2, None),
         ("LOCAL", "CAR", 1), ("OP2", 0, far, None, "sub"), ("LOCAL", "CAR", 1), ("OP2", far, 0, None, "cmpsub"),
         ("LOCAL", "RES", "CAR"), ("LOCAL", "TAG", "CAR"), ("WB", 3, "TAG")]
    if arch in ("i21fb", "conv21"):
        p += [("READ", far), ("OPR", 0, "AND", "logic"), ("OPR", mid, "OR", "logic"), ("WB", 4, None)]
    p += [("READ", mid), ("READ", 2)]
    return p


def main():
    arch, R, C = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    corner, vdd, temp = sys.argv[4], float(sys.argv[5]), int(float(sys.argv[6]))
    tsa = int(sys.argv[7]) if len(sys.argv) > 7 else 28
    tdev = int(sys.argv[8]) if len(sys.argv) > 8 else 26
    tlset = int(sys.argv[9]) if len(sys.argv) > 9 else 10
    rs = len(sys.argv) > 10 and sys.argv[10] == "1"
    tsal = int(sys.argv[11]) if len(sys.argv) > 11 else 0
    group = 16 if C >= 16 else C
    cfg = M.Cfg(arch=arch, rows=R, cols=C, corner=corner, vdd=vdd, temp=temp, t_sa=tsa, t_dev=tdev, t_lset=tlset,
                wl_driver="inv2", group=group, gbuf_wn=2.4, lbuf_wn=2.4, read_single=rs, t_sa_load=tsal)
    prog = program(arch, R, C)
    mem = M.random_mem(R, C, seed=7)
    j, info = M.job(cfg, prog, mem, tag="scl")
    name = f"scale_{arch}_{R}x{C}_{corner}_{vdd}_{temp}" + ("_rs" if rs else "")

    def reduce(i, w):
        ev = M.evaluate(w, info)
        ev["cfg"] = cfg.__dict__
        ev["probe_cells"] = len(info["probe"])
        return ev
    sig = lambda k: not (k.startswith("v(q") and "_" in k and int(k[3:].split("_")[0].lstrip("b")) not in (0, R - 1))
    res = EV.run_keep([j], [name], reduce=reduce, workers=1, signals=None,
                      metas=[{"cfg": cfg.__dict__, "program": [str(x) for x in prog]}])[0]
    print(name, "mismatches", res["n_mismatch"], "setup", res["res_setup_slack_min_ps"], "hold",
          res["res_hold_slack_min_ps"], "margin", res["sense_margin_min_mV"], "disturb", round(res["disturb_max_V"], 3),
          "E", round(res["energy_total_fJ"]))
    for m in res["mismatches"][:6]:
        print("   ", m)


if __name__ == "__main__":
    main()
