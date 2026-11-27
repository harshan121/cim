"""make test-rtl: controller + behavioral macro verification against the Python golden model.

Simulators: Verilator (2-state, assertions on) and Icarus Verilog (4-state, X propagation,
no assertions). Tests are skipped, and reported as skipped, if a tool is missing.
"""
import os
import random
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rtl_harness as H                                  # noqa: E402
from cim.v2 import Machine, isa as I, kernels as K       # noqa: E402

TOOLS = H.tools()
NEED_V = unittest.skipUnless(TOOLS["verilator"], "verilator not installed")
NEED_I = unittest.skipUnless(TOOLS["iverilog"] and TOOLS["vvp"], "iverilog not installed")


def ok(t, r):
    t.assertEqual(r["mismatches"], [], "\n".join(r["mismatches"][:20]))


class Lint(unittest.TestCase):
    @NEED_V
    def test_controller_lint_clean(self):
        p = subprocess.run(["verilator", "--lint-only", "-Wall", "-Wno-UNUSEDPARAM", "--top-module", "cim_ctrl",
                            os.path.join(H.RTL, "cim_pkg.sv"), os.path.join(H.RTL, "cim_ctrl.sv")],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for geo in ("-GROWS=12 -GCOLS=4", "-GROWS=256 -GCOLS=256", "-GROWS=2 -GCOLS=1"):
            p = subprocess.run(["verilator", "--lint-only", "-Wall", "-Wno-UNUSEDPARAM", "--top-module", "cim_ctrl"]
                               + geo.split() + [os.path.join(H.RTL, "cim_pkg.sv"), os.path.join(H.RTL, "cim_ctrl.sv")],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, geo + p.stdout + p.stderr)


class Differential(unittest.TestCase):
    """Random programs (all primitives, derived ops, masks, illegal commands) vs Python."""

    def run_cfg(self, sim, rows, cols, seed, n=250, bp=30, timing=(2, 2, 1, 2, 1)):
        rnd = random.Random(seed)
        prog = H.with_illegal(rnd, H.random_program(rnd, rows, cols, n), rows, cols)
        r = H.compare(prog, rows, cols, sim=sim, bp=bp, seed=seed, timing=timing, tag=f"d{seed}")
        ok(self, r)
        self.assertEqual(r["summary"]["error"], "1")          # illegal commands flagged
        return r

    @NEED_V
    def test_verilator_geometries(self):
        for i, (rows, cols) in enumerate(((16, 8), (12, 4), (2, 1), (32, 16), (64, 64))):
            self.run_cfg("verilator", rows, cols, 10 + i)

    @NEED_I
    def test_iverilog_4state(self):
        for i, (rows, cols) in enumerate(((16, 8), (12, 4), (2, 1))):
            self.run_cfg("iverilog", rows, cols, 20 + i)

    @NEED_V
    def test_backpressure_and_timing(self):
        for i, (bp, tm) in enumerate(((0, (1, 1, 1, 1, 1)), (70, (3, 5, 2, 4, 3)),
                                      (50, (0, 0, 0, 0, 0)), (90, (12, 14, 14, 20, 4)))):
            r = self.run_cfg("verilator", 16, 8, 40 + i, n=120, bp=bp, timing=tm)
            self.assertEqual(r["summary"]["sva_fails"], "0")

    @NEED_V
    def test_repeated_operation_stress(self):
        rows, cols = 8, 8
        prog = H.clear_all(rows) + [I.WRITE(0, [1, 0] * 4), I.WRITE(1, [1, 1, 0, 0] * 2)]
        for k in range(150):
            prog += [I.ADD_BIT(0, 1), I.WRITEBACK(2 + k % 6), I.LOGIC("XOR", 2 + k % 6, 1),
                     I.WRITEBACK(0, "TAG"), I.TAG_SET("CARRY")]
        prog += [I.READ(r) for r in range(rows)]
        ok(self, H.compare(prog, rows, cols, bp=20, tag="stress"))


class Kernels(unittest.TestCase):
    """Python kernels recorded as programs, replayed through the RTL."""

    def replay(self, build, rows, cols, sim="verilator"):
        m = Machine(rows=rows, cols=cols)
        for r in range(rows):
            m.execute(I.BROADCAST(r, 0), 0)          # defined initialisation
        build(m)
        prog = [ins for _, ins in m.program]
        ok(self, H.compare(prog, rows, cols, sim=sim, bp=25, tag="k"))

    @NEED_V
    def test_kernels(self):
        rnd = random.Random(4)
        cols = 16

        def arith(m):
            L = K.Layout(m.rows)
            a, b, d, p = L.alloc("a", 4, True), L.alloc("b", 4, True), L.alloc("d", 4, True), L.alloc("p", 8, True)
            nb, t, c = L.alloc("nb", 4, True), L.row("t"), L.row("c")
            L.init(m, 0)
            K.load_lanes(m, a, [rnd.randint(-8, 7) for _ in range(cols)], 0)
            K.load_lanes(m, b, [rnd.randint(-8, 7) for _ in range(cols)], 0)
            K.add(m, L, a, b, d, 0)
            K.sub(m, L, a, b, d, t, 0)
            K.compare(m, L, "<", a, b, c, t, True, 0)
            K.multiply(m, L, a, b, p, nb, 0)
            K.equal(m, a, b, c, 0)
            K.select(m, c, a, b, d, 0)
            K.masked_accumulate(m, L, d, b, c, 0)
            K.read(m, p, 0)

        def gf(m):
            L = K.Layout(m.rows)
            a, b, p = L.alloc("a", 4), L.alloc("b", 4), L.alloc("p", 7)
            y = L.row("y")
            L.init(m, 0)
            K.load(m, a, [rnd.randrange(16) for _ in range(cols)], 0)
            K.load(m, b, [rnd.randrange(16) for _ in range(cols)], 0)
            K.gf2m_mul(m, L, a, b, p, 0b10011, 0)
            K.gf2_dot(m, a, b, y, 0)
            K.popcount_rows(m, L, list(a.rows), p.slice(0, 3), 0)
            K.shift(m, L, a, b, 1, "left", bank=0)
            K.read(m, p, 0)

        self.replay(arith, 40, cols)
        self.replay(gf, 24, cols)

    @NEED_I
    def test_kernels_4state(self):
        def small(m):
            L = K.Layout(m.rows)
            a, b, d = L.alloc("a", 3), L.alloc("b", 3), L.alloc("d", 3)
            L.init(m, 0)
            K.load(m, a, [1, 5, 7, 2], 0)
            K.load(m, b, [6, 3, 1, 2], 0)
            K.add(m, L, a, b, d, 0)
            K.read(m, d, 0)
        self.replay(small, 16, 4, sim="iverilog")


class Negative(unittest.TestCase):
    """The checks must actually detect violations."""

    @NEED_I
    def test_uninitialised_memory_is_x(self):
        # no initialisation: the 4-state model returns X, which cannot match Python
        prog = [I.READ(3)]
        r = H.compare(prog, 8, 4, sim="iverilog", tag="negx", check_mem=False)
        self.assertTrue(any("data" in m for m in r["mismatches"]), r["mismatches"])

    @NEED_V
    def test_protocol_checker_catches_short_development(self):
        prog = H.clear_all(8) + [I.WRITE(0, [1, 0, 1, 0]), I.LOGIC("AND", 0, 1)]
        r = H.compare(prog, 8, 4, timing=(2, 1, 1, 2, 1), tag="negdev", min_dev=3)
        self.assertTrue(any("proto_err" in m for m in r["mismatches"]), r["mismatches"])

    @NEED_V
    def test_protocol_checker_catches_short_precharge_and_write(self):
        prog = H.clear_all(8) + [I.READ(0)]
        r = H.compare(prog, 8, 4, timing=(1, 2, 1, 1, 1), tag="negpre", min_pre=2, min_wr=2)
        self.assertTrue(any("proto_err" in m for m in r["mismatches"]), r["mismatches"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
