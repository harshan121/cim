"""V2.1 Stage A: functional verification of the V2.1 ISA model and kernels (all architectures).
Exhaustive at small widths, randomized at 8 / 16 bits; command counts checked against the
architecture-specific formulas."""
import itertools
import random
import unittest

from cim.v21 import kernels as K
from cim.v21.machine import Machine21, ARCH, FN

COLS = 16


def mk(arch, rows=64):
    m = Machine21(rows, COLS, arch)
    L = K.Layout21(rows)
    L.init(m)
    return m, L


def vals(w, signed=False):
    lo, hi = (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)
    return [random.randint(lo, hi) for _ in range(COLS)]


def wrap(v, w, signed=False):
    v &= (1 << w) - 1
    return v - (1 << w) if signed and v >> (w - 1) else v


class TruthTables(unittest.TestCase):
    def test_all_16_functions_lut(self):
        for arch in ("i21", "i21fb", "conv21"):
            for T in range(16):
                m, L = mk(arch)
                m.execute(("WRITE", 0, (0, 0, 1, 1) * 4, None))
                m.execute(("WRITE", 1, (0, 1, 0, 1) * 4, None))
                m.execute(("OP2", 0, 1, T, "logic"))
                self.assertEqual(m.res, [(T >> (2 * a + b)) & 1 for a, b in [(0, 0), (0, 1), (1, 0), (1, 1)] * 4])

    def test_fixed_function_archs_reject_other_functions(self):
        for arch in ("iref", "i21d"):
            m, L = mk(arch)
            with self.assertRaises(ValueError):
                m.execute(("OP2", 0, 1, "ANDN", "logic"))

    def test_feedback_chain(self):
        random.seed(3)
        m, L = mk("i21fb")
        rows = [L.alloc(1)[0] for _ in range(4)]
        bits = [[random.randint(0, 1) for _ in range(COLS)] for _ in rows]
        for r, b in zip(rows, bits):
            m.execute(("WRITE", r, tuple(b), None))
        d = L.alloc(1)[0]
        K.chain(m, rows, ["XOR", "AND", "OR"], d)
        exp = [((a ^ b) & c) | e for a, b, c, e in zip(*bits)]
        self.assertEqual(m.mem[d], exp)
        self.assertEqual(len([p for p in m.log if p[0] != "WRITE"]), 4)        # OP2 + 2 OPR + WB (no spill)


class Arithmetic(unittest.TestCase):
    def setUp(self):
        random.seed(11)

    def test_add_sub_cmp_exhaustive_small(self):
        for arch in ARCH:
            for w in (1, 2, 3):
                for signed in (False, True):
                    lo, hi = (-(1 << (w - 1)), (1 << (w - 1))) if signed else (0, 1 << w)
                    pairs = list(itertools.product(range(lo, hi), repeat=2))
                    for chunk in range(0, len(pairs), COLS):
                        pp = pairs[chunk:chunk + COLS]
                        pp += [pp[0]] * (COLS - len(pp))
                        va, vb = [x for x, _ in pp], [y for _, y in pp]
                        m, L = mk(arch)
                        a, b, d, t = L.alloc(w), L.alloc(w), L.alloc(w + 1), L.alloc(1)[0]
                        m.load(a, va)
                        m.load(b, vb)
                        K.add(m, L, a, b, d, signed=signed)
                        self.assertEqual(m.peek(d, signed), [wrap(x + y, w + 1, signed) for x, y in pp], (arch, w))
                        K.sub(m, L, a, b, d, tmp=t, signed=signed)
                        self.assertEqual(m.peek(d, signed), [wrap(x - y, w + 1, signed) for x, y in pp], (arch, w))
                        K.compare_ge(m, L, a, b, tmp=t, signed=signed)
                        self.assertEqual(m.car, [int(x >= y) for x, y in pp], (arch, w, signed))

    def test_random_8_16(self):
        for arch in ARCH:
            for w in (8, 16):
                m, L = mk(arch, rows=128)
                a, b, d, t = L.alloc(w), L.alloc(w), L.alloc(w), L.alloc(1)[0]
                va, vb = vals(w), vals(w)
                m.load(a, va)
                m.load(b, vb)
                K.add(m, L, a, b, d)
                self.assertEqual(m.peek(d), [(x + y) % (1 << w) for x, y in zip(va, vb)])
                self.assertEqual(m.car, [int(x + y >= 1 << w) for x, y in zip(va, vb)])
                K.sub(m, L, a, b, d, tmp=t)
                self.assertEqual(m.peek(d), [(x - y) % (1 << w) for x, y in zip(va, vb)])
                self.assertEqual(m.car, [int(x >= y) for x, y in zip(va, vb)])

    def test_command_counts(self):
        for arch, native in (("i21fb", True), ("conv21", True), ("iref", False)):
            m, L = mk(arch)
            a, b, d, t = L.alloc(8), L.alloc(8), L.alloc(8), L.alloc(1)[0]
            n0 = len(m.log)
            K.sub(m, L, a, b, d, tmp=t)
            self.assertEqual(len(m.log) - n0, 17 if native else 33)
            n0 = len(m.log)
            K.compare_ge(m, L, a, b, tmp=t)
            self.assertEqual(len(m.log) - n0, 9 if native else 25)
            n0 = len(m.log)
            K.add(m, L, a, b, d)
            self.assertEqual(len(m.log) - n0, 17)

    def test_multiply_and_masked(self):
        for arch in ARCH:
            m, L = mk(arch, rows=128)
            a, b, p, c = L.alloc(4), L.alloc(4), L.alloc(8), L.alloc(1)[0]
            va, vb = vals(4), vals(4)
            m.load(a, va)
            m.load(b, vb)
            K.multiply(m, L, a, b, p)
            self.assertEqual(m.peek(p), [x * y for x, y in zip(va, vb)], arch)
            acc = L.alloc(6)
            cond = [random.randint(0, 1) for _ in range(COLS)]
            m.load(acc, [0] * COLS)
            m.execute(("WRITE", c, tuple(cond), None))
            K.masked_add(m, L, acc, a, c)
            self.assertEqual(m.peek(acc), [x if k else 0 for x, k in zip(va, cond)])

    def test_aliasing(self):
        for arch in ARCH:
            m, L = mk(arch)
            a, d, t = L.alloc(4), L.alloc(5), L.alloc(1)[0]
            va = vals(4)
            m.load(a, va)
            K.add(m, L, a, a, d, tmp=t)
            self.assertEqual(m.peek(d), [2 * x for x in va])
            K.logic(m, "XOR", a, a, d[:4])
            self.assertEqual(m.peek(d[:4]), [0] * COLS)


if __name__ == "__main__":
    unittest.main()
