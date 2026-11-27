"""V0 kernels. Each kernel only issues instructions to a CIMBank.

Row layout is up to the caller: an operand of width w lives in rows
base .. base+w-1, LSB first.
"""
from .isa import (ADD_BIT, CLEAR_CARRY, LOGIC, MASKED_WRITE_RESULT, READ,
                  SET_TAG, WRITE_RESULT)


# ---- Kernel A: Boolean vector computation ---------------------------------
def boolean_op(bank, fn, a, dst, b=None):
    """dst <- fn(M[a], M[b]) (or fn(M[a]) for NOT / PASS)."""
    bank.execute(LOGIC(fn, a, b))
    bank.execute(WRITE_RESULT(dst))


# ---- Kernel B: bit-serial unsigned addition --------------------------------
def add_unsigned(bank, a_base, b_base, dst_base, width):
    """dst <- (A + B) mod 2**width, processed one bit plane at a time, LSB first.

    Overflow: the destination keeps the low `width` bits. The carry out of the
    MSB stays in each column's carry latch (bank.units.carry), where it serves
    as the per-lane overflow flag. For an exact result, store operands
    zero-extended to width+1 planes and add at width+1.
    """
    bank.execute(CLEAR_CARRY())
    for k in range(width):
        bank.execute(ADD_BIT(a_base + k, b_base + k))
        bank.execute(WRITE_RESULT(dst_base + k))


# ---- Kernel C: masked updates ------------------------------------------------
def masked_copy(bank, src, dst, cond_row):
    """dst[c] <- src[c] only in columns where cond_row[c] == 1."""
    bank.execute(SET_TAG(cond_row))
    bank.execute(READ(src))
    bank.execute(MASKED_WRITE_RESULT(dst))


def masked_accumulate(bank, acc_base, x_base, width, cond_row):
    """In place: acc <- acc + x (mod 2**width) only in lanes where cond_row is 1.

    Unselected lanes still evaluate (columns are SIMD), but their stored bits are
    never written.
    """
    bank.execute(SET_TAG(cond_row))
    bank.execute(CLEAR_CARRY())
    for k in range(width):
        bank.execute(ADD_BIT(acc_base + k, x_base + k))
        bank.execute(MASKED_WRITE_RESULT(acc_base + k))
