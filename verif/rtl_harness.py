"""Python <-> SystemVerilog differential harness.

encode() turns cim.v2.isa instructions into the command-file format read by
rtl/tb/tb_cim.sv; run_rtl() builds (cached) and runs the testbench with
Verilator (2-state, with assertions) or Icarus Verilog (4-state, X-propagating,
no assertions); expected() runs the same commands on the Python golden model;
compare() checks every response (error code, READ data, RES/CAR/TAG after the
command) and the final memory.
"""
import os
import random
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from cim.v2 import isa as I                       # noqa: E402
from cim.v2.machine import Machine, to_int        # noqa: E402

RTL = os.path.join(REPO, "rtl")
BUILD = os.path.join(REPO, "build", "rtl")
SRCS = ["cim_ctrl.sv", "cim_macro_beh.sv", "cim_ctrl_sva.sv", "tb/tb_cim.sv"]

ERR = {"NONE": 0, "OPCODE": 1, "ADDR": 2, "SAME_ROW": 3, "MASKSRC": 4}


def encode(ins, cols):
    """Instr -> (op fn tsrc msrc imm a b d data mask) integers."""
    fn = I.FNCODE.get(ins.fn, 0) if ins.fn else 0
    tsrc = I.TAGSRC[ins.src] if ins.op == "TAG_SET" else 0
    msrc = I.MASKSRC[ins.mask_src]
    mask = to_int(ins.mask) if ins.mask not in (None, "TAG") else 0
    data = to_int(ins.data) if ins.data is not None else 0
    return (I.OPCODE[ins.op], fn, tsrc, msrc, ins.imm or 0, ins.a or 0, ins.b or 0, ins.d or 0,
            data, mask)


def line(f):
    return "%d %d %d %d %d %d %d %d %x %x" % f


def tools():
    return {k: shutil.which(k) is not None for k in ("verilator", "iverilog", "vvp")}


def build(rows, cols, sim="verilator", min_pre=1, min_dev=1, min_wr=1):
    tag = f"{sim}_{rows}x{cols}_{min_pre}{min_dev}{min_wr}"
    d = os.path.join(BUILD, tag)
    exe = os.path.join(d, "tb" if sim == "verilator" else "tb.vvp")
    srcs = [os.path.join(RTL, s) for s in SRCS]
    deps = srcs + [os.path.join(RTL, "cim_defs.svh")]
    if os.path.exists(exe) and os.path.getmtime(exe) > max(os.path.getmtime(s) for s in deps):
        return exe
    os.makedirs(d, exist_ok=True)
    g = [f"-GROWS={rows}", f"-GCOLS={cols}", f"-GMIN_PRE={min_pre}", f"-GMIN_DEV={min_dev}",
         f"-GMIN_WR={min_wr}"]
    if sim == "verilator":
        cmd = ["verilator", "--binary", "--timing", "--assert", "-Wno-fatal", "-Wno-lint",
               "-Wno-style", "--top-module", "tb_cim", "-I" + RTL, "-Mdir", d, "-o", "tb"] + g + srcs
    else:
        cmd = ["iverilog", "-g2012", "-DNO_SVA", "-I" + RTL, "-s", "tb_cim", "-o", exe] + \
              [f"-Ptb_cim.{x[2:]}" for x in g] + [os.path.join(RTL, s) for s in SRCS if "sva" not in s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("RTL build failed:\n" + p.stdout[-3000:] + p.stderr[-3000:])
    return exe


def run_rtl(fields, rows, cols, sim="verilator", seed=1, bp=0, timing=(2, 2, 1, 2, 1), tag="run",
            ctl=False, **mins):
    exe = build(rows, cols, sim, **mins)
    d = os.path.dirname(exe)
    cf, of = os.path.join(d, f"{tag}_cmds.txt"), os.path.join(d, f"{tag}_out.txt")
    with open(cf, "w") as f:
        f.write("\n".join(line(x) for x in fields) + "\n")
    args = [f"+cmds={cf}", f"+out={of}", f"+seed={seed}", f"+bp={bp}"] + \
        [f"+{k}={v}" for k, v in zip(("tpre", "tdev", "tsa", "twr", "tgap"), timing)]
    ctl_file = os.path.join(d, f"{tag}_ctl.txt")
    if ctl:
        args.append(f"+ctl={ctl_file}")
    cmd = [exe] + args if sim == "verilator" else ["vvp", "-n", exe] + args
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if not os.path.exists(of):
        raise RuntimeError("RTL run produced no output:\n" + p.stdout[-2000:] + p.stderr[-2000:])
    rsp, mem, summary = [], {}, {}
    with open(of) as f:
        for ln in f:
            t = ln.split()
            if not t:
                continue
            if t[0] == "R":
                rsp.append({"err": int(t[2]), "data": t[3], "res": t[4], "car": t[5], "tag": t[6],
                            "activity": int(t[7])})
            elif t[0] == "M":
                mem[int(t[1])] = t[2]
            elif t[0] == "S":
                summary = dict(kv.split("=") for kv in t[1:] if "=" in kv)
                summary["watchdog"] = "WATCHDOG" in ln
    out = {"responses": rsp, "mem": mem, "summary": summary, "stdout": p.stdout[-4000:]}
    if ctl:
        names = ("pre_en", "wl_a_en", "wl_a_addr", "wl_b_en", "wl_b_addr", "wl_wmode", "sae", "fsel",
                 "ck_res", "ck_car", "car_clr", "ck_tag", "we", "wsrc", "msrc")
        ev, done = [], []
        with open(ctl_file) as f:
            for ln in f:
                t = ln.split()
                if t[0] == "T":
                    d_ = {k: int(v) for k, v in zip(names, t[2:17])}
                    d_["wdata"], d_["wmask"] = int(t[17], 16), int(t[18], 16)
                    ev.append((int(t[1]), d_))
                elif t[0] == "C":
                    done.append((int(t[1]), int(t[2])))
        out["ctl"], out["done"] = ev, done
    return out


def hexv(v, cols):
    return format(v, "0%dx" % ((cols + 3) // 4))


def expected(program, rows, cols):
    """program: list of Instr or ('raw', fields, expected_err). Python golden responses."""
    m = Machine(rows=rows, cols=cols)
    out = []
    for p in program:
        if isinstance(p, tuple):
            bk = m.banks[0]
            out.append({"err": p[2], "data": hexv(0, cols), "res": hexv(bk.res, cols),
                        "car": hexv(bk.car, cols), "tag": hexv(bk.tag, cols), "illegal": True})
            continue
        r = m.execute(p, 0)
        bk = m.banks[0]
        data = to_int(r) if (p.op == "READ") else 0
        out.append({"err": 0, "data": hexv(data, cols), "res": hexv(bk.res, cols),
                    "car": hexv(bk.car, cols), "tag": hexv(bk.tag, cols), "illegal": False})
    mem = {r: hexv(m.banks[0].mem[r], cols) for r in range(rows)}
    return out, mem, m


def compare(program, rows, cols, sim="verilator", seed=1, bp=0, timing=(2, 2, 1, 2, 1), tag="run",
            check_mem=True, **mins):
    fields = [p[1] if isinstance(p, tuple) else encode(p, cols) for p in program]
    got = run_rtl(fields, rows, cols, sim, seed, bp, timing, tag, **mins)
    exp, emem, _ = expected(program, rows, cols)
    mism = []
    if len(got["responses"]) != len(exp):
        mism.append(f"response count {len(got['responses'])} != {len(exp)}")
    for i, (g, e) in enumerate(zip(got["responses"], exp)):
        for k in ("err", "data", "res", "car", "tag"):
            if str(g[k]).lower() != str(e[k]).lower():
                mism.append(f"#{i} {k}: rtl={g[k]} py={e[k]}")
        if e["illegal"] and g["activity"] != 0:
            mism.append(f"#{i} illegal command caused array activity ({g['activity']})")
    if check_mem:
        for r in range(rows):
            if got["mem"].get(r, "").lower() != emem[r]:
                mism.append(f"mem[{r}]: rtl={got['mem'].get(r)} py={emem[r]}")
    s = got["summary"]
    for k in ("proto_err", "sva_fails"):
        if s.get(k, "0") != "0":
            mism.append(f"{k}={s.get(k)}")
    if s.get("watchdog"):
        mism.append("watchdog")
    return {"mismatches": mism, "commands": len(program), "summary": s, "stdout": got["stdout"]}


# ---- program generators ------------------------------------------------------------------
def clear_all(rows):
    """Defined initialisation: memory power-up content is undefined (X in the RTL model)."""
    return [I.BROADCAST(r, 0) for r in range(rows)]


def random_program(rnd, rows, cols, n):
    prog = clear_all(rows)
    bits = lambda: [rnd.randint(0, 1) for _ in range(cols)]                 # noqa: E731
    mask = lambda: rnd.choice([None, "TAG", tuple(bits())])                 # noqa: E731
    two = lambda: rnd.sample(range(rows), 2)                                # noqa: E731
    for _ in range(n):
        k = rnd.randrange(13)
        if k == 0:
            prog.append(I.WRITE(rnd.randrange(rows), bits(), mask()))
        elif k == 1:
            prog.append(I.READ(rnd.randrange(rows)))
        elif k == 2:
            a, b = two()
            prog.append(I.LOGIC(rnd.choice(I.TWO_INPUT_FNS), a, b))
        elif k == 3:
            prog.append(I.LOGIC(rnd.choice(I.ONE_INPUT_FNS), rnd.randrange(rows)))
        elif k == 4:
            prog.append(I.ADD_BIT(*two()))
        elif k == 5:
            prog.append(I.CARRY_SET(rnd.randint(0, 1)))
        elif k == 6:
            prog.append(I.CARRY_GET())
        elif k == 7:
            s = rnd.choice(["ZERO", "ONE", "CARRY", "LOGIC"])
            if s == "LOGIC":
                fn = rnd.choice(I.LOGIC_FNS)
                a, b = two()
                prog.append(I.TAG_SET(fn, a, b if fn in I.TWO_INPUT_FNS else None))
            else:
                prog.append(I.TAG_SET(s))
        elif k == 8:
            prog.append(I.WRITEBACK(rnd.randrange(rows), mask()))
        elif k == 9:
            prog.append(I.MOVE(rnd.randrange(rows), rnd.randrange(rows), mask()))
        elif k == 10:
            prog.append(I.BROADCAST(rnd.randrange(rows), rnd.randint(0, 1), mask()))
        elif k == 11:
            prog.append(I.RESET() if rnd.random() < .3 else I.NOP())
        else:
            prog.append(I.ADD_BIT(*two()))
    for r in range(rows):
        prog.append(I.READ(r))
    return prog


def illegal_commands(rows, cols):
    """(raw fields, expected error) for every rejection class."""
    big = (1 << max(1, (rows - 1).bit_length())) - 1          # largest encodable row
    out = [(("raw", (12, 0, 0, 0, 0, 0, 0, 0, 0, 0), ERR["OPCODE"])),
           (("raw", (15, 0, 0, 0, 0, 0, 0, 0, 0, 0), ERR["OPCODE"])),
           (("raw", (I.OPCODE["LOGIC"], 0, 0, 0, 0, 1, 1, 0, 0, 0), ERR["SAME_ROW"])),
           (("raw", (I.OPCODE["ADD_BIT"], 0, 0, 0, 0, 2, 2, 0, 0, 0), ERR["SAME_ROW"])),
           (("raw", (I.OPCODE["TAG_SET"], 4, 0, 0, 0, 3, 3, 0, 0, 0), ERR["SAME_ROW"])),
           (("raw", (I.OPCODE["WRITE"], 0, 0, 3, 0, 0, 0, 0, 1, 1), ERR["MASKSRC"])),
           (("raw", (I.OPCODE["MOVE"], 0, 0, 3, 0, 0, 0, 1, 0, 0), ERR["MASKSRC"]))]
    if big >= rows:          # non power-of-two row count: out-of-range addresses exist
        out += [(("raw", (I.OPCODE["READ"], 0, 0, 0, 0, big, 0, 0, 0, 0), ERR["ADDR"])),
                (("raw", (I.OPCODE["LOGIC"], 0, 0, 0, 0, 0, big, 0, 0, 0), ERR["ADDR"])),
                (("raw", (I.OPCODE["WRITE"], 0, 0, 0, 0, 0, 0, big, 1, 0), ERR["ADDR"])),
                (("raw", (I.OPCODE["MOVE"], 0, 0, 0, 0, big, 0, 0, 0, 0), ERR["ADDR"])),
                (("raw", (I.OPCODE["TAG_SET"], 7, 0, 0, 0, big, 0, 0, 0, 0), ERR["ADDR"]))]
    return out


def with_illegal(rnd, prog, rows, cols, k=10):
    bad = illegal_commands(rows, cols)
    out = list(prog)
    for _ in range(k):
        out.insert(rnd.randrange(rows, len(out)), rnd.choice(bad))
    return out
