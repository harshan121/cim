"""V2.1: the transistor-level harness golden model (scripts/v21/macro21.golden) and the V2.1
functional model (cim/v21/machine.py) must agree after every command on random programs, for
every architecture (two independent implementations of the same semantics)."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "v21"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import macro21 as M21                                   # noqa: E402
from cim.v21.machine import Machine21, FN, V2_FUNCS     # noqa: E402

ROWS, COLS = 16, 4


def rand_prog(rng, arch):
    p = []
    fns = list(range(16)) if arch in ("i21", "i21fb", "conv21") else [FN[f] for f in V2_FUNCS]
    for _ in range(40):
        k = rng.random()
        a, b = rng.sample(range(ROWS), 2)
        if k < 0.15:
            p.append(("WRITE", a, tuple(rng.randint(0, 1) for _ in range(COLS)),
                      rng.choice([None, "TAG", tuple(rng.randint(0, 1) for _ in range(COLS))])))
        elif k < 0.3:
            p.append(("WB", a, rng.choice([None, "TAG"])))
        elif k < 0.55:
            modes = ["logic", "tag", "add"] + (["sub", "cmpsub"] if arch not in ("iref", "i21d") else [])
            m = rng.choice(modes)
            p.append(("OP2", a, b, rng.choice(fns) if m in ("logic", "tag") else None, m))
        elif k < 0.65 and arch in ("i21fb", "conv21"):
            m = rng.choice(["logic", "add"])
            p.append(("OPR", a, rng.choice(fns) if m == "logic" else None, m))
        elif k < 0.75:
            p.append(("READ", a, rng.choice(["COPY", "NOT"]), rng.choice(["res", "tag"])))
        else:
            d = rng.choice(["RES", "TAG", "CAR"])
            src = rng.choice([0, 1]) if d == "CAR" else rng.choice(["CAR", 0, 1])
            p.append(("LOCAL", d, src))
    return p


class Equivalence(unittest.TestCase):
    def test_random_programs(self):
        rng = random.Random(21)
        for arch in ("i21", "i21fb", "conv21", "i21d"):
            for trial in range(25):
                prog = rand_prog(rng, arch)
                if arch == "i21d":           # fixed functions only, by name
                    names = {FN[f]: f for f in V2_FUNCS}
                    prog = [(p[0], p[1], p[2], names.get(p[3], p[3]), p[4]) if p[0] == "OP2" else p for p in prog]
                mem = {(r, c): rng.randint(0, 1) for r in range(ROWS) for c in range(COLS)}
                cfg = M21.Cfg(arch=arch, rows=ROWS, cols=COLS)
                gold = M21.golden(cfg, M21.expand(cfg, prog), mem)
                m = Machine21(ROWS, COLS, arch)
                for (r, c), v in mem.items():
                    m.mem[r][c] = v
                xp = M21.expand(cfg, prog)
                gi = 0
                for p in prog:
                    m.execute(p)
                    gi += 2 if (cfg.arch == "conv21" and p[0] == "OP2") else 1
                    g = gold[gi - 1]
                    self.assertEqual(m.res, g["res"], (arch, trial, p))
                    self.assertEqual(m.car, g["car"], (arch, trial, p))
                    self.assertEqual(m.tag, g["tag"], (arch, trial, p))
                    self.assertEqual([[m.mem[r][c] for c in range(COLS)] for r in range(ROWS)],
                                     [[g["mem"][(r, c)] for c in range(COLS)] for r in range(ROWS)], (arch, trial, p))


if __name__ == "__main__":
    unittest.main()
