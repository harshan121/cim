"""V0 demo: Boolean kernel, 4-bit and 8-bit bit-serial addition, masked update.

Run from the repository root:  python3 examples/demo.py [--trace-json out.json]
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from cim import COUNTER_DEFS, CIMBank, kernels               # noqa: E402
from cim.encoding import decode_unsigned, encode_unsigned    # noqa: E402
from cim.isa import WRITE                                    # noqa: E402


def counters(bank):
    w = max(len(k) for k in COUNTER_DEFS)
    return "\n".join(f"  {k:<{w}} {v:>6}  [{COUNTER_DEFS[k][0]}]"
                     for k, v in bank.counters.items())


def kernel_a():
    print("=== Kernel A: Boolean vector computation (8x8 default bank) ===")
    bank = CIMBank()
    bank.execute(WRITE(0, [0, 0, 1, 1, 0, 1, 0, 1]))
    bank.execute(WRITE(1, [0, 1, 0, 1, 1, 1, 0, 0]))
    labels = {0: "A", 1: "B"}
    for dst, fn in zip(range(2, 7), ["AND", "OR", "XOR", "XNOR", "NOR"]):
        kernels.boolean_op(bank, fn, 0, dst, 1)
        labels[dst] = f"A {fn} B"
    kernels.boolean_op(bank, "NOT", 0, 7)
    labels[7] = "NOT A"
    print(bank.mem.show(labels))
    print()


def kernel_b(width, a, b, trace_path=None):
    print(f"=== Kernel B: {width}-bit bit-serial addition, {len(a)} lanes ===")
    bank = CIMBank(rows=3 * width, cols=len(a), trace=trace_path is not None)
    bank.load_planes(0, encode_unsigned(a, width))
    bank.load_planes(width, encode_unsigned(b, width))
    labels = {k: f"A bit{k}" for k in range(width)}
    labels.update({width + k: f"B bit{k}" for k in range(width)})
    labels.update({2 * width + k: f"S bit{k}" for k in range(width)})
    print("before:")
    print(bank.mem.show(labels))
    bank.reset_counters()
    first_kernel_instr = len(bank.trace)
    kernels.add_unsigned(bank, 0, width, 2 * width, width)
    print("after:")
    print(bank.mem.show(labels))
    s = decode_unsigned(bank.mem.extract_planes(2 * width, width))
    print(f"A        = {a}\nB        = {b}\nS (CIM)  = {s}")
    print(f"carry    = {bank.units.carry}   (1 = overflow, sum wrapped mod {1 << width})")
    print(f"golden   = {[(x + y) % (1 << width) for x, y in zip(a, b)]}")
    print("kernel counters (operand loads excluded):")
    print(counters(bank))
    if trace_path:
        print("trace (kernel part):")
        for e in bank.trace[first_kernel_instr:]:
            print(f"  #{e['n']:<3} {e['op']:<14} src={e['sources']!s:<8} dst={e['dest']!s:<4} "
                  f"res={e['result']} car={e['carry']} changes={e['changes']}")
        with open(trace_path, "w") as f:
            f.write(bank.trace_json(indent=1))
        print(f"full trace written to {trace_path}")
    print()


def kernel_c():
    print("=== Kernel C: masked accumulate  acc += x where flag ===")
    w = 4
    acc, x, flag = [1, 2, 3, 4, 5, 6, 7, 8], [3, 3, 3, 3, 3, 3, 3, 3], [1, 0, 1, 0, 0, 1, 1, 0]
    bank = CIMBank(rows=2 * w + 1, cols=8)
    bank.load_planes(0, encode_unsigned(acc, w))
    bank.load_planes(w, encode_unsigned(x, w))
    bank.execute(WRITE(2 * w, flag))
    kernels.masked_accumulate(bank, 0, w, w, 2 * w)
    got = decode_unsigned(bank.mem.extract_planes(0, w))
    print(f"acc before = {acc}\nflag       = {flag}\nacc after  = {got}")
    print(f"x (kept)   = {decode_unsigned(bank.mem.extract_planes(w, w))}")
    print()


if __name__ == "__main__":
    path = sys.argv[sys.argv.index("--trace-json") + 1] if "--trace-json" in sys.argv else None
    kernel_a()
    kernel_b(4, [3, 7, 15, 9, 0, 8, 12, 5], [4, 9, 1, 6, 0, 8, 3, 10], trace_path=path)
    kernel_b(8, [200, 17, 255, 128, 99, 0, 1, 64], [55, 240, 1, 128, 100, 0, 254, 63])
    kernel_c()
