"""Array, sensing, column logic, latches, masked writes, validation, counters, trace."""
import itertools
import json
import random
import unittest

from cim import CIMBank, MemoryArray
from cim.column import full_add_bit
from cim.isa import (ADD_BIT, CLEAR_CARRY, CLEAR_TAG, COPY, LOGIC, MASKED_WRITE_RESULT,
                     NOT, READ, RESET, SET_ALL_TAGS, SET_TAG, WRITE, WRITE_RESULT, Instr)

GOLDEN = {
    "AND": lambda a, b: a & b, "OR": lambda a, b: a | b,
    "NOR": lambda a, b: 1 - (a | b), "NAND": lambda a, b: 1 - (a & b),
    "XOR": lambda a, b: a ^ b, "XNOR": lambda a, b: 1 - (a ^ b),
}


def pairs_bank():
    """Columns 0..3 hold all four (A,B) combinations: A in row 0, B in row 1."""
    bank = CIMBank(rows=4, cols=4)
    bank.execute(WRITE(0, [0, 0, 1, 1]))
    bank.execute(WRITE(1, [0, 1, 0, 1]))
    return bank


class TestArray(unittest.TestCase):
    def test_defaults_and_reset(self):
        m = MemoryArray()
        self.assertEqual((m.rows, m.cols, m.max_sources), (8, 8, 2))
        self.assertEqual(m.snapshot(), [[0] * 8] * 8)
        m.write_row(3, [1] * 8)
        self.assertEqual(len(m.reset()), 8)
        self.assertEqual(m.snapshot(), [[0] * 8] * 8)

    def test_read_returns_copy(self):
        m = MemoryArray()
        m.read_row(0)[0] = 1
        self.assertEqual(m.peek(0, 0), 0)

    def test_masked_row_write(self):
        m = MemoryArray(2, 4)
        m.write_row(0, [1, 1, 0, 0])
        ch = m.write_row(0, [0, 0, 1, 1], mask=[1, 0, 1, 0])
        self.assertEqual(m.read_row(0), [0, 1, 1, 0])
        self.assertEqual(ch, [(0, 0, 1, 0), (0, 2, 0, 1)])

    def test_validation(self):
        m = MemoryArray(4, 4)
        for bad in (-1, 4, 1.0, None, True):
            with self.assertRaises(ValueError):
                m.read_row(bad)
        with self.assertRaises(ValueError):
            m.write_row(0, [0, 1, 2, 0])
        with self.assertRaises(ValueError):
            m.write_row(0, [0, 1, 0])
        with self.assertRaises(ValueError):
            m.peek(0, 9)
        with self.assertRaises(ValueError):
            MemoryArray(0, 4)

    def test_planes_roundtrip(self):
        m = MemoryArray(6, 3)
        planes = [[1, 0, 1], [0, 1, 1]]
        m.load_planes(2, planes)
        self.assertEqual(m.extract_planes(2, 2), planes)


class TestLogic(unittest.TestCase):
    def test_all_two_input_combinations(self):
        for fn, ref in GOLDEN.items():
            bank = pairs_bank()
            bank.execute(LOGIC(fn, 0, 1))
            expect = [ref(a, b) for a, b in [(0, 0), (0, 1), (1, 0), (1, 1)]]
            self.assertEqual(bank.units.result, expect, fn)

    def test_not_and_pass(self):
        bank = pairs_bank()
        bank.execute(NOT(0))
        self.assertEqual(bank.units.result, [1, 1, 0, 0])
        bank.execute(LOGIC("PASS", 1))
        self.assertEqual(bank.units.result, [0, 1, 0, 1])

    def test_full_adder_truth_table(self):
        for a, b, cin in itertools.product((0, 1), repeat=3):
            s_and, s_nor = a & b, 1 - (a | b)
            self.assertEqual(full_add_bit(s_and, s_nor, cin),
                             ((a + b + cin) & 1, (a + b + cin) >> 1), (a, b, cin))

    def test_add_bit_all_eight_in_array(self):
        bank = CIMBank(rows=3, cols=8)
        combos = list(itertools.product((0, 1), repeat=3))
        bank.execute(WRITE(0, [c[0] for c in combos]))
        bank.execute(WRITE(1, [c[1] for c in combos]))
        bank.units.carry = [c[2] for c in combos]           # test-only preset
        bank.execute(ADD_BIT(0, 1))
        self.assertEqual(bank.units.result, [sum(c) & 1 for c in combos])
        self.assertEqual(bank.units.carry, [sum(c) >> 1 for c in combos])

    def test_no_memory_corruption_during_compute(self):
        rng = random.Random(1)
        bank = CIMBank(rows=8, cols=16)
        for r in range(8):
            bank.execute(WRITE(r, [rng.randint(0, 1) for _ in range(16)]))
        before = bank.mem.snapshot()
        for fn in list(GOLDEN) + ["NOT", "PASS"]:
            bank.execute(LOGIC(fn, 2, 5) if fn in GOLDEN else LOGIC(fn, 3))
        bank.execute(ADD_BIT(0, 7))
        bank.execute(READ(4))
        bank.execute(SET_TAG(6))
        bank.execute(CLEAR_CARRY())
        self.assertEqual(bank.mem.snapshot(), before)

    def test_writeback_preserves_other_rows(self):
        rng = random.Random(2)
        bank = CIMBank(rows=8, cols=8)
        for r in range(8):
            bank.execute(WRITE(r, [rng.randint(0, 1) for _ in range(8)]))
        before = bank.mem.snapshot()
        bank.execute(LOGIC("XOR", 0, 1))
        bank.execute(WRITE_RESULT(5))
        after = bank.mem.snapshot()
        for r in range(8):
            if r != 5:
                self.assertEqual(after[r], before[r])
        self.assertEqual(after[5], [x ^ y for x, y in zip(before[0], before[1])])

    def test_column_independence(self):
        """Changing one column's operands changes only that column's result."""
        rng = random.Random(3)
        for _ in range(50):
            a = [rng.randint(0, 1) for _ in range(8)]
            b = [rng.randint(0, 1) for _ in range(8)]
            c = rng.randrange(8)
            outs = []
            for flip in (False, True):
                aa = list(a)
                if flip:
                    aa[c] ^= 1
                bank = CIMBank(rows=2, cols=8)
                bank.execute(WRITE(0, aa))
                bank.execute(WRITE(1, b))
                bank.execute(ADD_BIT(0, 1))
                outs.append((bank.units.result, bank.units.carry))
            for col in range(8):
                if col != c:
                    self.assertEqual(outs[0][0][col], outs[1][0][col])
                    self.assertEqual(outs[0][1][col], outs[1][1][col])

    def test_copy(self):
        bank = pairs_bank()
        bank.execute(COPY(0, 3))
        self.assertEqual(bank.mem.read_row(3), [0, 0, 1, 1])
        self.assertEqual(bank.counters["single_row_reads"], 1)
        self.assertEqual(bank.counters["write_operations"], 3)   # 2 loads + copy write


class TestTagsAndMasking(unittest.TestCase):
    def test_tag_instructions(self):
        bank = pairs_bank()
        bank.execute(SET_TAG(1))
        self.assertEqual(bank.units.tag, [0, 1, 0, 1])
        bank.execute(SET_ALL_TAGS())
        self.assertEqual(bank.units.tag, [1] * 4)
        bank.execute(CLEAR_TAG())
        self.assertEqual(bank.units.tag, [0] * 4)

    def test_masked_write_result(self):
        bank = pairs_bank()
        bank.execute(WRITE(2, [1, 0, 1, 0]))
        bank.execute(SET_TAG(1))                     # tag = 0 1 0 1
        bank.execute(LOGIC("NOR", 0, 1))             # res = 1 0 0 0
        bank.execute(MASKED_WRITE_RESULT(2))
        self.assertEqual(bank.mem.read_row(2), [1, 0, 1, 0])  # col1/3 got 0, unchanged
        bank.execute(NOT(0))                         # res = 1 1 0 0
        bank.execute(MASKED_WRITE_RESULT(2))
        self.assertEqual(bank.mem.read_row(2), [1, 1, 1, 0])

    def test_masked_write_with_no_tags_changes_nothing(self):
        bank = pairs_bank()
        before = bank.mem.snapshot()
        bank.execute(SET_ALL_TAGS())
        bank.execute(CLEAR_TAG())
        bank.execute(NOT(0))
        for r in range(4):
            bank.execute(MASKED_WRITE_RESULT(r))
        self.assertEqual(bank.mem.snapshot(), before)


class TestValidation(unittest.TestCase):
    def test_bad_arguments(self):
        bank = CIMBank()
        bad = [
            LOGIC("XOR", 0, 0),          # same row twice
            LOGIC("XOR", 0),             # missing B
            LOGIC("NOT", 0, 1),          # extra B
            LOGIC("FOO", 0, 1),
            ADD_BIT(0, 8),
            READ(-1),
            WRITE_RESULT(99),
            WRITE(0, [1] * 7),
            WRITE(0, [2] * 8),
            Instr("WRITE", dest=0),
            Instr("JUMP"),
            Instr("CLEAR_CARRY", a=1),
        ]
        for instr in bad:
            with self.assertRaises((ValueError, TypeError), msg=str(instr)):
                bank.execute(instr)
        with self.assertRaises(TypeError):
            bank.execute("READ 0")
        self.assertEqual(bank.counters["instructions"], 0)
        self.assertEqual(bank.mem.snapshot(), [[0] * 8] * 8)

    def test_max_sources(self):
        bank = CIMBank(rows=4, cols=4, max_sources=1)
        with self.assertRaises(ValueError):
            bank.execute(LOGIC("AND", 0, 1))
        bank.execute(NOT(0))


class TestCountersAndTrace(unittest.TestCase):
    def test_counters_small_program(self):
        bank = CIMBank(rows=4, cols=4)
        bank.execute(WRITE(0, [0, 0, 1, 1]))               # 2 bits change
        bank.execute(WRITE(1, [0, 1, 0, 1]))               # 2 bits change
        bank.execute(LOGIC("XOR", 0, 1))
        bank.execute(WRITE_RESULT(2))                      # 0 1 1 0 -> 2 bits
        bank.execute(NOT(0))
        bank.execute(SET_TAG(1))
        bank.execute(MASKED_WRITE_RESULT(3))               # res 1100, tag 0101 -> col1 -> 1 bit
        bank.execute(CLEAR_CARRY())
        bank.execute(ADD_BIT(0, 1))
        c = bank.counters
        self.assertEqual(c["instructions"], 9)
        self.assertEqual(c["two_row_evaluations"], 2)
        self.assertEqual(c["single_row_evaluations"], 1)
        self.assertEqual(c["single_row_reads"], 1)
        self.assertEqual(c["source_wordline_activations"], 2 + 1 + 1 + 2)
        self.assertEqual(c["write_operations"], 3)
        self.assertEqual(c["masked_write_operations"], 1)
        self.assertEqual(c["write_row_activations"], 4)
        self.assertEqual(c["boolean_evaluations"], 8)
        self.assertEqual(c["full_adder_evaluations"], 4)
        self.assertEqual(c["processed_bits"], 8 + 4 + 8)
        self.assertEqual(c["modified_bits"], 7)
        self.assertEqual(c["carry_updates"], 8)
        self.assertEqual(c["tag_updates"], 4)

    def test_reset_instruction(self):
        bank = pairs_bank()
        bank.execute(ADD_BIT(0, 1))
        bank.execute(RESET())
        self.assertEqual(bank.mem.snapshot(), [[0] * 4] * 4)
        self.assertEqual(bank.units.carry, [0] * 4)
        self.assertEqual(bank.counters["resets"], 1)
        self.assertEqual(bank.counters["modified_bits"], 4 + 4)

    def test_trace_deterministic_and_json(self):
        def run():
            bank = CIMBank(rows=4, cols=4, trace=True)
            bank.execute(WRITE(0, [0, 0, 1, 1]))
            bank.execute(WRITE(1, [0, 1, 0, 1]))
            bank.execute(CLEAR_CARRY())
            bank.execute(ADD_BIT(0, 1))
            bank.execute(WRITE_RESULT(2))
            return bank.trace_json()
        t1, t2 = run(), run()
        self.assertEqual(t1, t2)
        d = json.loads(t1)
        self.assertEqual([e["n"] for e in d["trace"]], [0, 1, 2, 3, 4])
        last = d["trace"][-1]
        self.assertEqual(last["op"], "WRITE_RESULT")
        self.assertEqual(last["changes"], [[2, 1, 0, 1], [2, 2, 0, 1]])
        self.assertEqual(d["trace"][3]["carry"], [0, 0, 0, 1])


if __name__ == "__main__":
    unittest.main()
