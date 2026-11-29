"""V2.1 kernels: architecture-aware command sequences on vertical bit-planes (LSB first).

Every kernel emits commands through Machine21.execute, so the command sequence (and its count)
is exactly what each architecture executes. Constant rows (Layout21): Z0, Z1 = 0, ONE = 1.

Single-row unary access: ("READ", a, "COPY"|"NOT", "res"|"tag").
"""
from .machine import Machine21


class Layout21:
    def __init__(self, rows):
        self.rows = rows
        self.Z0, self.Z1, self.ONE = rows - 1, rows - 2, rows - 3
        self.next = 0

    def alloc(self, width):
        if self.next + width > self.rows - 3:
            raise MemoryError("layout full")
        r = list(range(self.next, self.next + width))
        self.next += width
        return r

    def init(self, m):
        m.execute(("WRITE", self.Z0, (0,) * m.cols, None))
        m.execute(("WRITE", self.Z1, (0,) * m.cols, None))
        m.execute(("WRITE", self.ONE, (1,) * m.cols, None))


def bit(f, k, zero, signed=False):
    if k < len(f):
        return f[k]
    return f[-1] if signed else zero


def _pair(m, L, ra, rb, tmp):
    """Distinct physical rows for a two-operand command (see V2 fix; ISA restriction kept)."""
    if ra != rb:
        return ra, rb
    if ra in (L.Z0, L.Z1):
        return L.Z0, L.Z1
    if tmp is None:
        raise ValueError(f"operands alias row {ra}: pass tmp")
    m.execute(("READ", ra, "COPY", "res"))
    m.execute(("WB", tmp, None))
    return ra, tmp


def add(m, L, a, b, d, signed=False, mask=None, tmp=None):
    """d <- a + b. 1 + 2W commands on every architecture (CAR <- 0 local or latch cycle)."""
    m.execute(("LOCAL", "CAR", 0))
    for k in range(len(d)):
        ra, rb = _pair(m, L, bit(a, k, L.Z0, signed), bit(b, k, L.Z1, signed), tmp)
        m.execute(("OP2", ra, rb, None, "add"))
        m.execute(("WB", d[k], mask))


def sub(m, L, a, b, d, tmp=None, signed=False, mask=None):
    """d <- a - b, CAR = no-borrow.
    native: CAR <- 1, W x (SUB, WB)                  = 1 + 2W   (8-bit: 17)
    V2-style: CAR <- 1, W x (NOT b, WB tmp, ADD, WB)  = 1 + 4W   (8-bit: 33)"""
    m.execute(("LOCAL", "CAR", 1))
    for k in range(len(d)):
        ra, rb = bit(a, k, L.Z0, signed), bit(b, k, L.Z1, signed)
        if m.caps.native_sub:
            ra, rb = _pair(m, L, ra, rb, tmp)
            m.execute(("OP2", ra, rb, None, "sub"))
        else:
            if tmp is None:
                raise ValueError("non-native subtraction needs tmp")
            m.execute(("READ", rb, "NOT", "res"))
            m.execute(("WB", tmp, None))
            m.execute(("OP2", ra, tmp, None, "add"))
        m.execute(("WB", d[k], mask))


def compare_ge(m, L, a, b, tmp=None, signed=False):
    """CAR <- (a >= b).
    native (carry only): CAR <- 1, W x CMPSUB                      = 1 + W   (8-bit: 9)
      signed: the MSB step computes b_msb + ~a_msb (operands swapped: offset-binary order)
    V2-style: CAR <- 1, W x (NOT, WB tmp, ADD)                     = 1 + 3W  (8-bit: 25)"""
    w = max(len(a), len(b))
    m.execute(("LOCAL", "CAR", 1))
    for k in range(w):
        ra, rb = bit(a, k, L.Z0, signed), bit(b, k, L.Z1, signed)
        msb = signed and k == w - 1
        if m.caps.native_sub:
            x, y = (rb, ra) if msb else (ra, rb)
            x, y = _pair(m, L, x, y, tmp)
            m.execute(("OP2", x, y, None, "cmpsub"))
        else:
            if tmp is None:
                raise ValueError("non-native compare needs tmp")
            if msb:
                m.execute(("READ", ra, "NOT", "res"))
                m.execute(("WB", tmp, None))
                m.execute(("OP2", tmp, rb, None, "add"))
            else:
                m.execute(("READ", rb, "NOT", "res"))
                m.execute(("WB", tmp, None))
                m.execute(("OP2", ra, tmp, None, "add"))


def logic(m, fn, a, b, d):
    for k in range(len(d)):
        if a[k] == b[k]:
            from .machine import truth
            T = truth(fn)
            v0, v1 = T & 1, (T >> 3) & 1          # F(0,0), F(1,1)
            if v0 == v1:
                m.execute(("WRITE", d[k], (v0,) * m.cols, None))
                continue
            m.execute(("READ", a[k], "COPY" if v1 else "NOT", "res"))
        else:
            m.execute(("OP2", a[k], b[k], fn, "logic"))
        m.execute(("WB", d[k], None))


def multiply(m, L, a, b, p):
    """p <- a * b (unsigned), shift-and-add with TAG predication.
    Per multiplier bit j: TAG <- b[j] (single-row sense), CAR <- 0, wa x (ADD, masked WB),
    carry-out: RES <- CAR (local on V2.1; sense0 on I_ref), masked WB."""
    wa, wb, wo = len(a), len(b), len(p)
    for r in p:
        m.execute(("WRITE", r, (0,) * m.cols, None))
    for j in range(wb):
        m.execute(("READ", b[j], "COPY", "tag"))
        m.execute(("LOCAL", "CAR", 0))
        n = min(wa, wo - j)
        for i in range(n):
            m.execute(("OP2", p[i + j], a[i], None, "add"))
            m.execute(("WB", p[i + j], "TAG"))
        if j + wa < wo:
            m.execute(("LOCAL", "RES", "CAR"))
            m.execute(("WB", p[j + wa], "TAG"))


def masked_add(m, L, acc, x, cond_row):
    """acc <- acc + x where cond (TAG predication)."""
    m.execute(("READ", cond_row, "COPY", "tag"))
    add(m, L, acc, x, acc, mask="TAG")


def accumulate(m, L, acc, x, times):
    for _ in range(times):
        add(m, L, acc, x, acc)


def chain(m, rows, fns, d):
    """d <- (((r0 f1 r1) f2 r2) f3 r3) ... one bit-plane.
    feedback: OP2(r0, r1), then OPR(r_k, f_k) per stage, one WB      = n commands + 1
    without:  OP2 + WB tmp per stage (spill every intermediate)       = 2(n - 1) + ... """
    if m.caps.feedback:
        m.execute(("OP2", rows[0], rows[1], fns[0], "logic"))
        for r, f in zip(rows[2:], fns[1:]):
            m.execute(("OPR", r, f, "logic"))
        m.execute(("WB", d, None))
    else:
        tmp = d
        m.execute(("OP2", rows[0], rows[1], fns[0], "logic"))
        m.execute(("WB", tmp, None))
        for r, f in zip(rows[2:], fns[1:]):
            m.execute(("OP2", tmp, r, f, "logic"))
            m.execute(("WB", tmp, None))
