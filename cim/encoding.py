"""Vertical bit-plane encoding. This module does not depend on the CIM model.

Each column is one numeric lane. Plane k (one memory row) holds bit k of every
lane, LSB first: planes[k][lane] = (value[lane] >> k) & 1.

Values out of range raise ValueError. Out-of-range values are wrapped
(mod 2**width) only when you pass modular=True.
"""


def _check_width(width):
    if not isinstance(width, int) or width < 1:
        raise ValueError(f"width must be a positive int, got {width!r}")


def unsigned_range(width):
    return 0, (1 << width) - 1


def signed_range(width):
    return -(1 << (width - 1)), (1 << (width - 1)) - 1


def encode_unsigned(values, width, modular=False):
    _check_width(width)
    lo, hi = unsigned_range(width)
    words = []
    for v in values:
        if not isinstance(v, int) or isinstance(v, bool):
            raise TypeError(f"value must be int, got {v!r}")
        if not lo <= v <= hi:
            if not modular:
                raise ValueError(f"{v} does not fit in unsigned {width}-bit")
            v %= 1 << width
        words.append(v)
    return [[(w >> k) & 1 for w in words] for k in range(width)]


def encode_signed(values, width, modular=False):
    """Two's-complement encoding."""
    _check_width(width)
    lo, hi = signed_range(width)
    for v in values:
        if not isinstance(v, int) or isinstance(v, bool):
            raise TypeError(f"value must be int, got {v!r}")
        if not lo <= v <= hi and not modular:
            raise ValueError(f"{v} does not fit in signed {width}-bit")
    return encode_unsigned([v % (1 << width) for v in values], width)


def decode_unsigned(planes):
    if not planes:
        raise ValueError("need at least one plane")
    lanes = len(planes[0])
    if any(len(p) != lanes for p in planes):
        raise ValueError("planes have unequal length")
    out = [0] * lanes
    for k, p in enumerate(planes):
        for c, b in enumerate(p):
            if b not in (0, 1):
                raise ValueError(f"non-binary value {b!r}")
            out[c] |= b << k
    return out


def decode_signed(planes):
    width = len(planes)
    return [u - (1 << width) if u >> (width - 1) else u for u in decode_unsigned(planes)]
