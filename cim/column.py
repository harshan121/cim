"""Per-column compute unit.

Each column has its own result, carry and tag latch and its own logic. It
gets only its own column's sensed signals (s_and, s_nor). Columns never
exchange data.

The scalar functions below are the whole of the column logic. Every
function is built from the two sensed signals and elementary gates.
"""


def _not(x): return 1 - x
def _and(x, y): return x & y
def _or(x, y): return x | y


# Two-input functions of stored A, B, derived from s_and = A&B, s_nor = ~(A|B)
TWO_INPUT = {
    "AND":  lambda s_and, s_nor: s_and,
    "NOR":  lambda s_and, s_nor: s_nor,
    "OR":   lambda s_and, s_nor: _not(s_nor),
    "NAND": lambda s_and, s_nor: _not(s_and),
    "XOR":  lambda s_and, s_nor: _and(_not(s_and), _not(s_nor)),   # = NOR(s_and, s_nor)
    "XNOR": lambda s_and, s_nor: _or(s_and, s_nor),
}

# Single-input functions of stored A, from one-row sensing: s_and = A, s_nor = ~A
ONE_INPUT = {
    "PASS": lambda s_and, s_nor: s_and,
    "NOT":  lambda s_and, s_nor: s_nor,
}


def full_add_bit(s_and, s_nor, cin):
    """One-bit full adder built from the sensed signals.

    XOR(A,B) = NOR(s_and, s_nor); SUM = XOR ^ cin; COUT = (A&B) | (XOR & cin).
    """
    x = TWO_INPUT["XOR"](s_and, s_nor)
    s = _or(_and(x, _not(cin)), _and(_not(x), cin))   # x XOR cin
    cout = _or(s_and, _and(x, cin))
    return s, cout


class ColumnUnits:
    """The latches of all columns. Logic is applied one column at a time."""

    def __init__(self, cols):
        self.cols = cols
        self.reset()

    def reset(self):
        self.result = [0] * self.cols
        self.carry = [0] * self.cols
        self.tag = [0] * self.cols

    def logic(self, op, s_and, s_nor):
        fn = TWO_INPUT.get(op) or ONE_INPUT[op]
        self.result = [fn(s_and[c], s_nor[c]) for c in range(self.cols)]

    def add(self, s_and, s_nor):
        out = [full_add_bit(s_and[c], s_nor[c], self.carry[c]) for c in range(self.cols)]
        self.result = [s for s, _ in out]
        self.carry = [co for _, co in out]

    def latch_result(self, bits):
        self.result = list(bits)

    def set_tag(self, bits):
        self.tag = list(bits)
