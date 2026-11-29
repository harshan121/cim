"""V2.1 Phase 1: operand aliasing and repeated-operand semantics of the kernel library.

Separates three levels of restriction:
  ISA       LOGIC / ADD_BIT / TAG_SET with two sources reject a == b (architecture-A physical
            origin: one row driven twice is a single-row access, not a two-operand access)
  kernel    kernels must produce correct results when the same field (or the same physical row,
            e.g. a shared sign / zero row) is passed as both operands
  circuit   whether architecture I could sense the same row on BL and BLB at once (not changed here)
"""
import random
import unittest

from cim.v2 import isa as I
from cim.v2 import kernels as K
from cim.v2.machine import Machine

COLS = 16


def mk(rows=64):
    m = Machine(rows=rows, cols=COLS)
    L = K.Layout(rows)
    L.init(m, 0)
    return m, L


def car(m):
    return [(m.banks[0].car >> c) & 1 for c in range(COLS)]


def wrap(v, w, signed=False):
    v &= (1 << w) - 1
    return v - (1 << w) if signed and v >> (w - 1) else v


class ISARestriction(unittest.TestCase):
    def test_two_source_same_row_rejected(self):
        m, L = mk()
        for ins in (I.LOGIC("AND", 3, 3), I.ADD_BIT(3, 3), I.TAG_SET("XOR", 3, 3)):
            with self.assertRaises(ValueError):
                m.execute(ins, 0)


class RepeatedOperands(unittest.TestCase):
    def setUp(self):
        random.seed(7)

    def vals(self, w, signed=False):
        lo, hi = (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)
        return [random.randint(lo, hi) for _ in range(COLS)]

    def test_a_plus_a(self):
        for w in (1, 4, 8):
            for signed in (False, True):
                m, L = mk()
                a = L.alloc("a", w, signed)
                d = L.alloc("d", w + 1, signed)
                t = L.row("t")
                va = self.vals(w, signed)
                K.load_lanes(m, a, va, 0)
                K.add(m, L, a, a, d, 0, tmp=t)
                self.assertEqual(K.read(m, d), [wrap(2 * x, w + 1, signed) for x in va], (w, signed))

    def test_a_plus_a_without_tmp_is_an_error_not_a_wrong_result(self):
        m, L = mk()
        a, d = L.alloc("a", 4), L.alloc("d", 4)
        K.load_lanes(m, a, self.vals(4), 0)
        with self.assertRaises(ValueError):
            K.add(m, L, a, a, d, 0)

    def test_a_minus_a(self):
        for w in (1, 4, 8):
            for signed in (False, True):
                m, L = mk()
                a, d, t = L.alloc("a", w, signed), L.alloc("d", w, signed), L.row("t")
                va = self.vals(w, signed)
                K.load_lanes(m, a, va, 0)
                K.sub(m, L, a, a, d, t, 0)
                self.assertEqual(K.read(m, d), [0] * COLS)
                self.assertEqual(car(m), [1] * COLS)            # no borrow

    def test_logic_same_field(self):
        ref = {"AND": lambda x: x, "OR": lambda x: x, "XOR": lambda x: 0, "XNOR": lambda x: 15,
               "NAND": lambda x: 15 - x, "NOR": lambda x: 15 - x}
        for fn, f in ref.items():
            m, L = mk()
            a, d = L.alloc("a", 4), L.alloc("d", 4)
            va = self.vals(4)
            K.load_lanes(m, a, va, 0)
            K.logic(m, fn, a, a, d, 0)
            self.assertEqual(K.read(m, d), [f(x) for x in va], fn)

    def test_shared_zero_extension_rows(self):
        # both operands zero-extended through the SAME constant row (shift views with one zero row)
        m, L = mk()
        a, b, d = L.alloc("a", 4), L.alloc("b", 4), L.alloc("d", 6)
        va, vb = self.vals(4), self.vals(4)
        K.load_lanes(m, a, va, 0)
        K.load_lanes(m, b, vb, 0)
        av, bv = a.shl_view(1, L.Z0), b.shl_view(1, L.Z0)        # bit 0 of both = row Z0
        K.add(m, L, av, bv, d, 0)
        self.assertEqual(K.read(m, d), [((2 * x) % 16 + (2 * y) % 16) % 64 for x, y in zip(va, vb)])

    def test_shared_sign_extension_rows(self):
        m, L = mk()
        a = L.alloc("a", 3, True)
        d = L.alloc("d", 6, True)
        t = L.row("t")
        va = self.vals(3, True)
        K.load_lanes(m, a, va, 0)
        K.add(m, L, a, a, d, 0, tmp=t)                              # sign row shared above bit 2
        self.assertEqual(K.read(m, d), [2 * x for x in va])

    def test_different_widths_and_overflow(self):
        m, L = mk()
        a, b, d = L.alloc("a", 8), L.alloc("b", 3), L.alloc("d", 8)
        va, vb = self.vals(8), self.vals(3)
        K.load_lanes(m, a, va, 0)
        K.load_lanes(m, b, vb, 0)
        K.add(m, L, a, b, d, 0)
        self.assertEqual(K.read(m, d), [(x + y) % 256 for x, y in zip(va, vb)])
        self.assertEqual(car(m), [int(x + y > 255) for x, y in zip(va, vb)])

    def test_carry_chain_all_ones(self):
        m, L = mk()
        a, b, d = L.alloc("a", 8), L.alloc("b", 8), L.alloc("d", 8)
        K.load_lanes(m, a, [255] * COLS, 0)
        K.load_lanes(m, b, [1] * COLS, 0)
        K.add(m, L, a, b, d, 0)
        self.assertEqual(K.read(m, d), [0] * COLS)
        self.assertEqual(car(m), [1] * COLS)

    def test_source_destination_aliasing(self):
        m, L = mk()
        a, b = L.alloc("a", 8), L.alloc("b", 8)
        va, vb = self.vals(8), self.vals(8)
        K.load_lanes(m, a, va, 0)
        K.load_lanes(m, b, vb, 0)
        K.add(m, L, a, b, a, 0)                                     # a <- a + b in place
        self.assertEqual(K.read(m, a), [(x + y) % 256 for x, y in zip(va, vb)])
        K.logic(m, "XOR", a, b, b, 0)                               # b <- a ^ b in place
        self.assertEqual(K.read(m, b), [((x + y) % 256) ^ y for x, y in zip(va, vb)])

    def test_masked_arithmetic_with_aliasing(self):
        m, L = mk()
        a, d, t, c = L.alloc("a", 4), L.alloc("d", 5), L.row("t"), L.row("c")
        va = self.vals(4)
        cond = [random.randint(0, 1) for _ in range(COLS)]
        K.load_lanes(m, a, va, 0)
        K.clear(m, d, 0)
        m.execute(I.WRITE(c, cond), 0)
        m.execute(I.TAG_SET("COPY", c), 0)
        K.add(m, L, a, a, d, 0, mask="TAG", tmp=t)
        self.assertEqual(K.read(m, d), [2 * x if k else 0 for x, k in zip(va, cond)])

    def test_intermediate_row_aliasing(self):
        # tmp passed as an operand must be rejected (it would be overwritten)
        m, L = mk()
        a, d, t = L.alloc("a", 4), L.alloc("d", 4), L.row("t")
        with self.assertRaises(ValueError):
            K.sub(m, L, a, K.Field((t,)), d, t, 0)

    def test_random_mixed_aliasing(self):
        for trial in range(30):
            m, L = mk()
            w = random.choice((1, 2, 4, 6, 8))
            signed = random.random() < 0.5
            a, b = L.alloc("a", w, signed), L.alloc("b", w, signed)
            d, t = L.alloc("d", w + 1, signed), L.row("t")
            va, vb = self.vals(w, signed), self.vals(w, signed)
            K.load_lanes(m, a, va, 0)
            K.load_lanes(m, b, vb, 0)
            x, y, vx, vy = random.choice([(a, a, va, va), (a, b, va, vb), (b, b, vb, vb), (b, a, vb, va)])
            K.add(m, L, x, y, d, 0, tmp=t)
            self.assertEqual(K.read(m, d), [wrap(p + q, w + 1, signed) for p, q in zip(vx, vy)], (trial, w, signed))


if __name__ == "__main__":
    unittest.main()
