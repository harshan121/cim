"""V2.1 graph mapping: random Boolean graphs scheduled with and without RES feedback must give
bit-exact outputs on every architecture (Machine21), and feedback must never increase the number
of array commands."""
import random
import unittest

from cim.v21 import graph as G
from cim.v21.machine import FN

COLS = 16
V2 = [FN[f] for f in ("AND", "OR", "XOR", "XNOR", "NAND", "NOR")]


def rand_graph(rng, n_in, n_op, funcs, p_unary=0.1):
    g = [("in", r) for r in range(n_in)]
    for _ in range(n_op):
        if rng.random() < p_unary:
            g.append((rng.choice(["not", "copy"]), rng.randrange(len(g))))
        else:
            x, y = rng.randrange(len(g)), rng.randrange(len(g))
            g.append(("op", rng.choice(funcs), x, y))
    return g


class GraphMapping(unittest.TestCase):
    def test_random_graphs_all_archs(self):
        rng = random.Random(5)
        for trial in range(120):
            n_in, n_op = rng.randint(2, 6), rng.randint(1, 12)
            for arch, funcs in (("i21fb", list(range(16))), ("conv21", list(range(16))), ("i21", list(range(16))),
                                ("iref", V2)):
                g = rand_graph(rng, n_in, n_op, funcs)
                outs = {len(g) - 1: 40}
                if len(g) > n_in + 2:
                    outs[rng.randrange(n_in, len(g) - 1)] = 41
                inputs = {r: [rng.randint(0, 1) for _ in range(COLS)] for r in range(n_in)}
                scratch = list(range(20, 36))
                G.run_and_check(g, outs, arch, 64, COLS, inputs, scratch)

    def test_feedback_reduces_commands(self):
        rng = random.Random(9)
        for trial in range(60):
            g = rand_graph(rng, 4, 10, [FN["AND"], FN["XOR"], FN["OR"]], p_unary=0.0)
            outs = {len(g) - 1: 40}
            inputs = {r: [rng.randint(0, 1) for _ in range(COLS)] for r in range(4)}
            a = G.run_and_check(g, outs, "i21fb", 64, COLS, inputs, list(range(20, 36)))
            b = G.run_and_check(g, outs, "i21", 64, COLS, inputs, list(range(20, 36)))
            self.assertLessEqual(len(a), len(b))

    def test_chain_counts(self):
        # (((a ^ b) & c) | d): feedback 3 ops + 1 WB = 4 ; no feedback 3 x (op + WB) = 6
        g = [("in", 0), ("in", 1), ("in", 2), ("in", 3), ("op", FN["XOR"], 0, 1), ("op", FN["AND"], 4, 2),
             ("op", FN["OR"], 5, 3)]
        inputs = {r: [random.randint(0, 1) for _ in range(COLS)] for r in range(4)}
        a = G.run_and_check(g, {6: 40}, "i21fb", 64, COLS, inputs, list(range(20, 30)))
        b = G.run_and_check(g, {6: 40}, "i21", 64, COLS, inputs, list(range(20, 30)))
        self.assertEqual((len(a), len(b)), (4, 6))

    def test_swap_and_negate(self):
        for T in range(16):
            for a in (0, 1):
                for b in (0, 1):
                    self.assertEqual((G.swap_T(T) >> (2 * a + b)) & 1, (T >> (2 * b + a)) & 1)
                    self.assertEqual((G.negate_input_T(T, 0) >> (2 * a + b)) & 1, (T >> (2 * (1 - a) + b)) & 1)


if __name__ == "__main__":
    unittest.main()
