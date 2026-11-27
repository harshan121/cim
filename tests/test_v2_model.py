"""V2 functional model and kernel verification (python -m unittest)."""
import random
import unittest

from cim import CIMBank
from cim import isa as v0
from cim.v2 import isa as I
from cim.v2 import kernels as K
from cim.v2.machine import Machine, to_bits

TRUTH = {"AND": lambda a, b: a & b, "OR": lambda a, b: a | b, "NOR": lambda a, b: 1 - (a | b),
         "NAND": lambda a, b: 1 - (a & b), "XOR": lambda a, b: a ^ b, "XNOR": lambda a, b: 1 - (a ^ b)}


def lanes_of(pairs):
    return [a for a, _ in pairs], [b for _, b in pairs]


class Boolean(unittest.TestCase):
    def test_exhaustive_two_input(self):
        m = Machine(rows=4, cols=4)
        m.load(0, [0, 0, 1, 1])
        m.load(1, [0, 1, 0, 1])
        for fn, f in TRUTH.items():
            m.execute(I.LOGIC(fn, 0, 1), 0)
            self.assertEqual(m.latches()["res"], [f(a, b) for a, b in zip([0, 0, 1, 1], [0, 1, 0, 1])], fn)
            m.execute(I.TAG_SET(fn, 0, 1), 0)      # same function into TAG
            self.assertEqual(m.latches()["tag"], m.latches()["res"], fn)

    def test_one_input(self):
        m = Machine(rows=2, cols=2)
        m.load(0, [0, 1])
        m.execute(I.NOT(0), 0)
        self.assertEqual(m.latches()["res"], [1, 0])
        m.execute(I.LOGIC("COPY", 0), 0)
        self.assertEqual(m.latches()["res"], [0, 1])
        self.assertEqual(m.execute(I.READ(0), 0), [0, 1])

    def test_exhaustive_full_adder(self):
        cases = [(a, b, c) for a in (0, 1) for b in (0, 1) for c in (0, 1)]
        m = Machine(rows=4, cols=8)
        m.load(0, [a for a, _, _ in cases])
        m.load(1, [b for _, b, _ in cases])
        m.load(2, [c for _, _, c in cases])
        m.load(3, [c for _, _, c in cases])
        m.execute(I.CARRY_SET(0), 0)
        m.execute(I.ADD_BIT(2, 3), 0)               # cout = c (c + c + 0), loads the carry
        self.assertEqual(m.latches()["car"], [c for _, _, c in cases])
        m.execute(I.ADD_BIT(0, 1), 0)
        self.assertEqual(m.latches()["res"], [a ^ b ^ c for a, b, c in cases])
        self.assertEqual(m.latches()["car"], [int(a + b + c >= 2) for a, b, c in cases])

    def test_carry_and_tag_access(self):
        m = Machine(rows=2, cols=3)
        m.execute(I.CARRY_SET(1), 0)
        self.assertEqual(m.latches()["car"], [1, 1, 1])
        m.execute(I.CARRY_GET(), 0)
        self.assertEqual(m.latches()["res"], [1, 1, 1])
        m.execute(I.TAG_SET("CARRY"), 0)
        self.assertEqual(m.latches()["tag"], [1, 1, 1])
        m.execute(I.TAG_SET("ZERO"), 0)
        self.assertEqual(m.latches()["tag"], [0, 0, 0])
        m.execute(I.TAG_SET("ONE"), 0)
        self.assertEqual(m.latches()["tag"], [1, 1, 1])
        m.load(0, [1, 0, 1])
        m.execute(I.WRITE(1, [1, 1, 1]), 0)
        m.execute(I.RESET(), 0)
        self.assertEqual(m.latches(), {"res": [0] * 3, "car": [0] * 3, "tag": [0] * 3})
        self.assertEqual(m.peek(0), [1, 0, 1])      # RESET does not clear memory
        self.assertEqual(m.peek(1), [1, 1, 1])


class Masking(unittest.TestCase):
    def test_masked_writes_preserve_other_lanes_and_rows(self):
        m = Machine(rows=6, cols=4)
        for r in range(6):
            m.load(r, [(r >> c) & 1 ^ (c & 1) for c in range(4)])
        before = [m.peek(r) for r in range(6)]
        m.execute(I.TAG_SET("COPY", 0), 0)
        tag = m.latches()["tag"]
        m.execute(I.LOGIC("NOT", 1), 0)
        res = m.latches()["res"]
        m.execute(I.MASK_WRITEBACK(3), 0)
        for r in range(6):
            exp = [res[c] if (r == 3 and tag[c]) else before[r][c] for c in range(4)]
            self.assertEqual(m.peek(r), exp)
        m.execute(I.WRITE(4, [1, 1, 1, 1], mask=[0, 1, 0, 0]), 0)
        self.assertEqual(m.peek(4), [before[4][0], 1, before[4][2], before[4][3]])
        m.execute(I.BROADCAST(5, 0, "TAG"), 0)
        self.assertEqual(m.peek(5), [0 if tag[c] else before[5][c] for c in range(4)])

    def test_masks_do_not_gate_latches(self):
        m = Machine(rows=3, cols=4)
        m.load(0, [1, 1, 0, 0])
        m.load(1, [1, 0, 1, 0])
        m.execute(I.TAG_SET("ZERO"), 0)
        m.execute(I.CARRY_SET(0), 0)
        m.execute(I.ADD_BIT(0, 1), 0)
        self.assertEqual(m.latches()["car"], [1, 0, 0, 0])   # all lanes, TAG = 0
        m.execute(I.MASK_WRITEBACK(2), 0)
        self.assertEqual(m.peek(2), [0, 0, 0, 0])

    def test_carry_isolation_between_columns(self):
        m = Machine(rows=17, cols=4)
        L = K.Layout(17)
        a = L.alloc("a", 4); b = L.alloc("b", 4); d = L.alloc("d", 4)
        L.init(m, 0)
        K.load(m, a, [15, 0, 15, 0], 0)
        K.load(m, b, [1, 0, 0, 15], 0)
        K.add(m, L, a, b, d, 0)
        self.assertEqual(K.read(m, d), [0, 0, 15, 15])
        self.assertEqual(m.latches()["car"], [1, 0, 0, 0])


class Invalid(unittest.TestCase):
    def setUp(self):
        self.m = Machine(rows=4, cols=4)

    def bad(self, ins):
        st = [list(b.mem) for b in self.m.banks], dict(self.m.stats)
        with self.assertRaises((ValueError, TypeError)):
            self.m.execute(ins, 0)
        self.assertEqual(st, ([list(b.mem) for b in self.m.banks], dict(self.m.stats)))

    def test_rejected(self):
        self.bad(I.READ(4))
        self.bad(I.READ(-1))
        self.bad(I.LOGIC("AND", 1, 1))
        self.bad(I.LOGIC("AND", 1))
        self.bad(I.LOGIC("NOT", 1, 2))
        self.bad(I.LOGIC("FOO", 1, 2))
        self.bad(I.ADD_BIT(2, 2))
        self.bad(I.WRITE(0, [1, 0]))
        self.bad(I.WRITE(0, [1, 0, 1, 2]))
        self.bad(I.WRITE(0, [1, 0, 1, 0], mask=[1, 1]))
        self.bad(I.CARRY_SET(2))
        self.bad(I.Instr("CARRY_SET"))
        self.bad(I.Instr("TAG_SET", src="BAD"))
        self.bad(I.Instr("JUMP"))
        self.bad(I.Instr("READ", a=0, d=1))
        self.bad(I.BROADCAST(9, 1))
        self.bad("READ 0")

    def test_boundaries(self):
        m = Machine(rows=8, cols=1)
        m.execute(I.WRITE(7, [1]), 0)
        m.execute(I.WRITE(0, [1]), 0)
        m.execute(I.LOGIC("AND", 0, 7), 0)
        self.assertEqual(m.latches()["res"], [1])
        big = Machine(rows=256, cols=256)
        big.execute(I.BROADCAST(255, 1), 0)
        self.assertEqual(sum(big.peek(255)), 256)


class V0Differential(unittest.TestCase):
    """V2 executes V0 programs (translated 1:1) with identical architectural state."""

    @staticmethod
    def translate(i):
        if i.op == "READ":
            return I.READ(i.a)
        if i.op == "WRITE":
            return I.WRITE(i.dest, i.data, i.mask)
        if i.op == "COPY":
            return I.MOVE(i.a, i.dest)
        if i.op == "LOGIC":
            return I.LOGIC({"PASS": "COPY"}.get(i.fn, i.fn), i.a, i.b)
        if i.op == "ADD_BIT":
            return I.ADD_BIT(i.a, i.b)
        if i.op == "CLEAR_CARRY":
            return I.CARRY_SET(0)
        if i.op == "SET_TAG":
            return I.TAG_SET("COPY", i.a)
        if i.op == "CLEAR_TAG":
            return I.TAG_SET("ZERO")
        if i.op == "SET_ALL_TAGS":
            return I.TAG_SET("ONE")
        if i.op == "WRITE_RESULT":
            return I.WRITEBACK(i.dest)
        if i.op == "MASKED_WRITE_RESULT":
            return I.MASK_WRITEBACK(i.dest)
        raise ValueError(i.op)

    def random_v0(self, rnd, rows, cols):
        r = lambda: rnd.randrange(rows)            # noqa: E731
        bits = lambda: [rnd.randint(0, 1) for _ in range(cols)]   # noqa: E731
        k = rnd.randrange(12)
        if k == 0:
            return v0.WRITE(r(), bits(), bits() if rnd.random() < .5 else None)
        if k == 1:
            return v0.READ(r())
        if k == 2:
            a, b = rnd.sample(range(rows), 2)
            return v0.COPY(a, b)
        if k == 3:
            a, b = rnd.sample(range(rows), 2)
            return v0.LOGIC(rnd.choice(list(TRUTH)), a, b)
        if k == 4:
            return v0.LOGIC(rnd.choice(["NOT", "PASS"]), r())
        if k == 5:
            a, b = rnd.sample(range(rows), 2)
            return v0.ADD_BIT(a, b)
        return [v0.CLEAR_CARRY(), v0.SET_TAG(r()), v0.CLEAR_TAG(), v0.SET_ALL_TAGS(),
                v0.WRITE_RESULT(r()), v0.MASKED_WRITE_RESULT(r())][k - 6]

    def test_random_programs(self):
        rnd = random.Random(7)
        for trial in range(20):
            rows, cols = rnd.choice([(4, 3), (8, 8), (16, 5)])
            b0, m = CIMBank(rows, cols), Machine(rows, cols)
            for _ in range(300):
                i = self.random_v0(rnd, rows, cols)
                b0.execute(i)
                m.execute(self.translate(i), 0)
                self.assertEqual([m.peek(r) for r in range(rows)], b0.mem.snapshot())
                lt = m.latches()
                self.assertEqual((lt["res"], lt["car"], lt["tag"]),
                                 (b0.units.result, b0.units.carry, b0.units.tag), i)


def setup(cols, widths, signed=False, rows=None, extra=4):
    rows = rows or (sum(widths) + extra + 3)
    m = Machine(rows=rows, cols=cols)
    L = K.Layout(rows)
    fs = [L.alloc(f"f{i}", w, signed) for i, w in enumerate(widths)]
    tmp = [L.row(f"t{i}") for i in range(extra)]
    L.init(m, 0)
    return m, L, fs, tmp


def wrap(v, w, signed):
    v %= 1 << w
    return v - (1 << w) if signed and v >> (w - 1) else v


class Arithmetic(unittest.TestCase):
    def check_binary(self, w, signed, pairs):
        A, B = lanes_of(pairs)
        n = len(pairs)
        # add / sub
        m, L, (a, b, d), (t, *_rest) = setup(n, [w, w, w], signed)
        K.load_lanes(m, a, A, 0); K.load_lanes(m, b, B, 0)
        K.add(m, L, a, b, d, 0)
        self.assertEqual(K.read(m, d), [wrap(x + y, w, signed) for x, y in pairs])
        if not signed:
            self.assertEqual(m.latches()["car"], [int(x + y >= 1 << w) for x, y in pairs])
        K.sub(m, L, a, b, d, t, 0)
        self.assertEqual(K.read(m, d), [wrap(x - y, w, signed) for x, y in pairs])
        if not signed:
            self.assertEqual(m.latches()["car"], [int(x >= y) for x, y in pairs])
        # compare / equal
        for rel, f in (("<", lambda x, y: x < y), ("<=", lambda x, y: x <= y),
                       (">", lambda x, y: x > y), (">=", lambda x, y: x >= y)):
            K.compare(m, L, rel, a, b, d[0], t, signed, 0)
            self.assertEqual(m.peek(d[0]), [int(f(x, y)) for x, y in pairs], (rel, w, signed))
            self.assertEqual(m.latches()["tag"], m.peek(d[0]))
        K.equal(m, a, b, d[0], 0)
        self.assertEqual(m.peek(d[0]), [int(x == y) for x, y in pairs])
        # multiply (exact 2w and truncated w)
        m, L, (a, b, p, nb), _ = setup(n, [w, w, 2 * w, w], signed)
        K.load_lanes(m, a, A, 0); K.load_lanes(m, b, B, 0)
        K.multiply(m, L, a, b, p, nb, 0)
        self.assertEqual(K.read(m, p), [wrap(x * y, 2 * w, signed) for x, y in pairs], (w, signed))
        K.multiply(m, L, a, b, p.slice(0, w), nb, 0)
        self.assertEqual(K.read(m, p.slice(0, w)), [wrap(x * y, w, signed) for x, y in pairs])

    def test_exhaustive_4bit_unsigned(self):
        self.check_binary(4, False, [(x, y) for x in range(16) for y in range(16)])

    def test_exhaustive_4bit_signed(self):
        self.check_binary(4, True, [(x, y) for x in range(-8, 8) for y in range(-8, 8)])

    def test_exhaustive_small_widths(self):
        for w in (1, 2):
            self.check_binary(w, False, [(x, y) for x in range(1 << w) for y in range(1 << w)])
            r = range(-(1 << (w - 1)), 1 << (w - 1))
            self.check_binary(w, True, [(x, y) for x in r for y in r])

    def test_random_wide(self):
        rnd = random.Random(11)
        for w in (8, 16, 32):
            lo, hi = -(1 << (w - 1)), (1 << (w - 1)) - 1
            edge = [(0, 0), (hi, hi), (lo, lo), (lo, hi), (hi, lo), (-1, 1), (lo, -1)]
            pairs = edge + [(rnd.randint(lo, hi), rnd.randint(lo, hi)) for _ in range(57)]
            self.check_binary(w, True, pairs)
            u = [(x % (1 << w), y % (1 << w)) for x, y in pairs]
            self.check_binary(w, False, u)

    def test_signed_overflow_flag(self):
        pairs = [(x, y) for x in range(-8, 8) for y in range(-8, 8)]
        m, L, (a, b, d), (t, ov, *_r) = setup(256, [4, 4, 4], True)
        K.load_lanes(m, a, [x for x, _ in pairs], 0); K.load_lanes(m, b, [y for _, y in pairs], 0)
        K.add_signed(m, L, a, b, d, ovf=ov, tmp=t, bank=0)
        self.assertEqual(m.peek(ov), [int(not -8 <= x + y <= 7) for x, y in pairs])

    def test_mixed_widths_extension(self):
        m, L, (a, b, d), _ = setup(4, [3, 5, 6], signed=True)
        K.load_lanes(m, a, [-4, 3, -1, 2], 0); K.load_lanes(m, b, [15, -16, 7, -9], 0)
        K.add(m, L, a, b, d, 0)
        self.assertEqual(K.read(m, d), [11, -13, 6, -7])


class Kernels(unittest.TestCase):
    def test_shifts(self):
        vals = [0b1011, 0b1000, 0b0111, 0b1111]
        for s in range(5):
            m, L, (a, d), _ = setup(4, [4, 4])
            K.load(m, a, vals, 0)
            K.shift(m, L, a, d, s, "left", bank=0)
            self.assertEqual(K.read(m, d), [(v << s) & 15 for v in vals])
            K.shift(m, L, a, d, s, "right", bank=0)
            self.assertEqual(K.read(m, d), [v >> s for v in vals])
            K.shift(m, L, a, a, s, "right", arithmetic=True, bank=0)   # in place
            self.assertEqual(K.read(m, Field4s(a)), [wrap(v, 4, True) >> s for v in vals])
        f = K.Field((0, 1, 2, 3))
        self.assertEqual(f.shl_view(1, 99).rows, (99, 0, 1, 2))
        self.assertEqual(f.shr_view(2, 99, arithmetic=True).rows, (2, 3, 3, 3))

    def test_select_and_masked_accumulate(self):
        m, L, (a, b, d), (c, *_r) = setup(6, [4, 4, 4])
        K.load(m, a, [1, 2, 3, 4, 5, 6], 0); K.load(m, b, [9, 9, 9, 9, 9, 15], 0)
        m.execute(I.WRITE(c, [1, 0, 1, 0, 0, 1]), 0)
        K.select(m, c, a, b, d, 0)
        self.assertEqual(K.read(m, d), [1, 9, 3, 9, 9, 6])
        K.masked_accumulate(m, L, a, b, c, 0)
        self.assertEqual(K.read(m, a), [10, 2, 12, 4, 5, 5])

    def test_popcount_and_parity(self):
        rnd = random.Random(3)
        n, cols = 13, 32
        m, L, (x, cnt), (par, *_r) = setup(cols, [n, 4])
        rows = [[rnd.randint(0, 1) for _ in range(cols)] for _ in range(n)]
        for k in range(n):
            m.execute(I.WRITE(x[k], rows[k]), 0)
        K.popcount_rows(m, L, list(x.rows), cnt, 0)
        self.assertEqual(K.read(m, cnt), [sum(rows[k][c] for k in range(n)) for c in range(cols)])
        K.xor_rows(m, list(x.rows), par, 0)
        self.assertEqual(m.peek(par), [sum(rows[k][c] for k in range(n)) & 1 for c in range(cols)])
        self.assertEqual(K.popcount_lanes(m, x[0]), sum(rows[0]))
        self.assertEqual(K.xor_lanes(m, x[1]), sum(rows[1]) & 1)

    def test_gf2(self):
        rnd = random.Random(5)
        cols = 64
        A = [rnd.randrange(256) for _ in range(cols)]
        B = [rnd.randrange(256) for _ in range(cols)]

        def clmul_ref(x, y):
            r = 0
            for i in range(8):
                if (y >> i) & 1:
                    r ^= x << i
            return r

        def gfmul_ref(x, y, poly=0x11B):
            r = clmul_ref(x, y)
            for k in range(14, 7, -1):
                if (r >> k) & 1:
                    r ^= poly << (k - 8)
            return r

        m, L, (a, b, p, d), (dot, *_r) = setup(cols, [8, 8, 15, 8])
        K.load(m, a, A, 0); K.load(m, b, B, 0)
        K.gf2_add(m, a, b, d, 0)
        self.assertEqual(K.read(m, d), [x ^ y for x, y in zip(A, B)])
        K.gf2_mul(m, a, b, d, 0)
        self.assertEqual(K.read(m, d), [x & y for x, y in zip(A, B)])
        K.gf2_dot(m, a, b, dot, 0)
        self.assertEqual(m.peek(dot), [bin(x & y).count("1") & 1 for x, y in zip(A, B)])
        K.clmul(m, L, a, b, p, 0)
        self.assertEqual(K.read(m, p), [clmul_ref(x, y) for x, y in zip(A, B)])
        K.gf2m_mul(m, L, a, b, p, 0x11B, 0)
        self.assertEqual(K.read(m, p.slice(0, 8)), [gfmul_ref(x, y) for x, y in zip(A, B)])
        self.assertEqual(gfmul_ref(0x57, 0x83), 0xC1)      # FIPS-197 example

    def test_gf2_matvec(self):
        rnd = random.Random(9)
        n = 16
        M = [[rnd.randint(0, 1) for _ in range(n)] for _ in range(n)]    # M[i][k]
        x = [rnd.randint(0, 1) for _ in range(n)]
        m, L, (mat, xb), (y, *_r) = setup(n, [n, n])
        for k in range(n):
            m.execute(I.WRITE(mat[k], [M[i][k] for i in range(n)]), 0)
        K.gf2_matvec(m, mat, x, xb, y, 0)
        self.assertEqual(m.peek(y), [sum(M[i][k] & x[k] for k in range(n)) & 1 for i in range(n)])

    def test_dot_product(self):
        rnd = random.Random(1)
        cols = 32
        for w, signed in ((4, False), (4, True), (8, True)):
            lo, hi = (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)
            A = [rnd.randint(lo, hi) for _ in range(cols)]
            B = [rnd.randint(lo, hi) for _ in range(cols)]
            ref = sum(x * y for x, y in zip(A, B))
            m, L, (a, b, p, nb, work, sh), _ = setup(cols, [w, w, 2 * w, w, 2 * w + 5, 2 * w + 5], signed)
            K.load_lanes(m, a, A, 0); K.load_lanes(m, b, B, 0)
            self.assertEqual(K.dot_product(m, L, a, b, p, nb, "shared", bank=0), ref)
            self.assertEqual(K.dot_product(m, L, a, b, p, nb, "tree", work, sh, bank=0), ref)

    def test_precisions(self):
        rnd = random.Random(2)
        for w in (1, 2, 4, 8, 16, 32):
            vals = [(rnd.randrange(1 << w), rnd.randrange(1 << w)) for _ in range(16)]
            m, L, (a, b, d, p), _ = setup(16, [w, w, w, 2 * w])
            K.load(m, a, [x for x, _ in vals], 0); K.load(m, b, [y for _, y in vals], 0)
            K.add(m, L, a, b, d, 0)
            self.assertEqual(K.read(m, d), [(x + y) % (1 << w) for x, y in vals])
            K.multiply(m, L, a, b, p, bank=0)
            self.assertEqual(K.read(m, p), [x * y for x, y in vals])


class Scale(unittest.TestCase):
    def test_configurations_and_banks(self):
        for n in (32, 64, 128, 256):
            m = Machine(rows=n, cols=n, banks=2)
            L = K.Layout(n)
            a, b, d = L.alloc("a", 8), L.alloc("b", 8), L.alloc("d", 8)
            L.init(m)                                # both banks in lockstep
            rnd = random.Random(n)
            A = [[rnd.randrange(256) for _ in range(n)] for _ in range(2)]
            B = [[rnd.randrange(256) for _ in range(n)] for _ in range(2)]
            for bk in range(2):
                K.load(m, a, A[bk], bk); K.load(m, b, B[bk], bk)
            K.add(m, L, a, b, d)                     # lockstep
            for bk in range(2):
                self.assertEqual(K.read(m, d, bk), [(x + y) % 256 for x, y in zip(A[bk], B[bk])])
            m.execute(I.BROADCAST(d[0], 1), 1)       # one bank only
            self.assertEqual(sum(m.peek(d[0], 1)), n)
            self.assertNotEqual(sum(m.peek(d[0], 0)), n + 1)

    def test_stats_and_trace(self):
        m = Machine(rows=8, cols=4, trace=True)
        m.execute(I.WRITE(0, [1, 0, 1, 0]), 0)
        m.execute(I.MOVE(0, 1), 0)
        m.execute(I.ADD_BIT(0, 1), 0)
        s = m.stats
        self.assertEqual((s["instructions"], s["cycles"], s["cycles_write"], s["cycles_compute2"]), (3, 4, 2, 1))
        self.assertEqual(s["source_row_activations"], 3)
        self.assertEqual(s["modified_bits"], 4)
        self.assertEqual(len(m.trace), 3)
        self.assertIn('"trace"', m.trace_json())

    def test_repeated_stress(self):
        rnd = random.Random(99)
        m, L, (a, b, d), _ = setup(64, [8, 8, 8])
        A = [rnd.randrange(256) for _ in range(64)]
        K.load(m, a, A, 0)
        K.load(m, b, [1] * 64, 0)
        for it in range(200):                        # repeated in-place increments
            K.add(m, L, a, b, a, 0)
        self.assertEqual(K.read(m, a), [(x + 200) % 256 for x in A])
        self.assertEqual(K.read(m, b), [1] * 64)


def Field4s(f):
    return K.Field(f.rows, True)


if __name__ == "__main__":
    unittest.main()
