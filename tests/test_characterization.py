"""Cost-model plumbing (no SPICE needed): uses synthetic numbers, not measurements."""
import unittest

from cim import CIMBank, kernels
from cim.characterization import CostModel
from cim.isa import COPY, RESET, WRITE


def fake(e):
    return {"status": "measured", "energy_fJ_per_col": {"Vdd": e, "total": e}}


DATA = {"cycle_ns": 3.0, "conditions": {"note": "synthetic test data"},
        "ops": {"ADD_BIT": fake(10.0), "CLEAR_CARRY": fake(1.0), "WRITE_RESULT": fake(5.0),
                "READ": fake(2.0), "WRITE": fake(4.0), "RESET": {"status": "unavailable"}}}


class TestCostModel(unittest.TestCase):
    def test_addition_kernel(self):
        bank = CIMBank(rows=12, cols=3, trace=True)
        kernels.add_unsigned(bank, 0, 4, 8, 4)
        est = CostModel(DATA).estimate(bank)
        self.assertEqual(est["cycles"], 9)
        self.assertAlmostEqual(est["latency_ns"], 27.0)
        self.assertAlmostEqual(est["energy_fJ"], 3 * (1 + 4 * 10 + 4 * 5))
        self.assertTrue(est["complete"])

    def test_copy_expands_and_unavailable_reported(self):
        bank = CIMBank(rows=4, cols=2, trace=True)
        bank.execute(WRITE(0, [1, 0]))
        bank.execute(COPY(0, 1))
        bank.execute(RESET())
        est = CostModel(DATA).estimate(bank)
        self.assertEqual(est["energy_by_op"]["READ"]["count"], 1)
        self.assertEqual(est["energy_by_op"]["WRITE_RESULT"]["count"], 1)
        self.assertEqual(est["unavailable"], {"RESET": 1})
        self.assertFalse(est["complete"])
        self.assertEqual(bank.counters["instructions"], 3)   # architectural counters untouched

    def test_requires_trace(self):
        with self.assertRaises(ValueError):
            CostModel(DATA).estimate(CIMBank())


if __name__ == "__main__":
    unittest.main()
