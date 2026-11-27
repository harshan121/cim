"""Bit-plane encoding and bit-serial addition kernels.

Python integer arithmetic is used only as the golden reference. The values
under test are produced by the CIM instruction sequence.
"""
import random
import unittest

from cim import CIMBank, kernels
from cim.encoding import decode_signed, decode_unsigned, encode_signed, encode_unsigned
from cim.isa import WRITE


def run_add(a, b, width, extra_rows=0):
    cols = len(a)
    bank = CIMBank(rows=3 * width + extra_rows, cols=cols)
    bank.load_planes(0, encode_unsigned(a, width))
    bank.load_planes(width, encode_unsigned(b, width))
    kernels.add_unsigned(bank, 0, width, 2 * width, width)
    return bank, decode_unsigned(bank.mem.extract_planes(2 * width, width))


class TestEncoding(unittest.TestCase):
    def test_unsigned_layout_lsb_first(self):
        self.assertEqual(encode_unsigned([1, 2, 5], 3), [[1, 0, 1], [0, 1, 0], [0, 0, 1]])

    def test_unsigned_roundtrip(self):
        for w in (1, 4, 8, 13):
            vals = list(range(min(1 << w, 300)))
            self.assertEqual(decode_unsigned(encode_unsigned(vals, w)), vals)

    def test_signed_roundtrip(self):
        for w in (2, 4, 8):
            vals = list(range(-(1 << (w - 1)), 1 << (w - 1)))
            self.assertEqual(decode_signed(encode_signed(vals, w)), vals)
        self.assertEqual(encode_signed([-1], 4), [[1], [1], [1], [1]])
        self.assertEqual(encode_signed([-8], 4), [[0], [0], [0], [1]])

    def test_out_of_range_raises_unless_modular(self):
        with self.assertRaises(ValueError):
            encode_unsigned([16], 4)
        with self.assertRaises(ValueError):
            encode_unsigned([-1], 4)
        with self.assertRaises(ValueError):
            encode_signed([8], 4)
        with self.assertRaises(ValueError):
            encode_signed([-9], 4)
        self.assertEqual(decode_unsigned(encode_unsigned([17], 4, modular=True)), [1])
        self.assertEqual(decode_signed(encode_signed([8], 4, modular=True)), [-8])
        with self.assertRaises(TypeError):
            encode_unsigned([1.5], 4)


class TestAddition(unittest.TestCase):
    def test_exhaustive_4bit(self):
        """All 256 pairs at once: one column per pair."""
        pairs = [(x, y) for x in range(16) for y in range(16)]
        a, b = [p[0] for p in pairs], [p[1] for p in pairs]
        bank, s = run_add(a, b, 4)
        self.assertEqual(s, [(x + y) % 16 for x, y in pairs])
        self.assertEqual(bank.units.carry, [int(x + y > 15) for x, y in pairs])

    def test_exhaustive_4bit_widened_exact(self):
        """Zero-extended 5-bit operands give the exact sum (no overflow)."""
        pairs = [(x, y) for x in range(16) for y in range(16)]
        a, b = [p[0] for p in pairs], [p[1] for p in pairs]
        bank, s = run_add(a, b, 5)
        self.assertEqual(s, [x + y for x, y in pairs])
        self.assertEqual(bank.units.carry, [0] * 256)

    def test_carry_propagation_full_chain(self):
        bank, s = run_add([255, 1, 128], [1, 255, 128], 8)
        self.assertEqual(s, [0, 0, 0])
        self.assertEqual(bank.units.carry, [1, 1, 1])

    def test_random_wide_and_configs(self):
        rng = random.Random(42)
        for width in (1, 2, 3, 8, 12, 16):
            for cols in (1, 7, 32):
                a = [rng.randrange(1 << width) for _ in range(cols)]
                b = [rng.randrange(1 << width) for _ in range(cols)]
                bank, s = run_add(a, b, width)
                m = 1 << width
                self.assertEqual(s, [(x + y) % m for x, y in zip(a, b)])
                self.assertEqual(bank.units.carry, [int(x + y >= m) for x, y in zip(a, b)])

    def test_operands_preserved(self):
        a, b = [3, 9, 15, 0], [12, 7, 15, 0]
        bank = CIMBank(rows=12, cols=4)
        bank.load_planes(0, encode_unsigned(a, 4))
        bank.load_planes(4, encode_unsigned(b, 4))
        before = bank.mem.snapshot()[:8]
        kernels.add_unsigned(bank, 0, 4, 8, 4)
        self.assertEqual(bank.mem.snapshot()[:8], before)

    def test_add_counters(self):
        w, cols = 8, 4
        bank, _ = run_add([1, 2, 3, 4], [5, 6, 7, 8], w)
        bank_counts = bank.counters
        # loads: 2*w WRITEs; kernel: CLEAR_CARRY + w*(ADD_BIT + WRITE_RESULT)
        self.assertEqual(bank_counts["instructions"], 2 * w + 1 + 2 * w)
        self.assertEqual(bank_counts["two_row_evaluations"], w)
        self.assertEqual(bank_counts["source_wordline_activations"], 2 * w)
        self.assertEqual(bank_counts["full_adder_evaluations"], w * cols)
        self.assertEqual(bank_counts["carry_updates"], cols + w * cols)
        self.assertEqual(bank_counts["write_operations"], 3 * w)

    def test_signed_addition_via_modular_unsigned(self):
        """Two's-complement add equals unsigned mod-2^w add. Signed overflow is not flagged in V0."""
        rng = random.Random(7)
        a = [rng.randint(-8, 7) for _ in range(64)]
        b = [rng.randint(-8, 7) for _ in range(64)]
        bank = CIMBank(rows=12, cols=64)
        bank.load_planes(0, encode_signed(a, 4))
        bank.load_planes(4, encode_signed(b, 4))
        kernels.add_unsigned(bank, 0, 4, 8, 4)
        got = decode_signed(bank.mem.extract_planes(8, 4))
        wrap = lambda v: ((v + 8) % 16) - 8
        self.assertEqual(got, [wrap(x + y) for x, y in zip(a, b)])


class TestMaskedKernels(unittest.TestCase):
    def test_masked_copy(self):
        bank = CIMBank(rows=3, cols=6)
        bank.execute(WRITE(0, [1, 1, 1, 0, 0, 0]))   # src
        bank.execute(WRITE(1, [0, 1, 0, 1, 0, 1]))   # dst
        bank.execute(WRITE(2, [1, 0, 0, 1, 1, 0]))   # condition
        kernels.masked_copy(bank, 0, 1, 2)
        self.assertEqual(bank.mem.read_row(1), [1, 1, 0, 0, 0, 1])

    def test_masked_accumulate_random(self):
        rng = random.Random(5)
        w, cols = 6, 40
        acc = [rng.randrange(1 << w) for _ in range(cols)]
        x = [rng.randrange(1 << w) for _ in range(cols)]
        cond = [rng.randint(0, 1) for _ in range(cols)]
        bank = CIMBank(rows=2 * w + 1, cols=cols)
        bank.load_planes(0, encode_unsigned(acc, w))
        bank.load_planes(w, encode_unsigned(x, w))
        bank.execute(WRITE(2 * w, cond))
        x_before = bank.mem.snapshot()[w:]
        kernels.masked_accumulate(bank, 0, w, w, 2 * w)
        got = decode_unsigned(bank.mem.extract_planes(0, w))
        expect = [(a + b) % (1 << w) if c else a for a, b, c in zip(acc, x, cond)]
        self.assertEqual(got, expect)
        self.assertEqual(bank.mem.snapshot()[w:], x_before)


if __name__ == "__main__":
    unittest.main()
