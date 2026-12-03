"""V2.3 frozen ISA: functional model regression (python -m unittest tests.test_v23_model).

The examples (cim/v23/examples.py) are the initial regression suite for the V3 RTL; the latency checks pin the
frozen schedule (docs/research/v23_instruction_timing_contract.md §2)."""
import unittest

from cim.v23 import examples as EX
from cim.v23 import model as MD
from cim.v23.model import Cmd


class Examples(unittest.TestCase):
    def test_examples_pass(self):
        spec = MD.load_spec()
        for e in EX.examples():
            ok, cost = EX.run(e, spec)
            self.assertTrue(ok, e["name"])
            self.assertEqual(cost["energy_keys_missing"], [], e["name"])

    def test_kernel_latencies(self):
        # bit-serial command counts and ticks of the frozen schedule (W-bit add = 31 + W x 121 ticks)
        ticks = {e["name"]: EX.run(e)[1]["ticks"] for e in EX.examples()}
        self.assertEqual(ticks["add8"], 31 + 8 * 121)
        self.assertEqual(ticks["add16"], 31 + 16 * 121)
        self.assertEqual(ticks["cmpu8"], 31 + 8 * 86)
        self.assertEqual(ticks["select8"], 2 * 84 + 16 * 119)
        self.assertEqual(ticks["mul8"], 10000)

    def test_self_test(self):
        self.assertTrue(all(MD.self_test().values()))


class Semantics(unittest.TestCase):
    def setUp(self):
        self.m = MD.Macro(8, 4)
        self.m.execute(Cmd("WRITE", d=0, data=(0, 0, 1, 1)))
        self.m.execute(Cmd("WRITE", d=1, data=(0, 1, 0, 1)))

    def test_truth_table_order(self):
        # F = fn[2A + B]: ANDN = A AND NOT B
        self.m.execute(Cmd("OP", a=0, b=1, fn="ANDN", mode="logic", dest=2))
        self.assertEqual(self.m.row(2), [0, 0, 1, 0])

    def test_in_place_and_masks(self):
        self.m.execute(Cmd("OP", a=0, b=1, fn="OR", mode="logic", dest=0))          # dest = source
        self.assertEqual(self.m.row(0), [0, 1, 1, 1])
        self.m.execute(Cmd("OP", a=0, b=1, fn="XOR", mode="tag"))
        self.m.execute(Cmd("WRITE", d=3, data=(1, 1, 1, 1), mask="TAG"))
        self.assertEqual(self.m.row(3), [0, 0, 1, 0])

    def test_masked_add_updates_car_everywhere(self):
        self.m.execute(Cmd("LOCAL", dest="TAG", src=0))
        self.m.execute(Cmd("LOCAL", dest="CAR", src=0))
        self.m.execute(Cmd("OP", a=0, b=1, mode="add", dest=4, mask="TAG"))
        self.assertEqual(self.m.row(4), [0, 0, 0, 0])                 # no lane written
        self.assertEqual(self.m.car, [0, 0, 0, 1])                    # carry still produced in every lane

    def test_store_car_and_reset(self):
        self.m.execute(Cmd("LOCAL", dest="CAR", src=1))
        self.m.execute(Cmd("STORE_CAR", d=5, mask=(1, 0, 1, 0)))
        self.assertEqual(self.m.row(5), [1, 0, 1, 0])
        r = self.m.execute(Cmd("RESET"))
        self.assertEqual((self.m.car, self.m.tag), ([0] * 4, [0] * 4))
        self.assertEqual(MD.LATENCY_TICKS[r.cls], 62)

    def test_errors_change_nothing(self):
        snap = (dict(self.m.mem), list(self.m.car), list(self.m.tag))
        for c, st in ((Cmd("OP", a=1, b=1, mode="add", dest=2), MD.E_SAME_ROW),
                      (Cmd("OP", a=0, b=1, mode="cmp", dest=2), MD.E_MODE),
                      (Cmd("OP", a=0, b=1, mode="tag", fn="AND", mask="TAG"), MD.E_MASK),
                      (Cmd("READ", a=0, target="tag", mask="TAG"), MD.E_MASK),
                      (Cmd("WRITE", d=8, data=(0,) * 4), MD.E_ADDR),
                      (Cmd("WRITE", d=1, data=(0,) * 3), MD.E_DATA),
                      (Cmd("LOCAL", dest="RES", src="CAR"), MD.E_MODE),
                      (Cmd("FOO"), MD.E_OPCODE)):
            self.assertEqual(self.m.execute(c).status, st)
        self.assertEqual(snap, (self.m.mem, self.m.car, self.m.tag))


if __name__ == "__main__":
    unittest.main()
