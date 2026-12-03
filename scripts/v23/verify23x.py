"""V2.3 freeze: supplementary ISA-coverage verification of the frozen design (same circuit, schedule, strict checks
and guard as scripts/v23/verify23.py; only the program differs).

verify23 covers WRITE (masked / unmasked), fused logic / add / sub -> row, cmpsub, LOCAL CAR <- 0 / 1, CAR -> row,
READ -> TAG (COPY), READ + TAG-masked write, in-place logic and external READ. The frozen ISA (cim/v23/model.py) and
its kernels also use the forms below, which verify23 does not exercise on the frozen column / schedule:

  OP mode=tag (TAG <- F(A, B))                       LOCAL TAG <- 1 / 0 / CAR      READ NOT -> TAG (select, max)
  fused add -> row with TAG mask (multiply step)     STORE_CAR with TAG mask / command mask
  fused logic -> row with a command mask             inverted MOVE (READ NOT -> row)
  OP add without destination (CAR only, R dropped)   in-place add (dest = port-A source row)

  python3 scripts/v23/verify23x.py [corner ...]   -> results/v2.3/verify23x_i21_<corner>.json
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts")]
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402
import verify23 as V         # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")


def program():
    a, b = V.RA, V.RB                                      # rows 0 / 63: a = (0, 0, 1, 1), b = (0, 1, 0, 1)
    P = [
        ("LOCAL", "TAG", 1),                               # TAG <- 1
        ("OP2", a, b, "XOR", "tag"),                       # TAG <- A xor B = (0, 1, 1, 0)
        ("READ", 5, "NOT", "tag"),                         # TAG <- NOT M[5]
        ("LOCAL", "TAG", 0),                               # TAG <- 0
        ("OP2", b, a, "OR", "tag"),                        # TAG <- (0, 1, 1, 1)
        ("LOCAL", "CAR", 1),
        ("OP2", a, b, None, "add"), ("WB", 20, "TAG"),     # multiply step: fused add, TAG-masked write
        ("LOCAL", "RES", "CAR"), ("WB", 21, "TAG"),        # STORE_CAR, TAG mask
        ("LOCAL", "RES", "CAR"), ("WB", 22, (1, 0, 1, 0)),  # STORE_CAR, command mask
        ("OP2", a, b, "NAND", "logic"), ("WB", 23, (0, 1, 1, 0)),   # fused logic, command mask
        ("READ", 5, "COPY", "tag"),                        # TAG <- (0, 1, 0, 0) so that TAG <- CAR changes it
        ("LOCAL", "TAG", "CAR"),                           # TAG <- CAR = (0, 1, 1, 1)
        ("LOCAL", "CAR", 0),
        ("OP2", a, b, None, "add"),                        # OP add without destination: CAR only
        ("READ", b, "NOT"), ("WB", 24, None),              # inverted MOVE
        ("OP2", 20, a, None, "add"), ("WB", 20, None),     # in-place add (dest = port-A source)
        ("READ", 24),                                      # external read of the inverted move
        ("READ", 20),
    ]
    mem = M.random_mem(V.R, V.C, seed=23)
    for c in range(V.C):
        mem[(a, c)] = (0, 0, 1, 1)[c]
        mem[(b, c)] = (0, 1, 0, 1)[c]
        mem[(5, c)] = (0, 1, 0, 0)[c]
    return P, mem


def run_one(corner):
    cfg = V.cfg_for("i21", corner)
    P, mem = program()
    j, info = M.job(cfg, P, mem, tag=f"v23x_{corner}")
    V.probes(cfg, j)
    w = S.run(**j)
    ev = M.evaluate(w, info)
    st = V.strict(w, info)
    mg = [m.get("sense_margin_min_mV") for m in ev["commands"] if m.get("sense_margin_min_mV") is not None]
    res = {"doc": __doc__, "arch": "i21", "corner": corner, "cfg": {k: v for k, v in vars(cfg).items()},
           "guard_mV": V.GUARD_mV[corner], "program": [str(p) for p in P], "windows_ticks": info["wins"],
           "golden_states": [{"res": g["res"], "car": g["car"], "tag": g["tag"]}
                             for g in M.golden(cfg, info["xp"], info["ic_mem"], info["ic_latch"])],
           "harness_evaluate": {k: v for k, v in ev.items() if k != "commands"},
           "per_command": [{k: v for k, v in m.items() if k not in ("res_hold_slack_ps",)} for m in ev["commands"]],
           "strict": st, "sense_margin_min_mV": min(mg) if mg else None}
    res["sense_margin_ok"] = bool(mg) and min(mg) >= V.GUARD_mV[corner]
    res["PASS"] = st["n_strict_fail"] == 0 and res["sense_margin_ok"] and ev["n_mismatch"] == 0
    json.dump(res, open(os.path.join(OUT, f"verify23x_i21_{corner}.json"), "w"), indent=1, default=str)
    print("verify23x", corner, "PASS" if res["PASS"] else "FAIL", "strict", st["n_strict_fail"], "mism",
          ev["n_mismatch"], "margin", res["sense_margin_min_mV"], "guard", V.GUARD_mV[corner],
          "WL@SAE", round(st["wl_far_max_at_sae_V"], 3), "WL@PRE", round(st["wl_far_max_at_precharge_V"], 3),
          "disturb", round(ev["disturb_max_V"], 3), "setup", ev["res_setup_slack_min_ps"], flush=True)


if __name__ == "__main__":
    cs = sys.argv[1:] or ["ss", "tt", "ff"]
    with ThreadPoolExecutor(len(cs)) as ex:
        list(ex.map(run_one, cs))
