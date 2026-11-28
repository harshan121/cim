"""make spice-array: transistor-level regression of the representative arrays.

Every cell of every configuration is instantiated. Each program runs through the
RTL controller and its control trace drives the SG13G2 macro; after every command
all cells and RES/CAR/TAG are compared with the Python golden model (which starts
from the same power-up content, so unselected-row preservation is checked).

Configurations: 2x1 (with the V1 column-equivalent 20 fF bitline load), 8x1, 16x1,
16x4 (mandatory); 32x1 and 64x1 with CIM_LEVEL=extended.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, LEVEL, run_eval, save, load      # noqa: E402
import arraygen as G                                    # noqa: E402
import macro_tb as M                                    # noqa: E402
from cim.v2 import Machine, isa as I, kernels as K      # noqa: E402


def primitives(rows, cols):
    """All primitives and derived instructions, masks, half-selected writes, read-out."""
    hi = rows - 1
    a = [(c + 1) % 2 for c in range(cols)]
    b = [(c // 2 + 1) % 2 for c in range(cols)]
    m = [1 if c % 3 == 0 else 0 for c in range(cols)]
    p = [I.WRITE(0, a), I.WRITE(hi, b), I.BROADCAST(1, 1), I.WRITE(2, [1 - x for x in a], m)]
    for fn in ("AND", "OR", "NOR", "NAND", "XOR", "XNOR"):
        p += [I.LOGIC(fn, 0, hi)]
    p += [I.LOGIC("NOT", 0), I.WRITEBACK(3), I.LOGIC("COPY", hi), I.READ(0), I.READ(hi),
          I.CARRY_SET(1), I.ADD_BIT(0, hi), I.WRITEBACK(4), I.CARRY_GET(), I.CARRY_SET(0),
          I.ADD_BIT(1 if hi != 1 else 0, hi), I.TAG_SET("CARRY"),
          I.TAG_SET("XOR", 0, hi), I.LOGIC("COPY", 1), I.WRITEBACK(5, "TAG"),     # half-selected cells
          I.TAG_SET("NOT", 0), I.MOVE(hi, 6, "TAG"), I.TAG_SET("ONE"), I.BROADCAST(7 % rows, 0, "TAG"),
          I.TAG_SET("ZERO"), I.MOVE(0, 2), I.WRITEBACK(3, m), I.RESET()]
    p += [I.READ(r) for r in range(rows)]
    return [x for x in p if all(v is None or v < rows for v in (x.a, x.b, x.d))]


def kernel_program(rows, cols):
    """2-bit add, signed compare and masked accumulate, recorded from the Python kernels."""
    m = Machine(rows=rows, cols=cols)
    L = K.Layout(rows)
    a, b, d = L.alloc("a", 2), L.alloc("b", 2), L.alloc("d", 3)
    t, c = L.row("t"), L.row("c")
    L.init(m, 0)
    K.load(m, a, [3, 1, 2, 0][:cols], 0)
    K.load(m, b, [1, 3, 2, 3][:cols], 0)
    K.add(m, L, a, b, d, 0)
    K.compare(m, L, "<", a, b, c, t, False, 0)
    K.masked_accumulate(m, L, d, b, c, 0)
    K.read(m, d, 0)
    return [ins for _, ins in m.program]


def configs():
    cfg = [("2x1", 2, 1, dict(c_bl_extra=20e-15)), ("8x1", 8, 1, {}), ("16x1", 16, 1, {}),
           ("16x4", 16, 4, {})]
    if LEVEL == "extended":
        cfg += [("32x1", 32, 1, {}), ("64x1", 64, 1, {})]
    return cfg


def main():
    jobs, meta = [], []
    for name, rows, cols, kw in configs():
        o = G.Opts(**selected_opts(), **kw)
        progs = [("primitives", primitives(rows, cols))]
        if (rows, cols) == (16, 4):
            progs.append(("kernel", kernel_program(rows, cols)))
        for pname, prog in progs:
            j, info = M.job(prog, rows, cols, o, tag=f"arr{name}{pname}")
            jobs.append(j)
            meta.append((name, pname, rows, cols, info))
    t0 = time.time()
    evs = run_eval(jobs, lambda i, w: M.evaluate(w, meta[i][4]), chunk=2)
    out = {"level": LEVEL, "opts": {k: v for k, v in vars(G.Opts(**selected_opts())).items()},
           "results": [], "runtime_s": time.time() - t0, "tools": S.tool_versions()}
    for (name, pname, rows, cols, info), ev in zip(meta, evs):
        mt = ev["metrics"]
        comp = [x for x in mt if x.get("guard_low_mV") is not None and len(x.get("rows", [])) == 2]
        half = [x["half_select_disturb_V"] for x in mt if x.get("masked_off_columns")]
        out["results"].append({
            "config": name, "program": pname, "rows": rows, "cols": cols,
            "commands": len(info["program"]), "mismatches": ev["mismatches"],
            "pass": not ev["mismatches"], "min_cell_split_V": ev["min_cell_split_V"],
            "transistors": G.transistor_count(rows, cols)["total"],
            "two_row_guard_low_mV": min((x["guard_low_mV"] for x in comp), default=None),
            "two_row_guard_high_mV": min((x["guard_high_mV"] for x in comp if x["guard_high_mV"] is not None), default=None),
            "two_row_disturb_V": max((x["disturb_max_V"] for x in comp), default=None),
            "half_select_disturb_V": max(half) if half else None,
            "write_flip_ps": max((x["write_flip_ps_max"] or 0) for x in mt if "write_flip_ps_max" in x),
            "metrics": mt})
        r = out["results"][-1]
        print(name, pname, "PASS" if r["pass"] else "FAIL", r["commands"], "cmds",
              {k: r[k] for k in ("two_row_guard_low_mV", "two_row_guard_high_mV", "two_row_disturb_V",
                                 "half_select_disturb_V", "min_cell_split_V")})
    out["pass"] = all(r["pass"] for r in out["results"])
    print(save("array_tests.json" if LEVEL != "extended" else "array_tests_extended.json", out))
    return 0 if out["pass"] else 1


def selected_opts():
    """Operating point chosen by make spice-characterize (results/v2/operating_point_v2.json)."""
    try:
        return load("operating_point_v2.json")["opts"]
    except FileNotFoundError:
        return {}


if __name__ == "__main__":
    sys.exit(main())
