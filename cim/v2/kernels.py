"""V2 microprograms (software kernels) built only from cim.v2.isa instructions.

Every kernel issues instructions to a Machine (m.execute). No kernel computes
its result with native arithmetic: Python arithmetic appears only in host-side
encoding/decoding and in the host port of the shared accumulator, where it
models a digital block outside the array and is counted (reduction_ops).

Data representation: an operand is a Field, the list of rows holding its bits,
LSB first (vertical bit planes, one lane per column). Fields can alias rows, so
zero/sign extension and logical shifts by row addressing cost nothing.

Conventions (see docs/v2_architecture.md, "Data representation"):
  * unsigned: width w, range 0 .. 2^w - 1
  * signed:   two's complement, width w, range -2^(w-1) .. 2^(w-1) - 1
  * add/sub:  result width = output field width; higher bits are truncated
              (mod 2^w_out). CAR holds the unsigned carry / no-borrow flag.
  * multiply: exact result needs w_a + w_b bits; a narrower output field keeps
              the low bits (truncation).
  * comparisons leave the predicate in CAR (and optionally TAG / a row).
  * the destination of add/sub may alias an operand (in-place) unless noted.
Constant rows (Layout.Z0, Z1 = all zeros, ONE = all ones) are initialised with
BROADCAST by Layout.init and must not be overwritten.
"""
from dataclasses import dataclass
from typing import Tuple

from .isa import (ADD_BIT, BROADCAST, CARRY_GET, CARRY_SET, LOGIC, MOVE, NOT, READ,
                  TAG_SET, WRITE, WRITEBACK)
from .machine import to_int


# ---- data placement --------------------------------------------------------------
@dataclass(frozen=True)
class Field:
    rows: Tuple[int, ...]
    signed: bool = False

    @property
    def width(self):
        return len(self.rows)

    def __getitem__(self, k):
        return self.rows[k]

    def bit(self, k, zero):
        """Row of bit k with zero/sign extension beyond the width."""
        if k < self.width:
            return self.rows[k]
        return self.rows[-1] if self.signed else zero

    def slice(self, lo, hi=None):
        return Field(self.rows[lo:hi], self.signed)

    def shl_view(self, s, zero):
        """Logical shift left by s as an addressing view (same width, no instructions)."""
        return Field(tuple([zero] * s) + self.rows[:self.width - s], self.signed)

    def shr_view(self, s, zero, arithmetic=False):
        fill = self.rows[-1] if arithmetic else zero
        return Field(self.rows[s:] + tuple([fill] * s), self.signed)


class Layout:
    """Row allocator for one bank. Reserves constant rows at the top of the array."""

    def __init__(self, rows):
        self.rows = rows
        self.Z0, self.Z1, self.ONE = rows - 1, rows - 2, rows - 3
        self.next = 0
        self.names = {}

    def alloc(self, name, width, signed=False):
        if self.next + width > self.rows - 3:
            raise MemoryError(f"layout: no room for {name} ({width} rows)")
        f = Field(tuple(range(self.next, self.next + width)), signed)
        self.next += width
        self.names[name] = f
        return f

    def row(self, name):
        return self.alloc(name, 1)[0]

    def used(self):
        return self.next + 3

    def init(self, m, bank=None):
        m.execute(BROADCAST(self.Z0, 0), bank)
        m.execute(BROADCAST(self.Z1, 0), bank)
        m.execute(BROADCAST(self.ONE, 1), bank)


# ---- host data movement through the port (counted WRITE / READ instructions) -------------
def load(m, f, values, bank=None):
    """Write per-lane integer values into field f (one WRITE per bit plane)."""
    w = f.width
    for k in range(w):
        m.execute(WRITE(f[k], [(v >> k) & 1 for v in values]), bank)


def load_lanes(m, f, values, bank=0):
    load(m, f, [v % (1 << f.width) for v in values], bank)


def read(m, f, bank=0):
    """Read a field back through READ instructions and decode it (host side)."""
    w = f.width
    planes = [m.execute(READ(f[k]), bank) for k in range(w)]
    out = []
    for c in range(m.cols):
        u = sum(planes[k][c] << k for k in range(w))
        out.append(u - (1 << w) if f.signed and u >> (w - 1) else u)
    return out


def clear(m, f, bank=None):
    for r in f.rows:
        m.execute(BROADCAST(r, 0), bank)


def broadcast_value(m, f, value, bank=None, mask=None):
    """Distribute one scalar to every lane (BROADCAST per bit plane)."""
    for k in range(f.width):
        m.execute(BROADCAST(f[k], (value >> k) & 1, mask), bank)


# ---- Boolean -------------------------------------------------------------------------
_SAME = {"AND": "COPY", "OR": "COPY", "NAND": "NOT", "NOR": "NOT", "XOR": 0, "XNOR": 1}


def logic(m, fn, a, b, d, bank=None):
    """Bitwise d <- fn(a, b) over fields (b ignored for NOT / COPY).

    A repeated operand row (a[k] == b[k], e.g. a XOR a) is executed as its exact single-input
    equivalent: AND / OR -> COPY, NAND / NOR -> NOT, XOR -> constant 0, XNOR -> constant 1
    (BROADCAST, no sensing; RES is then not updated for that bit). V2.1 fix: the ISA rejects
    two-source instructions with a == b, so the kernel previously raised for a XOR a.
    """
    for k in range(d.width):
        if fn in ("NOT", "COPY"):
            m.execute(LOGIC(fn, a[k]), bank)
        elif a[k] == b[k]:
            eq = _SAME[fn]
            if isinstance(eq, int):
                m.execute(BROADCAST(d[k], eq), bank)
                continue
            m.execute(LOGIC(eq, a[k]), bank)
        else:
            m.execute(LOGIC(fn, a[k], b[k]), bank)
        m.execute(WRITEBACK(d[k]), bank)


# ---- arithmetic -----------------------------------------------------------------------
def _check_tmp(tmp, *fields):
    """A scratch row must not be one of the operand rows (it would be overwritten)."""
    if tmp is not None and any(tmp in f.rows for f in fields if f is not None):
        raise ValueError(f"tmp row {tmp} aliases an operand row")


def _two_rows(m, L, ra, rb, tmp, bank):
    """Physical rows for a two-source primitive whose logical operands are rows ra, rb.

    The ISA (and architecture A physically) rejects the same row twice. Two cases reach here:
      * both operands extended through the SAME constant zero row (e.g. shift views filled
        with L.Z0): the operand values are both 0 -> use the two distinct zero rows Z0, Z1;
      * a genuine repeated operand (A + A, a shared sign row, the same field twice): copy one
        operand into the scratch row tmp first. Without tmp this is an error, never a silent
        substitution (V2.1 fix: the former code replaced any repeated row by Z0 / Z1, i.e.
        A + A was computed as 0 + 0).
    MOVE (COPY + WRITEBACK) does not touch CAR, so carry chains are preserved.
    """
    if ra != rb:
        return ra, rb
    if ra in (L.Z0, L.Z1):
        return L.Z0, L.Z1
    if tmp is None:
        raise ValueError(f"operands alias row {ra}: pass tmp=<scratch row> (repeated operand)")
    m.execute(MOVE(ra, tmp), bank)
    return ra, tmp


def add(m, L, a, b, d, bank=None, mask=None, tmp=None):
    """d <- a + b (mod 2^d.width). Operands are extended (zero or sign) to d.width.

    mask="TAG" makes the update conditional per lane (masked accumulation when d is a).
    Final CAR = carry out of bit d.width-1 (unsigned overflow flag).
    tmp: scratch row, required only when a and b share a physical (non-zero-constant) row.
    """
    _check_tmp(tmp, a, b, d)
    m.execute(CARRY_SET(0), bank)
    for k in range(d.width):
        ra, rb = _two_rows(m, L, a.bit(k, L.Z0), b.bit(k, L.Z1), tmp, bank)
        m.execute(ADD_BIT(ra, rb), bank)
        m.execute(WRITEBACK(d[k], mask), bank)


def add_signed(m, L, a, b, d, ovf=None, tmp=None, bank=None):
    """Two's-complement d <- a + b (mod 2^w). Optional ovf row <- signed overflow.

    ovf = (a_msb XNOR b_msb) AND (d_msb XOR a_msb); requires d distinct from a and b.
    """
    add(m, L, a, b, d, bank)
    if ovf is not None:
        w = d.width
        am, bm = a.bit(w - 1, L.Z0), b.bit(w - 1, L.Z1)
        m.execute(LOGIC("XNOR", am, bm), bank)
        m.execute(WRITEBACK(tmp), bank)
        m.execute(LOGIC("XOR", d[w - 1], am), bank)
        m.execute(WRITEBACK(ovf), bank)
        m.execute(LOGIC("AND", tmp, ovf), bank)
        m.execute(WRITEBACK(ovf), bank)


def sub(m, L, a, b, d, tmp, bank=None, mask=None):
    """d <- a - b (mod 2^w) = a + NOT b + 1. Final CAR = 1 iff no borrow (a >= b unsigned)."""
    _check_tmp(tmp, a, b, d)
    m.execute(CARRY_SET(1), bank)
    for k in range(d.width):
        rb = b.bit(k, L.Z1)
        m.execute(NOT(rb), bank)
        m.execute(WRITEBACK(tmp), bank)
        m.execute(ADD_BIT(a.bit(k, L.Z0), tmp), bank)
        m.execute(WRITEBACK(d[k], mask), bank)


def compare_ge(m, L, a, b, tmp, signed=False, width=None, bank=None):
    """CAR <- (a >= b) per lane, from the carry chain of a + NOT b + 1 (no result written).

    Signed: both MSBs are inverted (offset-binary), which turns signed order into
    unsigned order: at the MSB the chain adds NOT a_msb and b_msb.
    """
    w = width or max(a.width, b.width)
    _check_tmp(tmp, a, b)
    m.execute(CARRY_SET(1), bank)
    for k in range(w):
        ra, rb = a.bit(k, L.Z0), b.bit(k, L.Z1)
        if signed and k == w - 1:
            m.execute(NOT(ra), bank)
            m.execute(WRITEBACK(tmp), bank)
            m.execute(ADD_BIT(tmp, rb), bank)
        else:
            m.execute(NOT(rb), bank)
            m.execute(WRITEBACK(tmp), bank)
            m.execute(ADD_BIT(ra, tmp), bank)


def compare(m, L, rel, a, b, out, tmp, signed=False, bank=None):
    """out row <- (a rel b), rel in < <= > >=. Also leaves the predicate in TAG."""
    x, y = (a, b) if rel in (">=", "<") else (b, a)       # a <= b  ==  b >= a
    compare_ge(m, L, x, y, tmp, signed, bank=bank)
    m.execute(CARRY_GET(), bank)                           # RES <- (x >= y)
    if rel in (">=", "<="):
        m.execute(WRITEBACK(out), bank)
    else:                                                  # < , >  = NOT (>=)
        m.execute(WRITEBACK(tmp), bank)
        m.execute(NOT(tmp), bank)
        m.execute(WRITEBACK(out), bank)
    m.execute(TAG_SET("COPY", out), bank)


def equal(m, a, b, out, bank=None):
    """out row <- (a == b): out starts at 1 and is cleared in lanes where any bit differs."""
    m.execute(BROADCAST(out, 1), bank)
    for k in range(a.width):
        m.execute(TAG_SET("XOR", a[k], b[k]), bank)
        m.execute(BROADCAST(out, 0, "TAG"), bank)


def shift(m, L, a, d, s, direction, arithmetic=False, bank=None):
    """Materialised logical / arithmetic shift by s using MOVE and BROADCAST (d may be a)."""
    w = d.width
    if direction == "left":
        for k in reversed(range(w)):
            if k - s >= 0:
                if a[k - s] != d[k]:
                    m.execute(MOVE(a[k - s], d[k]), bank)
            else:
                m.execute(BROADCAST(d[k], 0), bank)
    else:
        for k in range(w):
            if k + s < w:
                if a[k + s] != d[k]:
                    m.execute(MOVE(a[k + s], d[k]), bank)
            elif arithmetic:
                if a[w - 1] != d[k]:
                    m.execute(MOVE(a[w - 1], d[k]), bank)
            else:
                m.execute(BROADCAST(d[k], 0), bank)


def select(m, cond, a, b, d, bank=None):
    """d <- cond ? a : b per lane (cond is a row)."""
    m.execute(TAG_SET("COPY", cond), bank)
    for k in range(d.width):
        if a[k] != d[k]:
            m.execute(MOVE(a[k], d[k], "TAG"), bank)
    if b.rows != d.rows:
        m.execute(TAG_SET("NOT", cond), bank)
        for k in range(d.width):
            m.execute(MOVE(b[k], d[k], "TAG"), bank)


def masked_accumulate(m, L, acc, x, cond, bank=None):
    """acc <- acc + x (mod 2^w) only in lanes where row cond = 1."""
    m.execute(TAG_SET("COPY", cond), bank)
    add(m, L, acc, x, acc, bank, mask="TAG")


def multiply(m, L, a, b, p, nb=None, bank=None):
    """p <- a * b, shift-and-add with TAG predication.

    Unsigned when a and b are unsigned; two's complement when both are signed (the
    last partial product, weight -2^(wb-1), is subtracted). p.width = wa + wb gives
    the exact product; a narrower p keeps the low bits. nb: field of wa scratch rows
    (signed only) that receives NOT a.
    """
    wa, wb, wo = a.width, b.width, p.width
    signed = a.signed and b.signed
    if a.signed != b.signed:
        raise ValueError("mixed signedness: extend the unsigned operand by one zero bit first")
    ext = (lambda i: a.bit(i, L.Z0)) if signed else (lambda i: a[i] if i < wa else None)
    last_sub = signed
    # partial product 0 (or the negated one if wb == 1 and signed)
    if not (signed and wb == 1):
        for i in range(wo):
            r = ext(i)
            if r is None:
                m.execute(BROADCAST(p[i], 0), bank)
            else:
                m.execute(LOGIC("AND", r, b[0]), bank)
                m.execute(WRITEBACK(p[i]), bank)
    else:
        clear(m, p, bank)
    if signed:
        for i in range(wa):
            m.execute(NOT(a[i]), bank)
            m.execute(WRITEBACK(nb[i]), bank)
    first = 0 if (signed and wb == 1) else 1
    for j in range(first, wb):
        if j >= wo:
            break
        neg = last_sub and j == wb - 1
        m.execute(TAG_SET("COPY", b[j]), bank)
        m.execute(CARRY_SET(1 if neg else 0), bank)
        n_bits = (wo - j) if signed else min(wa, wo - j)
        for i in range(n_bits):
            src = (nb.bit(i, L.Z0) if neg else ext(i))
            m.execute(ADD_BIT(p[i + j], src), bank)
            m.execute(WRITEBACK(p[i + j], "TAG"), bank)
        if not signed and j + wa < wo:          # carry out into the next (zero) product bit
            m.execute(CARRY_GET(), bank)
            m.execute(WRITEBACK(p[j + wa], "TAG"), bank)


# ---- counting and reductions -----------------------------------------------------------
def popcount_rows(m, L, rows, cnt, bank=None):
    """Per lane: cnt <- number of 1s among the given rows (vertical popcount)."""
    clear(m, cnt, bank)
    for t, r in enumerate(rows, start=1):
        m.execute(CARRY_SET(0), bank)
        m.execute(ADD_BIT(cnt[0], r), bank)
        m.execute(WRITEBACK(cnt[0]), bank)
        for j in range(1, min(cnt.width, t.bit_length())):
            m.execute(ADD_BIT(cnt[j], L.Z0), bank)
            m.execute(WRITEBACK(cnt[j]), bank)


def xor_rows(m, rows, d, bank=None):
    """Per lane: d <- XOR of the given rows (parity)."""
    if len(rows) == 1:
        m.execute(MOVE(rows[0], d), bank)
        return
    m.execute(LOGIC("XOR", rows[0], rows[1]), bank)
    m.execute(WRITEBACK(d), bank)
    for r in rows[2:]:
        m.execute(LOGIC("XOR", d, r), bank)
        m.execute(WRITEBACK(d), bank)


class SharedAccumulator:
    """Host-side accumulator at the macro edge (one per macro, not per column).

    It sees only READ responses. Each READ of a bit plane is one data transfer of
    `cols` bits and one reduction op (popcount + shift-add of a cols-bit word).
    The accumulator itself is not characterised electrically.
    """

    def __init__(self, m, bank=0):
        self.m, self.bank, self.acc = m, bank, 0

    def add_plane(self, row, weight, op="sum"):
        bits = self.m.execute(READ(row), self.bank)
        self.m.stats["reduction_ops"] += 1
        if op == "sum":
            self.acc += weight * sum(bits)
        else:                     # parity
            self.acc ^= sum(bits) & 1
        return self.acc


def reduce_sum_shared(m, f, bank=0):
    """Sum of field f over all lanes via the shared accumulator (signed-aware)."""
    sa = SharedAccumulator(m, bank)
    for k in range(f.width):
        w = -(1 << k) if (f.signed and k == f.width - 1) else (1 << k)
        sa.add_plane(f[k], w)
    return sa.acc


def lane_shift(m, src_row, dst_row, s, bank=0):
    """dst <- src shifted down by s lanes (lane c receives lane c+s), through the port."""
    bits = m.execute(READ(src_row), bank)
    m.execute(WRITE(dst_row, bits[s:] + [0] * s), bank)
    m.stats["lane_moves"] += 1


def reduce_sum_tree(m, L, f, work, shifted, bank=0):
    """Sum over lanes by log2(cols) levels of (lane shift through the port, in-array add).

    work: field wide enough for the total (>= f.width + log2(cols)); receives the
    running sums; lane 0 holds the result. shifted: scratch field of the same width.
    Returns the total decoded from lane 0 (one READ per plane).
    """
    cols = m.cols
    logic(m, "COPY", f, None, Field(work.rows[:f.width]), bank)
    for k in range(f.width, work.width):          # zero/sign extend into the work field
        if f.signed:
            m.execute(MOVE(f[f.width - 1], work[k]), bank)
        else:
            m.execute(BROADCAST(work[k], 0), bank)
    s = 1
    while s < cols:
        for k in range(work.width):
            lane_shift(m, work[k], shifted[k], s, bank)
        add(m, L, work, Field(shifted.rows, work.signed), work, bank)
        s *= 2
    planes = [m.execute(READ(r), bank) for r in work.rows]
    u = sum(planes[k][0] << k for k in range(work.width))
    return u - (1 << work.width) if work.signed and u >> (work.width - 1) else u


def popcount_lanes(m, row, bank=0):
    """Number of 1s across the lanes of one row (shared accumulator)."""
    return SharedAccumulator(m, bank).add_plane(row, 1)


def xor_lanes(m, row, bank=0):
    """Parity across the lanes of one row (shared accumulator)."""
    return SharedAccumulator(m, bank).add_plane(row, 1, op="parity")


# ---- GF(2) -------------------------------------------------------------------------------
def gf2_add(m, a, b, d, bank=None):
    logic(m, "XOR", a, b, d, bank)


def gf2_mul(m, a, b, d, bank=None):
    """Elementwise product over GF(2) (= AND)."""
    logic(m, "AND", a, b, d, bank)


def gf2_dot(m, a, b, d, bank=None):
    """Per lane: d <- XOR_k (a_k AND b_k) (GF(2) inner product of vertical bit vectors)."""
    m.execute(LOGIC("AND", a[0], b[0]), bank)
    m.execute(WRITEBACK(d), bank)
    for k in range(1, a.width):
        m.execute(TAG_SET("AND", a[k], b[k]), bank)
        m.execute(NOT(d), bank)
        m.execute(WRITEBACK(d, "TAG"), bank)


def gf2_matvec(m, mat, x, xb, d, bank=None):
    """y = M x over GF(2). Lane i holds row i of M (field mat, one plane per column of M).

    The vector x (host scalars) is distributed with BROADCAST into field xb, then each
    lane computes its GF(2) inner product into row d.
    """
    for k, bit in enumerate(x):
        m.execute(BROADCAST(xb[k], bit), bank)
    gf2_dot(m, mat, xb, d, bank)


def clmul(m, L, a, b, p, bank=None):
    """Carry-less (GF(2)[x]) product p <- a * b; p.width = wa + wb - 1 for the exact result."""
    wa, wo = a.width, p.width
    for i in range(wo):
        if i < wa:
            m.execute(LOGIC("AND", a[i], b[0]), bank)
            m.execute(WRITEBACK(p[i]), bank)
        else:
            m.execute(BROADCAST(p[i], 0), bank)
    for j in range(1, b.width):
        m.execute(TAG_SET("COPY", b[j]), bank)
        for i in range(wa):
            if i + j < wo:
                m.execute(LOGIC("XOR", p[i + j], a[i]), bank)
                m.execute(WRITEBACK(p[i + j], "TAG"), bank)


def gf2m_mul(m, L, a, b, p, poly, bank=None):
    """GF(2^n) product: clmul then reduction modulo poly (int with bit n set).

    p: 2n-1 rows; the field element is left in p[0:n].
    """
    n = a.width
    clmul(m, L, a, b, p, bank)
    taps = [i for i in range(n) if (poly >> i) & 1]
    for k in range(2 * n - 2, n - 1, -1):
        m.execute(TAG_SET("COPY", p[k]), bank)
        for i in taps:                        # p[k-n+i] ^= 1 where p[k] = 1
            r = p[k - n + i]
            m.execute(NOT(r), bank)
            m.execute(WRITEBACK(r, "TAG"), bank)


# ---- dot product -----------------------------------------------------------------------------
def dot_product(m, L, a, b, p, nb=None, method="shared", work=None, shifted=None, bank=0):
    """sum over lanes of a[c] * b[c]: per-lane multiply into p, then a cross-lane reduction.

    method "shared": shared accumulator reads each product plane (p.width READs).
    method "tree":   log2(cols) lane-shift + add levels in the array (work/shifted fields).
    """
    multiply(m, L, a, b, p, nb, bank)
    if method == "shared":
        return reduce_sum_shared(m, p, bank)
    return reduce_sum_tree(m, L, p, work, shifted, bank)


def mask_int(bits):
    return to_int(bits)
