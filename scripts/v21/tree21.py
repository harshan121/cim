"""V2.1 control-distribution screening (transistor-level buffers, measured per-column pin loads,
distributed RC trunk): flat versus hierarchical trees for one control net.

The net carries C columns, each a lumped capacitor equal to the MEASURED pin load of the column
unit (results/v2.1/pincap21.json, maximum of the two edges) plus the per-column wire
(2.4 um x 0.15 fF/um). Trunk and local wires as in macro21.build. Ideal input pulse (30 ps edges).
Measured at SS 1.08 V -40 C and TT: 50 % delay and 20-80 % slew at the first and the last group
(rising and falling), group skew, energy per pulse (all buffers).

This is SCREENING (lumped column loads); the selected tree is then verified in fully instantiated
macros (scale21.py).

  python3 tree21.py -> results/v2.1/tree21.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import macro21 as M                               # noqa: E402
import simlib as S                                # noqa: E402

OUT = os.path.join(M.REPO, "results", "v2.1")
PC = {r["arch"] + r["corner"]: r for r in json.load(open(os.path.join(OUT, "pincap21.json")))}


def cpin(arch, corner, pin):
    v = PC[arch + corner]["pins"][pin]
    return max(v.values()) * 1e-15


def job(C, group, lwn, gwn, cload, corner, vdd, temp):
    L = [f"Vcb vcb 0 {vdd}", "Vz z 0 0",
         f"Vin in 0 {S.pwl([(0, 0), (0.5e-9, 0), (0.5e-9 + 30e-12, vdd), (2.5e-9, vdd), (2.5e-9 + 30e-12, 0)])}"]
    pitch = M.COL_PITCH_UM
    cw = M.WIRE_C_PER_UM * pitch
    if not group:
        L.append(f"XG in n0 vcb 0 cbuf wn={gwn}u wp={2 * gwn}u")
        prev = "n0"
        for c in range(C):                         # distributed: one segment per column
            L += [f"R{c} {prev} c{c} {M.WIRE_R_PER_UM * pitch:.3f}", f"C{c} c{c} 0 {cload + cw:.4e}"]
            prev = f"c{c}"
        probes = ["c0", f"c{C - 1}"]
    else:
        ng = (C + group - 1) // group
        L.append(f"XG in t0 vcb 0 cbuf wn={gwn}u wp={2 * gwn}u")
        seg = group * pitch
        prev = "t0"
        probes = []
        for g in range(ng):
            tap = f"t{g}"
            if g:
                L += [f"RT{g} {prev} {tap} {M.WIRE_R_PER_UM * seg:.3f}", f"CT{g} {tap} 0 {M.WIRE_C_PER_UM * seg:.4e}"]
            prev = tap
            L.append(f"XL{g} {tap} l{g} vcb 0 cbuf wn={lwn}u wp={2 * lwn}u")
            lp = f"l{g}"
            n = min(group, C - g * group)
            for c in range(n):
                L += [f"RL{g}_{c} {lp} l{g}_{c} {M.WIRE_R_PER_UM * pitch:.3f}", f"CL{g}_{c} l{g}_{c} 0 {cload + cw:.4e}"]
                lp = f"l{g}_{c}"
            probes.append(lp)                        # far end of each local net
        probes = [probes[0], probes[-1]]
    vec = ["v(in)", "i(Vcb)"] + [f"v({p})" for p in probes]
    return (dict(body="\n".join(L), analysis="tran 2p 4.5n", vectors=vec, tag="tree", corner=corner, temp=temp,
                 libs=M.LIBS), {"C": C, "group": group, "lwn": lwn, "gwn": gwn, "cload_fF": cload * 1e15, "corner": corner,
                                "vdd": vdd, "temp": temp, "probes": probes})


def reduce(w, info):
    t, vdd = w["time"], info["vdd"]
    out = dict(info)
    tin_r = S.cross(t, w["v(in)"], vdd / 2, True)
    tin_f = S.cross(t, w["v(in)"], vdd / 2, False, after=1e-9)
    for name, p in zip(("first", "last"), info["probes"]):
        x = w[f"v({p})"]
        tr, tf = S.cross(t, x, vdd / 2, True), S.cross(t, x, vdd / 2, False, after=1e-9)
        a, b = S.cross(t, x, 0.2 * vdd, True), S.cross(t, x, 0.8 * vdd, True)
        c, d = S.cross(t, x, 0.8 * vdd, False, after=1e-9), S.cross(t, x, 0.2 * vdd, False, after=1e-9)
        out[f"{name}_delay_rise_ps"] = (tr - tin_r) * 1e12 if tr else None
        out[f"{name}_delay_fall_ps"] = (tf - tin_f) * 1e12 if tf else None
        out[f"{name}_slew_rise_ps"] = (b - a) * 1e12 if a and b else None
        out[f"{name}_slew_fall_ps"] = (d - c) * 1e12 if c and d else None
        out[f"{name}_peak_V"] = float(x.max())
    if out["first_delay_rise_ps"] and out["last_delay_rise_ps"]:
        out["skew_rise_ps"] = out["last_delay_rise_ps"] - out["first_delay_rise_ps"]
    out["energy_per_pulse_fJ"] = S.energy(t, w["i(Vcb)"], vdd, 0, t[-1]) * 1e15
    return out


def main():
    from common import run_eval
    pts = []
    for corner, vdd, temp in (("ss", 1.08, -40), ("tt", 1.2, 27)):
        for pin, arch in (("sae1", "i21fb"), ("ck_res", "i21fb")):
            cl = cpin(arch, corner, pin)
            for C in (16, 32, 64):
                pts.append(job(C, 0, 0, 0.6, cl, corner, vdd, temp))          # validated flat cbuf
                pts.append(job(C, 0, 0, 2.4, cl, corner, vdd, temp))          # flat, 4x driver
                for G in (8, 16):
                    for lwn in (0.6, 1.2, 2.4):
                        pts.append(job(C, G, lwn, 2.4, cl, corner, vdd, temp))
    for j, info in pts:
        pass
    res = run_eval([j for j, _ in pts], lambda i, w: dict(reduce(w, pts[i][1]), net=None), chunk=12)
    k = 0
    for corner, vdd, temp in (("ss", 1.08, -40), ("tt", 1.2, 27)):
        for pin, arch in (("sae1", "i21fb"), ("ck_res", "i21fb")):
            for C in (16, 32, 64):
                for _ in range(2 + 6):
                    res[k]["net"] = pin
                    k += 1
    json.dump(res, open(os.path.join(OUT, "tree21.json"), "w"), indent=1)
    for r in res:
        if r["corner"] == "ss":
            print(f"{r['net']:7s} C={r['C']:3d} G={r['group']:2d} lwn={r['lwn']} gwn={r['gwn']} "
                  f"delay {r['last_delay_rise_ps'] and round(r['last_delay_rise_ps'])} slew {r['last_slew_rise_ps'] and round(r['last_slew_rise_ps'])} "
                  f"skew {r.get('skew_rise_ps') and round(r['skew_rise_ps'])} peak {r['last_peak_V']:.2f} E {r['energy_per_pulse_fJ']:.0f} fJ")


if __name__ == "__main__":
    main()
