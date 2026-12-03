"""V2.3 frozen architecture: technology-independent functional model + parameterized latency / energy spec.

Architecture B (docs/research/v23_final_architecture.md): split-WL 6T array, two single-ended SAs per column (one per
port), 16-function LUT + carry with native subtract, CAR and TAG as the only persistent column state, RES as the
write-data register of a staged sense -> write command (not an operand). Nothing here depends on the SA topology:
an OP command reads two rows and produces f(A, B); how the column senses them is an implementation detail.

Instruction set (one command = one response):
  NOP
  WRITE   d, data, mask                     M[d][c] <- data[c]          where enabled(c)
  OP      a, b, fn, mode, dest=None, mask   one access of rows a != b
          mode logic : R = F(A, B)          (fn: 4-bit truth table, F = fn[2A + B])
          mode add   : R = A ^ B ^ CAR, CAR <- maj(A, B, CAR)
          mode sub   : R = A ^ ~B ^ CAR, CAR <- maj(A, ~B, CAR)
          mode cmp   : CAR <- maj(A, ~B, CAR)        (no R; dest not allowed)
          mode tag   : TAG <- F(A, B)                (dest not allowed)
          dest = row d: M[d][c] <- R[c] where enabled(c), in the same command (staged; d may equal a or b)
          dest = None : R is discarded (only CAR / TAG effects)
  READ    a, inv=0, target                  single row; R = M[a] ^ inv
          target "out": R on the response data ; "tag": TAG <- R ; row d: M[d] <- R where enabled (MOVE)
  LOCAL   dest, src                         dest CAR | TAG ; src 0 | 1 | "CAR"
  STORE_CAR d, mask                         M[d][c] <- CAR[c] where enabled(c)
  RESET                                     CAR, TAG <- 0 (memory kept). The column has no clear net: RESET is
                                            executed as LOCAL CAR <- 0 ; LOCAL TAG <- 0 (2 x 31 ticks)
  enabled(c): mask None -> all ; tuple -> mask[c] ; "TAG" -> TAG[c]. Masks gate memory writes only.
Errors (response status, no state change): OPCODE, ADDR, SAME_ROW (OP with a == b), MASK (bad mask / mask on a
command without a write), MODE (dest with cmp / tag, unknown mode or fn), DATA (WRITE data width).
"""
from dataclasses import dataclass, field

OK, E_OPCODE, E_ADDR, E_SAME_ROW, E_MASK, E_MODE, E_DATA = "OK", "OPCODE", "ADDR", "SAME_ROW", "MASK", "MODE", "DATA"
FN = {"AND": 0b1000, "ANDN": 0b0100, "NANDN": 0b1011, "XOR": 0b0110, "XNOR": 0b1001, "OR": 0b1110, "NOR": 0b0001,
      "NAND": 0b0111, "A": 0b1100, "NOTA": 0b0011, "B": 0b1010, "NOTB": 0b0101, "ZERO": 0, "ONE": 0b1111,
      "ORN": 0b1101}

# Parameterized latency (ticks) of the frozen schedule (v23_instruction_timing_contract.md §2); tick = 50 ps in the
# SG13G2 implementation at every corner. Energy per command: cim/v23/spec.json (load_spec()), measured values.
LATENCY_TICKS = {
    "WRITE": 51, "OP_logic": 84, "OP_tag": 84, "OP_arith": 86, "OP_logic_dest": 119, "OP_arith_dest": 121,
    "READ_out": 84, "READ_tag": 84, "READ_dest": 119, "LOCAL": 31, "STORE_CAR": 65, "RESET": 62, "NOP": 4,
}
SPEC_PATH = __import__("os").path.join(__import__("os").path.dirname(__file__), "spec.json")


def load_spec(path=SPEC_PATH):
    """{"tick_ps", "latency_ticks", "energy_pJ" (per energy key), provenance}: the parameterized timing / energy model."""
    import json
    with open(path) as f:
        return json.load(f)


def ekey(x):
    """energy key of a valid command (finer than the latency class: energy depends on the mode and on masking)."""
    m = "_m" if getattr(x, "mask", None) is not None else ""
    if x.op == "OP":
        mode = {"cmp": "cmp", "tag": "tag"}.get(x.mode, x.mode)
        if mode in ("cmp", "tag"):
            return f"OP_{mode}"
        return f"OP_{mode}" + ("_dest" + m if x.dest is not None else "")
    if x.op == "READ":
        return "READ_" + (x.target if x.target in ("out", "tag") else "dest" + m)
    if x.op == "LOCAL":
        return f"LOCAL_{x.dest}_{x.src}"
    if x.op == "STORE_CAR":
        return "STORE_CAR" + m
    if x.op == "WRITE":
        return "WRITE"
    return x.op


@dataclass
class Cmd:
    op: str
    a: int = None
    b: int = None
    d: int = None
    fn: object = None
    mode: str = None
    data: tuple = None
    mask: object = None
    inv: int = 0
    target: object = "out"
    dest: object = None
    src: object = None
    op_id: int = 0


@dataclass
class Rsp:
    op_id: int
    status: str
    data: tuple = None
    cls: str = None
    ekey: str = None


def truth(fn):
    if isinstance(fn, int) and 0 <= fn < 16:
        return fn
    if fn in FN:
        return FN[fn]
    raise KeyError(fn)


@dataclass
class Macro:
    rows: int
    cols: int
    mem: dict = field(default_factory=dict)
    car: list = None
    tag: list = None
    log: list = field(default_factory=list)

    def __post_init__(self):
        self.car = [0] * self.cols
        self.tag = [0] * self.cols

    # ---------------------------------------------------------------- helpers
    def row(self, r):
        return [self.mem.get((r, c), 0) for c in range(self.cols)]

    def load(self, rows, values):
        for k, r in enumerate(rows):
            for c in range(self.cols):
                self.mem[(r, c)] = (values[c] >> k) & 1

    def peek(self, rows, signed=False):
        out = []
        for c in range(self.cols):
            v = sum(self.mem.get((r, c), 0) << k for k, r in enumerate(rows))
            if signed and rows and v >> (len(rows) - 1):
                v -= 1 << len(rows)
            out.append(v)
        return out

    def _ok_row(self, r):
        return isinstance(r, int) and 0 <= r < self.rows

    def _mask_ok(self, m):
        return m is None or m == "TAG" or (isinstance(m, tuple) and len(m) == self.cols and set(m) <= {0, 1})

    def _en(self, m, c):
        return 1 if m is None else (self.tag[c] if m == "TAG" else m[c])

    def _write(self, d, vals, mask):
        for c in range(self.cols):
            if self._en(mask, c):
                self.mem[(d, c)] = vals[c]

    # ---------------------------------------------------------------- execution
    def check(self, x):
        if x.op not in ("NOP", "WRITE", "OP", "READ", "LOCAL", "STORE_CAR", "RESET"):
            return E_OPCODE, None
        if x.op == "WRITE":
            if not self._ok_row(x.d):
                return E_ADDR, None
            if not self._mask_ok(x.mask):
                return E_MASK, None
            if x.data is None or len(x.data) != self.cols:
                return E_DATA, None
            return OK, "WRITE"
        if x.op == "OP":
            if not (self._ok_row(x.a) and self._ok_row(x.b)) or (x.dest is not None and not self._ok_row(x.dest)):
                return E_ADDR, None
            if x.a == x.b:
                return E_SAME_ROW, None
            if x.mode not in ("logic", "add", "sub", "cmp", "tag"):
                return E_MODE, None
            if x.mode in ("cmp", "tag") and x.dest is not None:
                return E_MODE, None
            if x.mode in ("logic", "tag"):
                try:
                    truth(x.fn)
                except KeyError:
                    return E_MODE, None
            if not self._mask_ok(x.mask) or (x.mask is not None and x.dest is None):
                return E_MASK, None
            arith = x.mode in ("add", "sub", "cmp")
            cls = "OP_" + ("arith" if arith else ("tag" if x.mode == "tag" else "logic")) + ("_dest" if x.dest is not None else "")
            return OK, cls
        if x.op == "READ":
            if not self._ok_row(x.a):
                return E_ADDR, None
            if x.target not in ("out", "tag") and not self._ok_row(x.target):
                return E_ADDR, None
            if not self._mask_ok(x.mask) or (x.mask is not None and x.target in ("out", "tag")):
                return E_MASK, None
            return OK, "READ_" + (x.target if x.target in ("out", "tag") else "dest")
        if x.op == "LOCAL":
            if x.dest not in ("CAR", "TAG") or x.src not in (0, 1, "CAR"):
                return E_MODE, None
            return OK, "LOCAL"
        if x.op == "STORE_CAR":
            if not self._ok_row(x.d):
                return E_ADDR, None
            if not self._mask_ok(x.mask):
                return E_MASK, None
            return OK, "STORE_CAR"
        return OK, x.op

    def execute(self, x):
        st, cls = self.check(x)
        if st != OK:
            r = Rsp(x.op_id, st)
            self.log.append((x, r))
            return r
        data = None
        if x.op == "WRITE":
            self._write(x.d, list(x.data), x.mask)
        elif x.op == "OP":
            A, B = self.row(x.a), self.row(x.b)
            R = [0] * self.cols
            for c in range(self.cols):
                if x.mode in ("logic", "tag"):
                    R[c] = (truth(x.fn) >> (2 * A[c] + B[c])) & 1
                else:
                    b = B[c] ^ (x.mode in ("sub", "cmp"))
                    R[c] = A[c] ^ b ^ self.car[c]
                    self.car[c] = int(A[c] + b + self.car[c] >= 2)
            if x.mode == "tag":
                self.tag = R
            elif x.dest is not None:
                self._write(x.dest, R, x.mask)
        elif x.op == "READ":
            R = [v ^ int(bool(x.inv)) for v in self.row(x.a)]
            if x.target == "out":
                data = tuple(R)
            elif x.target == "tag":
                self.tag = R
            else:
                self._write(x.target, R, x.mask)
        elif x.op == "LOCAL":
            v = list(self.car) if x.src == "CAR" else [x.src] * self.cols
            if x.dest == "CAR":
                self.car = v
            else:
                self.tag = v
        elif x.op == "STORE_CAR":
            self._write(x.d, list(self.car), x.mask)
        elif x.op == "RESET":
            self.car, self.tag = [0] * self.cols, [0] * self.cols
        r = Rsp(x.op_id, OK, data, cls, ekey(x))
        self.log.append((x, r))
        return r

    # ---------------------------------------------------------------- cost
    def cost(self, spec=None):
        """latency (ticks, ns) and energy (pJ) of the executed log. Error responses cost nothing here (the controller
        rejects them before any array activity). Unknown energy keys are reported, never silently priced as 0."""
        spec = spec or {"tick_ps": 50, "latency_ticks": LATENCY_TICKS, "energy_pJ": {}}
        ok = [r for _, r in self.log if r.status == OK]
        ticks = sum(spec["latency_ticks"][r.cls] for r in ok)
        missing = sorted({r.ekey for r in ok if r.ekey not in spec["energy_pJ"]})
        e = sum(spec["energy_pJ"].get(r.ekey, 0.0) for r in ok)
        return {"commands": len(self.log), "ticks": ticks, "ns": ticks * spec["tick_ps"] / 1e3, "energy_pJ": e,
                "energy_keys_missing": missing}


# ------------------------------------------------------------------------------------ kernels (bit-serial, LSB first)
def add(m, a, b, d, sub=False, mask=None):
    m.execute(Cmd("LOCAL", dest="CAR", src=int(sub)))
    for k in range(len(d)):
        m.execute(Cmd("OP", a=a[k], b=b[k], mode="sub" if sub else "add", dest=d[k], mask=mask))


def compare_ge(m, a, b, signed=False):
    """CAR <- (a >= b). Signed: the MSB step swaps the operands (offset-binary order)."""
    m.execute(Cmd("LOCAL", dest="CAR", src=1))
    w = len(a)
    for k in range(w):
        x, y = (b[k], a[k]) if (signed and k == w - 1) else (a[k], b[k])
        m.execute(Cmd("OP", a=x, b=y, mode="cmp"))


def logic(m, fn, a, b, d):
    for k in range(len(d)):
        m.execute(Cmd("OP", a=a[k], b=b[k], fn=fn, mode="logic", dest=d[k]))


def select(m, cond_row, a, b, d):
    """d <- cond ? a : b (two masked moves)."""
    m.execute(Cmd("READ", a=cond_row, target="tag"))
    for k in range(len(d)):
        m.execute(Cmd("READ", a=a[k], target=d[k], mask="TAG"))
    m.execute(Cmd("READ", a=cond_row, inv=1, target="tag"))
    for k in range(len(d)):
        m.execute(Cmd("READ", a=b[k], target=d[k], mask="TAG"))


def maxmin(m, a, b, d, tmp, kind="max"):
    compare_ge(m, a, b)
    m.execute(Cmd("STORE_CAR", d=tmp))
    m.execute(Cmd("LOCAL", dest="TAG", src="CAR"))
    first, second = (a, b) if kind == "max" else (b, a)
    for k in range(len(d)):
        m.execute(Cmd("READ", a=first[k], target=d[k], mask="TAG"))
    m.execute(Cmd("READ", a=tmp, inv=1, target="tag"))
    for k in range(len(d)):
        m.execute(Cmd("READ", a=second[k], target=d[k], mask="TAG"))


def multiply(m, a, b, p):
    """p <- a * b (unsigned), shift-and-add with TAG predication; the carry-out of step j goes to p[j + wa]."""
    wa, wb = len(a), len(b)
    for r in p:
        m.execute(Cmd("WRITE", d=r, data=(0,) * m.cols))
    for j in range(wb):
        m.execute(Cmd("READ", a=b[j], target="tag"))
        m.execute(Cmd("LOCAL", dest="CAR", src=0))
        for i in range(min(wa, len(p) - j)):
            m.execute(Cmd("OP", a=p[i + j], b=a[i], mode="add", dest=p[i + j], mask="TAG"))
        if j + wa < len(p):
            m.execute(Cmd("STORE_CAR", d=p[j + wa], mask="TAG"))


def self_test(seed=3, cols=64):
    import random
    rnd = random.Random(seed)
    m = Macro(64, cols)
    vals = lambda w: [rnd.randrange(1 << w) for _ in range(cols)]
    A, B, D, T = list(range(0, 8)), list(range(8, 16)), list(range(16, 24)), 40
    va, vb = vals(8), vals(8)
    m.load(A, va)
    m.load(B, vb)
    checks = {}
    add(m, A, B, D)
    checks["add8"] = m.peek(D) == [(x + y) % 256 for x, y in zip(va, vb)]
    add(m, A, B, D, sub=True)
    checks["sub8"] = m.peek(D) == [(x - y) % 256 for x, y in zip(va, vb)]
    compare_ge(m, A, B)
    checks["cmp8"] = m.car == [int(x >= y) for x, y in zip(va, vb)]
    logic(m, "ANDN", A, B, D)
    checks["andn8"] = m.peek(D) == [x & ~y & 255 for x, y in zip(va, vb)]
    cond = [rnd.randint(0, 1) for _ in range(cols)]
    m.execute(Cmd("WRITE", d=T, data=tuple(cond)))
    select(m, T, A, B, D)
    checks["select8"] = m.peek(D) == [x if q else y for x, y, q in zip(va, vb, cond)]
    maxmin(m, A, B, D, tmp=41, kind="max")
    checks["max8"] = m.peek(D) == [max(x, y) for x, y in zip(va, vb)]
    P = list(range(24, 40))
    multiply(m, A, B, P)
    checks["mul8"] = m.peek(P) == [x * y for x, y in zip(va, vb)]
    # in-place accumulate: D <- D + A (destination = source row)
    m.load(D, [0] * cols)
    for _ in range(3):
        add(m, D, A, D)
    checks["acc3"] = m.peek(D) == [(3 * x) % 256 for x in va]
    # errors leave the state unchanged
    snap = (dict(m.mem), list(m.car), list(m.tag))
    errs = [m.execute(Cmd("OP", a=1, b=1, mode="add", dest=2)).status,
            m.execute(Cmd("OP", a=1, b=2, mode="cmp", dest=3)).status,
            m.execute(Cmd("WRITE", d=99, data=(0,) * cols)).status,
            m.execute(Cmd("READ", a=1, target="out", mask="TAG")).status,
            m.execute(Cmd("FOO")).status]
    checks["errors"] = errs == [E_SAME_ROW, E_MODE, E_ADDR, E_MASK, E_OPCODE] and snap == (m.mem, m.car, m.tag)
    return checks


if __name__ == "__main__":
    c = self_test()
    print(c)
    assert all(c.values())
