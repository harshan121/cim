"""Component-level energy split of architectures I (selected) and A (transistor-level measured,
deterministic, no Monte Carlo).

The validated macro (arraygen.build) is generated unchanged; only supply NETS are renamed so
that each block has its own ideal VDD source (spice/audit/column_unit_audit.spice holds exact
copies of the column units with split supply pins). Electrically identical: every supply is an
ideal source at VDD. The run checks this by comparing the summed energy with the validated
results and by functional comparison with the golden model.

Rails after the split:
  Vdd    bitcells only                 Vpre   bitline precharge / equalize
  Vdds   sense amplifiers (incl. output inverters)
  Vconv  operand conversion (I only)   Vfa    full adder        Vfs  function select
  Vlat   RES / CAR / TAG flip-flops    Vwc    write control (data / enable mux)
  Vddw   bitline write drivers         Vwl    wordline level (I: = VDD; A: 0.75 VDD)
  Vddwl  wordline driver pre-stages + write-level PMOS
  Vcbuf  control-line buffers (pchb, sae, strobes, selects, we, pair/both, aen/ben)
  Vdec   address predecoders           Vrow   row gates (and the I aen&both gate)
  Vref   reference pin (incl. distribution decaps)
Idle tail: the transient is extended 5 ns after the last command; the mean power over its last
4 ns is the standby (leakage) power of each rail.

  python3 energy_split.py -> results/v2/audit/energy_split.json
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from common import S, RESULTS, run_eval          # noqa: E402
import arraygen as G                              # noqa: E402
import macro_tb as M                              # noqa: E402
import char_v2 as C                               # noqa: E402
import array_tests as AT                          # noqa: E402

OUT = os.path.join(RESULTS, "audit")
NEW = ["Vpre", "Vconv", "Vfa", "Vfs", "Vlat", "Vwc", "Vcbuf", "Vdec", "Vrow"]
RAILS = G.RAILS + NEW
IDLE = 5e-9


def opts(arch, c="tt", v=1.2, t=27):
    if arch == "I":
        return G.Opts(corner=c, vdd=v, temp=t, vwl=v, vref=round(0.70 * v, 4), t_dev=26, t_sa=28,
                      wl_wp=3.0, wl_wn=1.5, split_wl=True, col_variant="r")
    return G.Opts(corner=c, vdd=v, temp=t, vwl=round(0.75 * v, 4), vref=round(0.70 * v, 4), t_dev=40,
                  wl_wp=3.0, wl_wn=1.5)


def instrument(job, o):
    L = []
    for ln in job["body"].split("\n"):
        if ln.startswith("XU"):
            ln = re.sub(r"vddw 0 (column_unit_v2r?)\b", r"vddw 0 vpre vconv vfa vfs vlat vwc \1_audit", ln)
        elif ln.startswith("XB_"):
            ln = ln.replace(" vddc 0 ", " vcbuf 0 ")
        elif ln.startswith("XPD"):
            ln = re.sub(r" vddc 0 (pdec\d)", r" vdec 0 \1", ln)
        elif ln.startswith(("XRS", "XRR", "XAB")):
            ln = ln.replace(" vddc 0 ", " vrow 0 ")
        L.append(ln)
    L = [f"{r} {r.lower()} 0 {o.vdd}" for r in NEW] + L
    body = "\n".join(L)
    assert "_audit" in body
    t_end = float(job["analysis"].split()[-1]) + IDLE
    j = dict(job)
    j["body"] = body
    j["analysis"] = f"tran 10e-12 {t_end}"
    j["libs"] = list(job["libs"]) + ["audit/column_unit_audit.spice"]
    j["vectors"] = list(job["vectors"]) + [f"i({r})" for r in NEW]
    j["tag"] = "esplit"
    return j


def reduce(w, info, meta):
    o = info["o"]
    t = w["time"]
    volt = {"Vwl": o.vwl, "Vref": o.vref}
    ev = M.evaluate(w, info, with_metrics=False)
    cmds = []
    for i, cw in enumerate(M.command_windows(info)):
        t0, t1 = cw["start"] * o.tick, (cw["end"] + 1) * o.tick
        e = {r: S.energy(t, w[f"i({r})"], volt.get(r, o.vdd), t0, t1) * 1e15 for r in RAILS}
        e["total"] = sum(e.values())
        ins = info["program"][i]
        cmds.append({"i": i, "instr": ins.text(), "op": ins.op, "rows": cw["rows"], "time_ns": (t1 - t0) * 1e9,
                     "energy_fJ": e})
    te = t[-1]
    idle = {r: S.energy(t, w[f"i({r})"], volt.get(r, o.vdd), te - 4e-9, te) / 4e-9 * 1e6 for r in RAILS}  # uW
    tot = {r: S.energy(t, w[f"i({r})"], volt.get(r, o.vdd), 0, te - IDLE) * 1e15 for r in RAILS}
    return {**meta, "corner": o.corner, "vdd": o.vdd, "temp": o.temp, "mismatches": len(ev["mismatches"]),
            "commands": cmds, "idle_power_uW": idle, "program_energy_fJ": tot}


def main():
    pts = []
    for arch in ("I", "A"):
        for pname in ("char", "primitives", "kernel"):
            o = opts(arch)
            if pname == "char":
                j, info = C.point_job(o, pattern="q0", tag="esplit")
            else:
                prog = AT.primitives(16, 4) if pname == "primitives" else AT.kernel_program(16, 4)
                j, info = M.job(prog, 16, 4, o, tag="esplit")
            pts.append((instrument(j, o), info, {"arch": arch, "program": pname}))
        o = opts(arch, "ff", 1.32, 125)
        j, info = C.point_job(o, pattern="q0", tag="esplit")
        pts.append((instrument(j, o), info, {"arch": arch, "program": "char"}))
    if len(sys.argv) > 1 and sys.argv[1] == "smoke":
        pts = pts[:1]
    res = run_eval([p[0] for p in pts], lambda i, w: reduce(w, pts[i][1], pts[i][2]), chunk=3,
                   partial=os.path.join(OUT, "partial_energy_split.json"))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "energy_split.json" if len(pts) > 1 else "energy_split_smoke.json"), "w") as f:
        json.dump(res, f, indent=1, default=float)
    for r in res:
        print(r["arch"], r["program"], r["corner"], "mism", r["mismatches"],
              {k: round(v) for k, v in r["program_energy_fJ"].items()})


if __name__ == "__main__":
    main()
