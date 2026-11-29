"""V2.1 lightweight Boolean dependency-graph mapping and cost model (not a compiler).

A graph is a list of nodes in topological order:
  ("in", row)                         a memory row (one bit-plane of every lane)
  ("op", T, x, y)                     F = T[2 x + y], T a 4-bit truth table (any of the 16)
  ("not", x) / ("copy", x)            unary
Outputs: {node_index: destination_row}.

schedule(graph, outputs, arch, scratch_rows) -> command list (cim.v21 tuples), executed and checked
by Machine21; the command mix is priced with a measured cost table (cost()).

Mapping rules:
  feedback (I+, B2):  the most recent result stays in RES and is used as operand A (OPR); if RES
                      holds the second operand the truth table is swapped (T(a,b) -> T(b,a)); RES is
                      spilled (WB to a scratch row) only when it is still live and would be lost
  no feedback:        every intermediate result is written back (OP2 + WB), as in V2
Unary nodes on rows use single-row READ (COPY / NOT); on RES they fold into the next truth table.
"""
from .machine import Machine21, truth


def swap_T(T):
    """T(a, b) -> T'(a, b) = T(b, a)."""
    out = 0
    for a in (0, 1):
        for b in (0, 1):
            if (T >> (2 * b + a)) & 1:
                out |= 1 << (2 * a + b)
    return out


def negate_input_T(T, which):
    """Truth table of F(~a, b) (which = 0) or F(a, ~b) (which = 1)."""
    out = 0
    for a in (0, 1):
        for b in (0, 1):
            aa, bb = (1 - a, b) if which == 0 else (a, 1 - b)
            if (T >> (2 * aa + bb)) & 1:
                out |= 1 << (2 * a + b)
    return out


def evaluate(graph, inputs):
    """Reference evaluation, inputs: {row: [bits per lane]} -> list of node values."""
    vals = []
    for n in graph:
        if n[0] == "in":
            vals.append(inputs[n[1]])
        elif n[0] == "op":
            T, x, y = n[1], n[2], n[3]
            vals.append([(T >> (2 * a + b)) & 1 for a, b in zip(vals[x], vals[y])])
        elif n[0] == "not":
            vals.append([1 - v for v in vals[n[1]]])
        else:
            vals.append(list(vals[n[1]]))
    return vals


def schedule(graph, outputs, arch, scratch):
    """-> list of commands. scratch: free rows for spills / no-feedback intermediates.

    Invariant: every node with remaining uses is either in a row (loc) or in RES.
    """
    from .machine import ARCH
    fb = ARCH[arch].feedback
    any_row = next(n[1] for n in graph if n[0] == "in")
    uses = [0] * len(graph)
    for n in graph:
        if n[0] == "op":
            uses[n[2]] += 1
            uses[n[3]] += 1
        elif n[0] in ("not", "copy"):
            uses[n[1]] += 1
    for k in outputs:
        uses[k] += 1
    loc = {i: n[1] for i, n in enumerate(graph) if n[0] == "in"}
    free = list(scratch)
    cmds = []
    state = {"res": None}
    remaining = list(uses)

    def spill_if_needed(operands):
        r = state["res"]
        if r is None or r in loc:
            return
        if remaining[r] - sum(1 for o in operands if o == r) > 0:
            row = free.pop(0)
            cmds.append(("WB", row, None))
            loc[r] = row

    def consume(i):
        remaining[i] -= 1
        if remaining[i] == 0 and i in loc and loc[i] in scratch and i not in outputs:
            free.append(loc[i])

    def unary_T(v0, v1):                     # T(A, B) = v1 if A else v0 (independent of B)
        return (v0 | (v0 << 1)) | ((v1 | (v1 << 1)) << 2)

    for i, n in enumerate(graph):
        if n[0] == "in":
            continue
        if n[0] in ("not", "copy"):
            x, (v0, v1) = n[1], ((1, 0) if n[0] == "not" else (0, 1))
            ops = (x,)
        else:
            T, x, y = n[1], n[2], n[3]
            ops = (x, y)
            if x == y:
                v0, v1 = T & 1, (T >> 3) & 1
        spill_if_needed(ops)
        if n[0] in ("not", "copy") or x == y:
            if v0 == v1:
                cmds.append(("LOCAL", "RES", v0))
            elif x in loc and not (fb and state["res"] == x and x not in loc):
                cmds.append(("READ", loc[x], "COPY" if (v0, v1) == (0, 1) else "NOT", "res"))
            else:                                # value only in RES (feedback archs)
                assert fb and state["res"] == x, f"node {x} lost"
                cmds.append(("OPR", any_row, unary_T(v0, v1), "logic"))
        else:
            res = state["res"]
            if fb and res == x and x not in loc:
                cmds.append(("OPR", loc[y], T, "logic"))
            elif fb and res == y and y not in loc:
                cmds.append(("OPR", loc[x], swap_T(T), "logic"))
            elif fb and res == x and y in loc and x in loc:
                cmds.append(("OP2", loc[x], loc[y], T, "logic"))
            else:
                assert x in loc and y in loc, f"operand lost ({x}, {y})"
                cmds.append(("OP2", loc[x], loc[y], T, "logic"))
        for o in ops:
            consume(o)
        state["res"] = i
        if i in outputs:
            cmds.append(("WB", outputs[i], None))
            loc[i] = outputs[i]
            remaining[i] -= 1
        elif not fb and remaining[i] > 0:
            row = free.pop(0)
            cmds.append(("WB", row, None))
            loc[i] = row
    return cmds


def run_and_check(graph, outputs, arch, rows, cols, inputs, scratch):
    m = Machine21(rows, cols, arch)
    for r, bits in inputs.items():
        m.execute(("WRITE", r, tuple(bits), None))
    n0 = len(m.log)
    cmds = schedule(graph, outputs, arch, scratch)
    m.run(cmds)
    ref = evaluate(graph, inputs)
    for k, d in outputs.items():
        assert m.mem[d] == ref[k], f"output {k} wrong on {arch}"
    return m.log[n0:]


def cost(cmds, table, arch):
    """Energy (fJ) and latency (ns) of a command list from a cost table {kind: (fJ, ns)}.
    Conventional B2 executes OP2 as LOADA + OPB."""
    E = T = 0.0
    missing = set()
    for p in cmds:
        ks = command_kinds(p, arch)
        for k in ks:
            if k not in table:
                missing.add(k)
                continue
            e, t = table[k]
            E += e
            T += t
    return E, T, missing


def command_kinds(p, arch):
    op = p[0]
    if op == "OP2":
        mode = p[4]
        base = "add" if mode in ("add",) else ("sub" if mode == "sub" else ("cmpsub" if mode == "cmpsub" else "logic"))
        if arch == "conv21":
            return ["LOADA", f"OPB_{base}"]
        return [f"OP2_{base}"]
    if op == "OPR":
        mode = p[3]
        return [f"OPR_{'add' if mode == 'add' else 'logic'}"]
    if op == "READ":
        return ["READ"]
    if op == "WB":
        return ["WB_masked" if p[2] is not None else "WB"]
    if op == "WRITE":
        return ["WRITE"]
    if op == "LOCAL":
        return [f"LOCAL_{p[1]}_{p[2]}"]
    return [op]
