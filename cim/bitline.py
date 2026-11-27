"""Abstract bitline sensing.

FUNCTIONAL CONTRACT (an architectural assumption, NOT a verified circuit):

Asserting k wordlines (1 <= k <= max_sources) on a precharged differential
bitline pair gives, per column:
    BL  stays high only if every selected cell stores 1  -> AND of the cells
    BLB stays high only if every selected cell stores 0  -> NOR of the cells
For k = 1 this is a normal read: AND = A, NOR = NOT A.

Sensing must not disturb stored data. Whether a real cell (6T, 8T, 9T, 10T,
...) can do this reliably needs transistor-level checks. See
docs/spice_plan.md. To model a different sensing scheme, replace this module
and keep its return format: two per-column lists (and_line, nor_line).
"""


def sense(array, rows):
    """Sense the given rows together. Returns (and_line, nor_line); memory is unchanged."""
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("sense needs at least one source row")
    if len(rows) > array.max_sources:
        raise ValueError(f"{len(rows)} source rows exceed max_sources={array.max_sources}")
    if len(set(rows)) != len(rows):
        raise ValueError(f"source rows must be distinct, got {rows}")
    data = [array.read_row(r) for r in rows]
    and_line = [int(all(d[c] for d in data)) for c in range(array.cols)]
    nor_line = [int(not any(d[c] for d in data)) for c in range(array.cols)]
    return and_line, nor_line
