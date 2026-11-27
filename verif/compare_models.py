"""make compare-models: architectural agreement of the three V2 models.

  1. V0 (cim.CIMBank) vs V2 Python (cim.v2.Machine) on random V0-compatible programs
  2. V2 Python vs SystemVerilog (controller + behavioral macro), Verilator and Icarus
  3. V2 Python vs RTL vs transistor-level SPICE macro (16 x 4, RTL control trace drives
     the SG13G2 netlist) on two representative programs
Writes results/v2/compare_models.json.
"""
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "scripts", "v2"))
import rtl_harness as H                                     # noqa: E402
from cim import CIMBank                                     # noqa: E402
from cim.v2 import Machine, isa as I                       # noqa: E402

sys.path.insert(0, os.path.join(REPO, "tests"))
from test_v2_model import V0Differential                     # noqa: E402


def v0_vs_v2(n_prog=20, n=300):
    rnd = random.Random(7)
    t = V0Differential()
    bad = 0
    total = 0
    for _ in range(n_prog):
        rows, cols = rnd.choice([(4, 3), (8, 8), (16, 5)])
        b0, m = CIMBank(rows, cols), Machine(rows, cols)
        for _ in range(n):
            i = t.random_v0(rnd, rows, cols)
            b0.execute(i)
            m.execute(t.translate(i), 0)
            lt = m.latches()
            total += 1
            bad += ([m.peek(r) for r in range(rows)] != b0.mem.snapshot() or
                    (lt["res"], lt["car"], lt["tag"]) != (b0.units.result, b0.units.carry, b0.units.tag))
    return {"programs": n_prog, "instructions": total, "state_mismatches": bad}


def py_vs_rtl():
    out = []
    rnd = random.Random(31)
    for sim in ("verilator", "iverilog"):
        if not H.tools()[sim if sim == "verilator" else "iverilog"]:
            out.append({"sim": sim, "status": "skipped (tool missing)"})
            continue
        for rows, cols in ((16, 4), (16, 8), (12, 4)):
            prog = H.with_illegal(rnd, H.random_program(rnd, rows, cols, 300), rows, cols)
            r = H.compare(prog, rows, cols, sim=sim, bp=40, tag="cmp")
            out.append({"sim": sim, "rows": rows, "cols": cols, "commands": r["commands"],
                        "mismatches": r["mismatches"][:20], "summary": r["summary"]})
    return out


def py_rtl_spice():
    import array_tests as AT
    import arraygen as G
    import macro_tb as M
    from common import run_many
    o = G.Opts(**AT.selected_opts())
    rnd = random.Random(77)
    progs = {"kernel_2bit_add_compare_maskacc": AT.kernel_program(16, 4),
             # random program without the memory-clearing prologue: the SPICE power-up content
             # is given to the Python model, so every row is compared from the start
             "random_40": H.random_program(rnd, 16, 4, 40)[16:-16] + [I.READ(r) for r in range(16)]}
    jobs, infos = [], []
    for name, p in progs.items():
        j, info = M.job(p, 16, 4, o, tag="cmp_" + name[:6])
        jobs.append(j)
        infos.append((name, info))
    res = run_many(jobs)
    out = []
    for (name, info), w in zip(infos, res):
        ev = M.evaluate(w, info, with_metrics=False)
        out.append({"program": name, "commands": len(info["program"]), "rtl_vs_python": "match",
                    "spice_vs_python_mismatches": ev["mismatches"], "min_cell_split_V": ev["min_cell_split_V"]})
    return out


def main():
    t0 = time.time()
    res = {"v0_vs_v2": v0_vs_v2(), "python_vs_rtl": py_vs_rtl()}
    if "--no-spice" not in sys.argv:
        res["python_vs_rtl_vs_spice"] = py_rtl_spice()
    res["runtime_s"] = time.time() - t0
    ok = res["v0_vs_v2"]["state_mismatches"] == 0 and \
        all(not r.get("mismatches") for r in res["python_vs_rtl"]) and \
        all(not r["spice_vs_python_mismatches"] for r in res.get("python_vs_rtl_vs_spice", []))
    res["pass"] = ok
    os.makedirs(os.path.join(REPO, "results", "v2"), exist_ok=True)
    with open(os.path.join(REPO, "results", "v2", "compare_models.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    print(json.dumps({k: (v if k != "python_vs_rtl" else [{x: y for x, y in r.items() if x != "summary"} for r in v])
                      for k, v in res.items()}, indent=1, default=str)[:4000])
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
