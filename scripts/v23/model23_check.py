"""V2.3 freeze: check of the technology-independent model (cim/v23/model.py) and generation of its parameter file
(cim/v23/spec.json).

1. spec.json: latency ticks (frozen schedule) and energy per energy key from the A2 per-command table
   (results/v2.3/final23.json per_command_pJ_ns, 64 x 64 [A from M], TT), with provenance.
2. model vs workload streams: every arch23 org-B (= A2) workload stream (32 workloads, the streams the PPA comparison
   priced) is translated to model commands and executed from empty memory. Checked: final memory / CAR / TAG equal
   the V2.1 functional machine, the workload result is correct, the model latency equals the A2 latency of
   results/v2.3/ppa23.json and the model energy equals the A2 energy (same table, so this checks the class mapping).
3. model vs circuit: the two SPICE-verified programs (verify23, verify23x) are translated the same way and executed
   on the model from the programs' initial memory; after every architectural command memory / CAR / TAG must equal
   macro21.golden, which the transistor-level runs matched with 0 strict failures at SS / TT / FF.
  python3 scripts/v23/model23_check.py -> cim/v23/spec.json, results/v2.3/model23_check.json
"""
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts"), REPO]
import arch23 as AR                      # noqa: E402
import macro21 as M                      # noqa: E402
import verify23 as V                     # noqa: E402
import verify23x as VX                   # noqa: E402
from cim.v21 import kernels as K         # noqa: E402
from cim.v21.machine import Machine21    # noqa: E402
from cim.v23 import model as MD          # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")


def build_spec():
    t = json.load(open(os.path.join(OUT, "final23.json")))["per_command_pJ_ns"]["A2"]
    e = lambda k: t[k][0]
    w, wm = e("WB|w"), e("WB_masked|w")
    E = {"WRITE": e("WRITE"),
         "OP_logic_dest": e("OP2_logic|s") + w, "OP_logic_dest_m": e("OP2_logic|s") + wm,
         "OP_add_dest": e("OP2_add|s") + w, "OP_add_dest_m": e("OP2_add|s") + wm,
         "OP_sub_dest": e("OP2_sub|s") + w, "OP_sub_dest_m": e("OP2_sub|s") + wm,
         "OP_logic": e("OP2_logic|s"), "OP_add": e("OP2_add|s"), "OP_sub": e("OP2_sub|s"),
         "OP_tag": e("OP2_logic|s"), "OP_cmp": e("OP2_cmpsub"),
         "READ_out": e("READ"), "READ_tag": e("READ_tag"),
         "READ_dest": e("READ|s") + w, "READ_dest_m": e("READ|s") + wm,
         "STORE_CAR": e("LOCAL_RES_CAR|s") + w, "STORE_CAR_m": e("LOCAL_RES_CAR|s") + wm,
         "LOCAL_CAR_0": e("LOCAL_CAR_0"), "LOCAL_CAR_1": e("LOCAL_CAR_1"), "LOCAL_TAG_CAR": e("LOCAL_TAG_CAR"),
         "LOCAL_TAG_0": e("LOCAL_CAR_0"), "LOCAL_TAG_1": e("LOCAL_CAR_1"),
         "RESET": 2 * e("LOCAL_CAR_0"), "NOP": 0.0}
    spec = {"doc": "V2.3 frozen macro, parameterized timing / energy (cim/v23/model.py load_spec). Latency in ticks of "
                   "the frozen schedule; tick_ps is the implementation parameter (50 ps in SG13G2, corner independent). "
                   "Energy in pJ per command for the 64 x 64 bank at TT 1.2 V 27 C [A from M]: 16 x the column rails of "
                   "the 64 x 4 transistor-level run + its row path (64-column WL load) + control / Vref of the measured "
                   "16 x 64 array. Data dependent (one measured pattern per class); schematic level, no layout.",
            "source": "results/v2.3/final23.json per_command_pJ_ns.A2 (from results/v2.3/ppa23_A2.json)",
            "not_measured_on_A2": {"OP_tag": "priced as the OP logic sense part (same circuit activity, TAG strobe "
                                             "instead of RES)",
                                   "LOCAL_TAG_0 / LOCAL_TAG_1": "priced as LOCAL_CAR_0 / LOCAL_CAR_1",
                                   "RESET": "2 x LOCAL_CAR_0 (RESET = LOCAL CAR <- 0 ; LOCAL TAG <- 0)"},
            "tick_ps": 50, "latency_ticks": dict(MD.LATENCY_TICKS),
            "energy_pJ": {k: round(v, 4) for k, v in E.items()}}
    json.dump(spec, open(MD.SPEC_PATH, "w"), indent=1)
    return spec


def translate(item):
    """one fused-stream item (macro21 / Machine21 tuples) -> model Cmd."""
    p = item[0]
    wb = item[1] if len(item) == 2 else None
    dest, mask = (wb[1], wb[2]) if wb else (None, None)
    op = p[0]
    if op == "WRITE":
        return MD.Cmd("WRITE", d=p[1], data=tuple(p[2]), mask=p[3])
    if op == "OP2":
        mode = {"cmpsub": "cmp"}.get(p[4], p[4])
        if mode == "cmp" and p[4] == "cmp":
            raise ValueError("add-polarity compare is not in the frozen ISA")
        return MD.Cmd("OP", a=p[1], b=p[2], fn=p[3], mode=mode, dest=dest, mask=mask)
    if op == "READ":
        inv = int(len(p) > 2 and p[2] == "NOT")
        if len(p) > 3 and p[3] == "tag":
            return MD.Cmd("READ", a=p[1], inv=inv, target="tag")
        return MD.Cmd("READ", a=p[1], inv=inv, target=dest if wb else "out", mask=mask)
    if op == "LOCAL":
        if p[1] == "RES":
            if not wb:
                raise ValueError("RES <- CAR without a write: not an architectural command")
            return MD.Cmd("STORE_CAR", d=dest, mask=mask)
        return MD.Cmd("LOCAL", dest=p[1], src=p[2])
    raise ValueError(f"no frozen-ISA equivalent: {item}")


def check_workloads():
    ppa = {(r["workload"], r["opt"]): r for r in json.load(open(os.path.join(OUT, "ppa23.json")))["rows"]}
    spec = MD.load_spec()
    out = []
    for name, (w, body) in AR.wl_defs(random.Random(7)).items():
        random.seed(7)
        m = Machine21(AR.ROWS, AR.COLS, AR.MODEL["B"])
        L = K.Layout21(AR.ROWS)
        L.init(m)
        n0, ok = AR.wl_defs(random.Random(7))[name][1](m, L)
        pre, body_ = AR.fuse(m.log[:n0]), AR.fuse(m.log[n0:])
        md = MD.Macro(AR.ROWS, AR.COLS)
        bad = []
        for item in pre:
            r = md.execute(translate(item))
            bad += [str(item)] if r.status != MD.OK else []
        md.log.clear()
        for item in body_:
            r = md.execute(translate(item))
            bad += [str(item)] if r.status != MD.OK else []
        same = (all(md.mem.get((r, c), 0) == m.mem[r][c] for r in range(AR.ROWS) for c in range(AR.COLS))
                and md.car == m.car and md.tag == m.tag)
        cost = md.cost(spec)
        ref = ppa[(name, "A2")]
        out.append({"workload": name, "machine_correct": ok, "model_state_equal": same, "rejected": bad,
                    "commands": len(body_), "model_ns": round(cost["ns"], 2), "ppa_ns": ref["latency_ns"],
                    "model_pJ": round(cost["energy_pJ"], 2), "ppa_pJ": ref["energy_pJ"],
                    "energy_keys_missing": cost["energy_keys_missing"]})
    return out


def check_circuit(prog, mem, label):
    cfg = V.cfg_for("i21", "tt")
    _, _, xp = M.schedule(cfg, prog)
    gold = M.golden(cfg, xp, mem)
    fused = {i for i in range(1, len(xp)) if xp[i][0] == "WB" and M_makes_res(xp[i - 1])}
    md = MD.Macro(V.R, V.C, mem=dict(mem))
    fails, i, n = [], 0, 0
    while i < len(xp):
        item = (xp[i], xp[i + 1]) if (i + 1) in fused else (xp[i],)
        j = i + len(item) - 1
        r = md.execute(translate(item))
        g = gold[j]
        n += 1
        if r.status != MD.OK:
            fails.append({"cmd": str(item), "status": r.status})
        mem_ok = all(md.mem.get(k, 0) == v for k, v in g["mem"].items())
        if not (mem_ok and md.car == g["car"] and md.tag == g["tag"]):
            fails.append({"cmd": str(item), "model": {"car": md.car, "tag": md.tag}, "gold": {k: g[k] for k in ("car", "tag")},
                          "mem_ok": mem_ok})
        if xp[i][0] == "READ" and len(item) == 1 and not (len(xp[i]) > 3 and xp[i][3] == "tag"):
            if list(r.data) != g["res"]:                   # external read data = RES after the sense command
                fails.append({"cmd": str(item), "read_data": r.data, "gold_res": g["res"]})
        i = j + 1
    return {"program": label, "architectural_commands": n, "spice_commands": len(xp), "failures": fails}


def M_makes_res(q):
    if q[0] == "OP2":
        return q[4] in ("logic", "add", "sub")
    if q[0] == "READ":
        return not (len(q) > 3 and q[3] == "tag")
    return q[0] == "LOCAL" and q[1] == "RES"


def main():
    spec = build_spec()
    wl = check_workloads()
    circ = [check_circuit(*V.program(), "verify23"), check_circuit(*VX.program(), "verify23x")]
    st = MD.self_test()
    summary = {
        "self_test": st, "self_test_pass": all(st.values()),
        "workloads": len(wl),
        "workloads_state_equal": sum(r["model_state_equal"] for r in wl),
        "workloads_correct": sum(r["machine_correct"] for r in wl),
        "workloads_rejected_cmds": sum(len(r["rejected"]) for r in wl),
        "latency_equal": sum(abs(r["model_ns"] - r["ppa_ns"]) < 0.011 for r in wl),
        "energy_equal_0p1pct": sum(abs(r["model_pJ"] - r["ppa_pJ"]) <= 1e-3 * r["ppa_pJ"] for r in wl),
        "energy_keys_missing": sorted({k for r in wl for k in r["energy_keys_missing"]}),
        "circuit_programs": {c["program"]: len(c["failures"]) for c in circ}}
    json.dump({"doc": __doc__, "summary": summary, "workloads": wl, "circuit": circ, "spec": spec},
              open(os.path.join(OUT, "model23_check.json"), "w"), indent=1, default=str)
    print(json.dumps(summary, indent=1))
    bad = [r for r in wl if abs(r["model_pJ"] - r["ppa_pJ"]) > 1e-3 * r["ppa_pJ"] or abs(r["model_ns"] - r["ppa_ns"]) >= 0.011]
    for r in bad:
        print("diff", r["workload"], r["model_ns"], r["ppa_ns"], r["model_pJ"], r["ppa_pJ"])
    for c in circ:
        for f in c["failures"][:5]:
            print(c["program"], f)


if __name__ == "__main__":
    main()
