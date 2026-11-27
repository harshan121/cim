"""Binary storage array.

A rows x cols grid of 1-bit cells. This module only stores bits: it has no
compute behaviour. Reads return copies, so a caller cannot change stored
state by accident. Bits change only through `write_row` or `reset`.

The `peek_*`, `load_planes` and `extract_planes` helpers are host/debug
access. They are not architectural instructions and are not counted.
"""


def check_bit(b):
    if not (isinstance(b, int) and b in (0, 1)):
        raise ValueError(f"bit must be 0 or 1, got {b!r}")
    return int(b)


def check_bits(bits, length, name="data"):
    if not isinstance(bits, (list, tuple)):
        raise TypeError(f"{name} must be a list of bits")
    if len(bits) != length:
        raise ValueError(f"{name} has length {len(bits)}, expected {length}")
    return [check_bit(b) for b in bits]


class MemoryArray:
    def __init__(self, rows=8, cols=8, max_sources=2):
        for name, v in (("rows", rows), ("cols", cols), ("max_sources", max_sources)):
            if not isinstance(v, int) or v < 1:
                raise ValueError(f"{name} must be a positive int, got {v!r}")
        self.rows = rows
        self.cols = cols
        self.max_sources = max_sources   # most wordlines that may be sensed together
        self.reset()

    # ---- validation ----------------------------------------------------
    def check_row(self, r):
        if not isinstance(r, int) or isinstance(r, bool) or not 0 <= r < self.rows:
            raise ValueError(f"row {r!r} out of range 0..{self.rows - 1}")
        return r

    def check_col(self, c):
        if not isinstance(c, int) or isinstance(c, bool) or not 0 <= c < self.cols:
            raise ValueError(f"column {c!r} out of range 0..{self.cols - 1}")
        return c

    # ---- architectural access -----------------------------------------
    def read_row(self, r):
        return list(self._bits[self.check_row(r)])

    def write_row(self, r, data, mask=None):
        """Write `data` into row r. With `mask`, write only columns where mask is 1.

        Returns a list of (row, col, old, new) for bits that actually changed.
        """
        self.check_row(r)
        data = check_bits(data, self.cols)
        mask = [1] * self.cols if mask is None else check_bits(mask, self.cols, "mask")
        changes = []
        row = self._bits[r]
        for c in range(self.cols):
            if mask[c] and row[c] != data[c]:
                changes.append((r, c, row[c], data[c]))
                row[c] = data[c]
        return changes

    def reset(self):
        """Clear every cell to 0. Returns the list of changed bits."""
        old = getattr(self, "_bits", None)
        changes = []
        if old is not None:
            changes = [(r, c, 1, 0) for r in range(self.rows)
                       for c in range(self.cols) if old[r][c]]
        self._bits = [[0] * self.cols for _ in range(self.rows)]
        return changes

    # ---- host / debug access (not counted) -----------------------------
    def peek(self, r, c):
        return self._bits[self.check_row(r)][self.check_col(c)]

    def snapshot(self):
        return [list(row) for row in self._bits]

    def load_planes(self, base, planes):
        """Debug load: place bit-plane rows starting at `base` (no counting)."""
        for i, p in enumerate(planes):
            self.write_row(base + i, p)

    def extract_planes(self, base, width):
        return [self.read_row(base + i) for i in range(width)]

    def show(self, labels=None):
        labels = labels or {}
        head = "      " + " ".join(f"{c:>2}" for c in range(self.cols))
        lines = [head]
        for r in range(self.rows):
            bits = " ".join(f"{b:>2}" for b in self._bits[r])
            lines.append(f"r{r:<3}| {bits}  {labels.get(r, '')}".rstrip())
        return "\n".join(lines)
