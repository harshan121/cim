"""Full-adder transition programs for the column arithmetic path (deterministic, no Monte Carlo).

Every column holds the same operand rows, so each column of the macro is an independent
sample of the same sequence (column 0 nearest the drivers, column cols-1 farthest):
  row 0 = 0, row 1 = 1, row 2 = 0, row 3 = 1   (operand rows; never overwritten)
  rows 8.. = writeback destinations

Full-adder state s = (a, b, cin); 8 states, 64 ordered transitions s -> s'.
ADD_BIT updates the carry: after ADD_BIT with s the carry is maj(s). A back-to-back
transition s -> s' is therefore only possible when s'.cin == maj(s) (32 of the 64);
for the other 32 a CARRY_SET imm=s'.cin is issued between the two ADD_BITs (the minimum
legal spacing for that transition). The order is a de Bruijn sequence B(8, 2) (every
ordered pair, including repeats s -> s, exactly once), closed back to its start.

Program sections:
  transitions   the 65 ADD_BITs of the de Bruijn walk (+ CARRY_SETs where needed)
  mixed         ADD_BIT alternating with Boolean LOGIC / READ / CARRY_GET, capture followed by
                an immediate WRITEBACK, the written row re-used as an operand, carry
                clearing with CARRY_SET 0 in the middle of a carry chain

  python3 fa_transitions.py         prints the program and its transition coverage
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cim.v2 import isa as I            # noqa: E402

ROW = {0: (0, 2), 1: (1, 3)}           # rows holding a 0 / a 1 (two of each, so a != b row always)
STATES = [(a, b, c) for a in (0, 1) for b in (0, 1) for c in (0, 1)]


def maj(s):
    return int(sum(s) >= 2)


def de_bruijn(k, n):
    """Standard B(k, n) (Lyndon-word construction), as a list of symbols of length k**n."""
    a, seq = [0] * k * n, []

    def db(t, p):
        if t > n:
            if n % p == 0:
                seq.extend(a[1:p + 1])
        else:
            a[t] = a[t - p]
            db(t + 1, p)
            for j in range(a[t - p] + 1, k):
                a[t] = j
                db(t + 1, t)
    db(1, 1)
    return seq


def rows_for(a, b):
    ra = ROW[a][0]
    rb = ROW[b][1] if a == b else ROW[b][0]
    return ra, rb


def init(cols):
    return [I.WRITE(0, [0] * cols), I.WRITE(1, [1] * cols), I.WRITE(2, [0] * cols), I.WRITE(3, [1] * cols)]


def full_walk():
    w = de_bruijn(8, 2)
    return w + w[:1]                       # 65 states, 64 ordered transitions


def transitions(cols, walk=None, part=None):
    """ADD_BIT walk through the given state indices (default: closed de Bruijn walk).
    part = (k, n): the k-th of n consecutive segments of the walk, overlapping by one state so
    that the n programs together contain every transition (shorter transients, less memory)."""
    if walk is None:
        walk = full_walk()
    if part is not None:
        k, n = part
        L = len(walk) - 1
        a, b = k * L // n, (k + 1) * L // n
        walk = walk[a:b + 1]
    p, carry, meta = init(cols), None, []
    for k, si in enumerate(walk):
        a, b, c = STATES[si]
        spaced = carry != c
        if spaced:
            p.append(I.CARRY_SET(c))
        p.append(I.ADD_BIT(*rows_for(a, b)))
        if k:
            meta.append({"from": STATES[walk[k - 1]], "to": (a, b, c), "back_to_back": not spaced})
        carry = maj((a, b, c))
    return p, meta


def mixed(cols):
    p = init(cols)
    p += [I.CARRY_SET(1), I.ADD_BIT(1, 3), I.LOGIC("XOR", 1, 0), I.ADD_BIT(1, 2),     # carry chain through logic
          I.LOGIC("AND", 1, 3), I.ADD_BIT(0, 2), I.READ(1), I.ADD_BIT(1, 3),
          I.WRITEBACK(8), I.READ(8),                                                   # capture -> immediate writeback
          I.ADD_BIT(8, 1), I.WRITEBACK(9), I.ADD_BIT(9, 8),                            # written rows as operands
          I.CARRY_SET(0), I.ADD_BIT(1, 3), I.CARRY_SET(0), I.ADD_BIT(1, 3),            # carry clear mid-chain
          I.CARRY_GET(), I.WRITEBACK(10), I.LOGIC("NOR", 0, 2), I.ADD_BIT(0, 2),
          I.CARRY_SET(1), I.ADD_BIT(0, 2), I.LOGIC("NAND", 1, 3), I.ADD_BIT(1, 3), I.CARRY_GET(),
          I.READ(8), I.READ(9), I.READ(10)]
    return p


# 9-corner screening (results/v2/premc/validate_fa9_*): the slowest RES capture is ADD_BIT with
# a = b (x must fall after SAE in the s / r / g units) and a sum transition in either direction,
# i.e. states (1,1,1), (0,0,1), (1,1,0), (0,0,0); the slowest for the direct units (d / e / h) is
# a != b. WORST_WALK enters every one of the eight states, each a = b state from both carry
# values and from a != b predecessors, with repeats (state indices into STATES).
WORST_WALK = [7, 7, 1, 0, 0, 6, 7, 3, 1, 5, 6, 2, 0, 4, 7, 1, 6, 0]


def worst(cols):
    """Short worst-case sequence for the 45-PVT matrix: WORST_WALK (back-to-back ADD_BITs, CARRY_SET
    only where the carry chain cannot reach the next state), then capture -> immediate writeback,
    Boolean / arithmetic alternation and read-back."""
    p, meta = transitions(cols, walk=WORST_WALK)
    p += [I.WRITEBACK(8), I.LOGIC("XOR", 1, 0), I.ADD_BIT(1, 3), I.WRITEBACK(9), I.LOGIC("AND", 8, 9),
          I.CARRY_GET(), I.READ(8), I.READ(9)]
    return p, meta


if __name__ == "__main__":
    p, meta = transitions(4)
    seen = {(m["from"], m["to"]) for m in meta}
    parts = [transitions(4, part=(k, 2)) for k in range(2)]
    seen2 = {(m["from"], m["to"]) for _, mm in parts for m in mm}
    print(f"two parts: {[len(x[0]) for x in parts]} commands, {len(seen2)}/64 transitions")
    print(f"transitions: {len(p)} commands, {sum(i.op == 'ADD_BIT' for i in p)} ADD_BIT, "
          f"{len(seen)}/64 ordered transitions, {sum(m['back_to_back'] for m in meta)} back-to-back")
    print(f"mixed: {len(mixed(4))} commands")
    p, meta = worst(4)
    print(f"worst: {len(p)} commands, {len(meta)} transitions, {sum(m['back_to_back'] for m in meta)} back-to-back")
