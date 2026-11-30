"""B5: control-distribution scaling on reduced circuits (pulsed register clock, e.g. ck_res).

  python3 scripts/v21/ctrl/scal21.py <variant> <corner> <vdd> <temp> [wire_r_scale wire_c_scale [size_pvt [size_wire]]]
      -> results/v2.1/ctrl/scal21_<variant>_<pvt>[_wR_C][_s<size_pvt>][_<size_wire>].json
  size_pvt  : PVT whose calibrated model sizes the gle (G1) driver (default: the simulated corner, as before;
              a physical design has ONE sizing, so cross-corner runs should pass ss_1.08_-40)
  size_wire : 'match' (default, as before: G1 sized for the scaled wire) or 'nom' (sized for the nominal wire,
              then exposed to the scaled wire: the pre-extraction design facing post-extraction parasitics)

Endpoint coverage (added): every receiver toggles on both pulses (q0 = c % 2, D = the opposite value before
pulse 1, flipped between pulses), so all N flip-flop outputs are checked after each pulse. A point is VALID
only if every flip-flop captures both pulses AND every group leaf reaches 0.9 VDD with width >= W_MIN(corner).

Receivers: N real `dff` (column_latches.spice) per tree; Q loaded by 10 fF (the measured RES net load,
char21: 9.9-10.7 fF; the clock pin is the real one, so distribution timing is exact for the modelled
wiring; clk->Q with the actual load gates is characterized in char21). One independent tree per N in one
netlist, each tree on its own rails (vg_<id> global, vl_<id> local/branch), so energy is per tree.
Wire model: the array's (0.44 Ohm/um, 0.15 fF/um, 2.4 um column pitch: trunk segments + one local segment per
group), optionally scaled for the sensitivity study. It is NOT extracted physical wiring.

Variants
  existing_g8 / existing_g16 / existing_g32 : the array's tree (global cbuf 2.4, local cbuf 2.4) at group G
  le_g16  : same topology, inverter sizes from logical effort with measured input capacitance
            (equal stage effort over the whole path, even stage count, root input = existing 6.8 fF)
  hier3_g16 : global cbuf 2.4 -> one branch cbuf 2.4 per 4 groups -> local cbuf 2.4 (N >= 64)
  gle_g16 : global chain only sized by logical effort (model21.le_global, 2 stages up to 512 columns),
            local cbuf 2.4 unchanged
  rep4_g16 : existing global cbuf 2.4 + a non-inverting repeater (cbuf 1.2/2.4) on the trunk every 4 groups
  ctrgle_g16 : G1 driver placed at the trunk centre (segmentation: two half-length trunks)
  regen_g16 : existing tree carries the trigger; each group regenerates a local pulse
            (pulse = trig AND NOT(delay(trig)), 5-inverter delay chain, NAND2 + INV + local cbuf 2.4)
"""
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402
from phaseA_extract import xings, first_after   # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(REPO, "results", "v2.1", "ctrl")
NS = (16, 32, 64, 128, 256)
CG_PER_UM = 1.89e-15        # measured (char21, SS: inv 1x 0.9 um -> 1.70 fF; TT 1.99 fF/um)
C_CK = 4.1e-15              # dff clock pin (char21: 3.0-4.3 fF)
QLOAD = 10e-15
W_MIN = {"ss": 290e-12, "tt": 190e-12, "ff": 190e-12}   # minimum clock high width at the dff pin (regpw21)
SIZE_PVT = None
SIZE_NOM = False


def chain(L, name, a, y, rail, sizes):
    """inverter chain, sizes = NMOS widths in um (PMOS = 2x); returns devices count and gate width."""
    prev = a
    for k, wn in enumerate(sizes):
        nxt = y if k == len(sizes) - 1 else f"{name}_m{k}"
        L.append(f"X{name}_{k} {prev} {nxt} {rail} 0 inv wn={wn:.3f}u wp={2 * wn:.3f}u")
        prev = nxt
    return 2 * len(sizes), sum(3 * wn for wn in sizes)


def le_sizes(n_cols, G, wr, wc):
    """Equal-effort sizing of global chain (2 stages) + local chain (2 stages); root Cin fixed at 6.8 fF.
    Returns (glob sizes, loc sizes, path effort F, stage effort f)."""
    ng = math.ceil(n_cols / G)
    seg = G * M.COL_PITCH_UM
    c_group = G * C_CK + M.WIRE_C_PER_UM * seg * wc
    c_trunk = (ng - 1) * M.WIRE_C_PER_UM * seg * wc
    cin_root = 6.8e-15
    # path: root -> (branch ng, trunk wire) -> local -> group load ; electrical effort with branching
    # choose local first-stage input c1 s.t. stage efforts are equal: iterate
    best = None
    for n_l in (2, 4):
        for n_g in (2, 4):
            n = n_l + n_g
            # F = (c_group/c1_l) * ((ng*c1_l + c_trunk)/cin_root) depends on c1_l; with equal effort f:
            # local chain: c1_l = c_group / f^n_l ; global: (ng*c1_l + c_trunk) = cin_root * f^n_g
            lo, hi = 1.0, 30.0
            for _ in range(80):
                f = (lo + hi) / 2
                c1_l = c_group / f ** n_l
                if ng * c1_l + c_trunk > cin_root * f ** n_g:
                    lo = f
                else:
                    hi = f
            d = n * (f + 0.6)
            if best is None or d < best[0]:
                best = (d, n_g, n_l, f)
    _, n_g, n_l, f = best
    c1_l = c_group / f ** n_l
    loc = [c1_l * f ** k / (3 * CG_PER_UM) * 1e0 for k in range(n_l)]
    glob = [cin_root * f ** k / (3 * CG_PER_UM) for k in range(n_g)]
    # C [F] / (3 * CG [F/um]) is already in um (an earlier version multiplied by 1e6: invalid run, discarded)
    loc_um = [max(0.15, c1_l * f ** k / (3 * CG_PER_UM)) for k in range(n_l)]
    glob_um = [max(0.15, cin_root * f ** k / (3 * CG_PER_UM)) for k in range(n_g)]
    return glob_um, loc_um, f, n_g + n_l


def tree(L, tid, src, N, G, variant, wr, wc):
    """Append one tree + N receivers; returns dict leaf nodes per group, device stats, rails."""
    vg, vl = f"vg_{tid}", f"vl_{tid}"
    L.append(f"V{vg} {vg} 0 VDDX")
    L.append(f"V{vl} {vl} 0 VDDX")
    ng = math.ceil(N / G)
    seg = G * M.COL_PITCH_UM
    R_seg, C_seg = M.WIRE_R_PER_UM * seg * wr, M.WIRE_C_PER_UM * seg * wc
    nT, W = 0, 0.0
    glob, loc = [1.2, 2.4], [1.2, 2.4]
    info = {}
    if variant.startswith("le"):
        glob, loc, f, n = le_sizes(N, G, wr, wc)
        info["le"] = {"glob_um": glob, "loc_um": loc, "stage_effort": f, "stages": n}
    elif "gle" in variant:
        # G1: GLOBAL chain only sized by logical effort as in model21.le_global() (measured C_in; even stage count),
        # local buffers unchanged (cbuf 2.4) - the variant recommended by the model, tested here
        import model21 as MD
        P = MD.load(SIZE_PVT or PVT_TAG)
        glob = [round(0.3 * k, 3) for k in (MD.le_global(P, N, G) if SIZE_NOM else MD.le_global(P, N, G, wr, wc))]
        info["gle"] = {"glob_um": glob}
    t, w = chain(L, f"G{tid}", src, f"t{tid}_0", vg, glob)
    nT += t
    W += w
    leaves = {}
    prev = f"t{tid}_0"
    branch_of = {}
    if variant.startswith("hier3") and ng >= 4:
        nb = math.ceil(ng / 4)
        # global trunk to branch points (every 4 groups), branch buffer, sub-trunk to 4 local taps
        bprev = prev
        for b in range(nb):
            # branch 0 taps the global driver output directly (an earlier version left it floating: invalid run)
            tap = bprev if b == 0 else f"t{tid}_b{b}"
            if b:
                L.append(f"RB{tid}_{b} {bprev} {tap} {R_seg * 4:.3f}")
                L.append(f"CB{tid}_{b} {tap} 0 {C_seg * 4:.4e}")
            bprev = tap
            t, w = chain(L, f"B{tid}_{b}", tap, f"s{tid}_{b}_0", vl, [1.2, 2.4])
            nT += t
            W += w
            sp = f"s{tid}_{b}_0"
            for k in range(4):
                g = 4 * b + k
                if g >= ng:
                    break
                st = f"s{tid}_{b}_{k}"
                if k:
                    L.append(f"RS{tid}_{g} {sp} {st} {R_seg:.3f}")
                    L.append(f"CS{tid}_{g} {st} 0 {C_seg:.4e}")
                sp = st
                branch_of[g] = st
    for g in range(ng):
        if g in branch_of:
            tap = branch_of[g]
        elif variant.startswith("ctr"):
            # centre feed: driver output t<id>_0 sits between groups h-1 and h (h = ng // 2); each side is a
            # half-length trunk; the first tap on each side is half a segment from the driver
            h = ng // 2
            if ng == 1:
                tap = f"t{tid}_0"
            else:
                tap = f"c{tid}_{g}"
                if g in (h, h - 1):
                    nb, r_, c_ = f"t{tid}_0", R_seg / 2, C_seg / 2
                else:
                    nb, r_, c_ = (f"c{tid}_{g + 1}" if g < h else f"c{tid}_{g - 1}"), R_seg, C_seg
                L.append(f"RT{tid}_{g} {nb} {tap} {r_:.3f}")
                L.append(f"CT{tid}_{g} {tap} 0 {c_:.4e}")
        else:
            tap = f"t{tid}_{g}"
            if g:
                if variant.startswith("rep") and g % int(variant[3:variant.index("_")]) == 0:
                    t, w = chain(L, f"R{tid}_{g}", prev, f"{prev}_r", vl, [1.2, 2.4])
                    nT += t
                    W += w
                    prev = f"{prev}_r"
                L.append(f"RT{tid}_{g} {prev} {tap} {R_seg:.3f}")
                L.append(f"CT{tid}_{g} {tap} 0 {C_seg:.4e}")
            prev = tap
        ln = f"l{tid}_{g}"
        if variant.startswith("regen"):
            # local pulse generator: p = trig AND NOT(delay(trig)); delay: 5 inverters (odd -> inverted)
            t, w = chain(L, f"PD{tid}_{g}", tap, f"pd{tid}_{g}", vl, [0.3] * 5)
            nT += t
            W += w
            L.append(f"XPN{tid}_{g} {tap} pd{tid}_{g} pn{tid}_{g} {vl} 0 nand2")
            nT += 4
            W += 2.4
            t, w = chain(L, f"PI{tid}_{g}", f"pn{tid}_{g}", f"pg{tid}_{g}", vl, [0.6])
            nT += t
            W += w
            src_l = f"pg{tid}_{g}"
        else:
            src_l = tap
        t, w = chain(L, f"L{tid}_{g}", src_l, f"{ln}_d", vl, loc)
        nT += t
        W += w
        L.append(f"RL{tid}_{g} {ln}_d {ln} {R_seg / 2:.3f}")
        L.append(f"CL{tid}_{g} {ln} 0 {C_seg:.4e}")
        leaves[g] = ln
        for c in range(g * G, min(N, (g + 1) * G)):
            L.append(f"XF{tid}_{c} d{tid}_{c % 2} {ln} q{tid}_{c} {vl}q 0 dff")
            L.append(f"CQ{tid}_{c} q{tid}_{c} 0 {QLOAD}")
    L.append(f"V{vl}q {vl}q 0 VDDX")
    L.append(f"Vd{tid}_0 d{tid}_0 0 DPAT0")
    L.append(f"Vd{tid}_1 d{tid}_1 0 DPAT1")
    info.update({"tree_transistors": nT, "tree_gate_width_um": W, "groups": ng})
    return leaves, info, (vg, vl)


def main():
    global PVT_TAG, SIZE_PVT, SIZE_NOM
    variant, corner, vdd, temp = sys.argv[1], sys.argv[2], float(sys.argv[3]), int(float(sys.argv[4]))
    PVT_TAG = {"ss": "ss_1.08_-40", "tt": "tt_1.2_27"}.get(corner, "tt_1.2_27")
    wr = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0
    wc = float(sys.argv[6]) if len(sys.argv) > 6 else 1.0
    SIZE_PVT = sys.argv[7] if len(sys.argv) > 7 else None
    SIZE_NOM = len(sys.argv) > 8 and sys.argv[8] == "nom"
    G = int(variant.split("_g")[1])
    e = 20e-12
    # trigger / pulse: existing = 0.5 ns pulses (2 pulses, data toggles between them);
    # regen = 2 ns trigger level (local generator makes the pulse)
    pw = 2.0e-9 if variant.startswith("regen") else 0.5e-9
    t1, t2 = 0.5e-9, 3.5e-9
    src = S.pwl([(0, 0), (t1, 0), (t1 + e, vdd), (t1 + e + pw, vdd), (t1 + 2 * e + pw, 0),
                 (t2, 0), (t2 + e, vdd), (t2 + e + pw, vdd), (t2 + 2 * e + pw, 0)])
    dsw = 2.2e-9
    L = [f"Vsrc src 0 {src}"]
    infos, leaves_all, rails = {}, {}, {}
    Ns = [n for n in NS if not (variant.startswith("hier3") and n < 64)]
    for N in Ns:
        lv, inf, rl = tree(L, f"n{N}", "src", N, G, variant, wr, wc)
        leaves_all[N], infos[N], rails[N] = lv, inf, rl
    body = "\n".join(L).replace("VDDX", str(vdd))
    body = body.replace("DPAT0", S.pwl([(0, vdd), (dsw, vdd), (dsw + 30e-12, 0)]))
    body = body.replace("DPAT1", S.pwl([(0, 0), (dsw, 0), (dsw + 30e-12, vdd)]))
    ics = " ".join(f"v(q{tid}_{c})={vdd * (c % 2)}" for N in Ns for tid in [f"n{N}"] for c in range(N))
    body += f"\n.ic {ics}"
    vec = ["v(src)"]
    for N in Ns:
        vec += [f"v({leaves_all[N][g]})" for g in leaves_all[N]]
        vec += [f"i(V{rails[N][0]})", f"i(V{rails[N][1]})"] + [f"v(q{'n%d' % N}_{c})" for c in range(N)]
    t0 = time.time()
    w = S.run(body, "tran 2e-12 6.5e-9", vec, tag="scal", corner=corner, temp=temp, libs=M.LIBS, save_only=True)
    rt = time.time() - t0
    t = w["time"]
    sr, sf = xings(t, w["v(src)"], vdd / 2, True), xings(t, w["v(src)"], vdd / 2, False)
    res = {"variant": variant, "pvt": [corner, vdd, temp], "wire_scale": [wr, wc], "runtime_s": rt, "N": {}}
    for N in Ns:
        rows = []
        for g, ln in leaves_all[N].items():
            v = w[f"v({ln})"]
            lr, lf = xings(t, v, vdd / 2, True), xings(t, v, vdd / 2, False)
            r = [first_after(lr, s, s + 2e-9) for s in sr]
            f = [first_after(lf, s, s + 2e-9) for s in sf]
            a, b = first_after(xings(t, v, 0.1 * vdd, True), sr[0]), first_after(xings(t, v, 0.9 * vdd, True), sr[0])
            c_, d_ = first_after(xings(t, v, 0.9 * vdd, False), sf[0]), first_after(xings(t, v, 0.1 * vdd, False), sf[0])
            rows.append({"g": g, "rise_ps": [(x - s) * 1e12 if x else None for x, s in zip(r, sr)],
                         "fall_ps": [(x - s) * 1e12 if x else None for x, s in zip(f, sf)],
                         # width = first leaf fall after the leaf rise (local regeneration ends the pulse before
                         # the source falls; an earlier version anchored the fall to the source fall)
                         "width_ps": ((first_after(lf, r[0]) - r[0]) * 1e12) if (r[0] and first_after(lf, r[0])) else None,
                         "slew_rise_ps": (b - a) * 1e12 if (a and b) else None,
                         "slew_fall_ps": (d_ - c_) * 1e12 if (c_ and d_) else None,
                         "vmax": float(v[(t > sr[0]) & (t < sr[0] + 2.5e-9)].max())})
        rise = [x["rise_ps"][0] for x in rows if x["rise_ps"][0]]
        m = (t > 0.3e-9) & (t < 3.3e-9)            # first pulse: rise + fall of the whole tree
        E = sum(-np.trapezoid(w[f"i(V{r})"][m], t[m]) * vdd for r in rails[N]) * 1e15
        ipk = max(float(-w[f"i(V{r})"][m].min()) for r in rails[N]) * 1e3
        q0 = w[f"v(qn{N}_0)"]
        capt = (np.interp(t2 + 2e-9, t, q0) < vdd / 2) and (np.interp(t1 + 1.5e-9, t, q0) > vdd / 2)
        # endpoint coverage: every flip-flop must take D on both pulses (q: c%2 -> 1-c%2 -> c%2)
        ok_ff = 0
        for c in range(N):
            q = w[f"v(qn{N}_{c})"]
            a1, a2 = np.interp(t2 - 0.05e-9, t, q), q[-1]
            ok_ff += int(((a1 > vdd / 2) == (c % 2 == 0)) and ((a2 > vdd / 2) == (c % 2 == 1)))
        wmin = W_MIN.get(corner, 190e-12) * 1e12
        ok_leaf = sum(1 for x in rows if x["vmax"] >= 0.9 * vdd and (x["width_ps"] or 0) >= wmin)
        ng_ = len(rows)
        pick = {"near": rows[0], "mid": rows[ng_ // 2], "far": rows[-1]}
        res["N"][N] = {**infos[N], "groups_rows": rows,
                       "endpoints_total": N, "endpoints_captured_both": ok_ff,
                       "leaves_total": ng_, "leaves_valid_pulse": ok_leaf, "w_min_ps": wmin,
                       "VALID": bool(ok_ff == N and ok_leaf == ng_),
                       "delay_near_mid_far_ps": [pick[k]["rise_ps"][0] for k in ("near", "mid", "far")],
                       "slew_fall_max_ps": max([x["slew_fall_ps"] or 0 for x in rows]),
                       "delay_max_ps": max(rise) if rise else None, "delay_min_ps": min(rise) if rise else None,
                       "skew_ps": (max(rise) - min(rise)) if rise else None,
                       "slew_rise_max_ps": max([x["slew_rise_ps"] or 0 for x in rows]),
                       "width_min_ps": min([x["width_ps"] or 0 for x in rows]),
                       "energy_per_pulse_fJ": E, "energy_per_lane_fJ": E / N, "peak_current_mA": ipk,
                       "captures_ok(col0, both pulses)": bool(capt)}
    os.makedirs(OUT, exist_ok=True)
    sfx = f"_w{wr:g}_{wc:g}" if (wr, wc) != (1.0, 1.0) else ""
    sfx += (f"_s{SIZE_PVT}" if SIZE_PVT else "") + ("_nom" if SIZE_NOM else "")
    json.dump(res, open(os.path.join(OUT, f"scal21_{variant}_{corner}_{vdd}_{temp}{sfx}.json"), "w"), indent=1,
              default=float)
    print(variant, corner, f"runtime {rt:.0f} s")
    for N in Ns:
        r = res["N"][N]
        fmt = lambda x, p=0: "n/a" if x is None else f"{x:.{p}f}"
        print(f"  N={N:3d} endpoints {r['endpoints_captured_both']}/{N} leaves {r['leaves_valid_pulse']}/{r['leaves_total']}"
              f" VALID {r['VALID']} | near/mid/far {[fmt(x) for x in r['delay_near_mid_far_ps']]} |"
              f" delay {fmt(r['delay_max_ps'])} (min {fmt(r['delay_min_ps'])}) skew {fmt(r['skew_ps'], 1)} slew {fmt(r['slew_rise_max_ps'])}"
              f" width {r['width_min_ps']:.0f} E {r['energy_per_pulse_fJ']:.0f} fJ ({r['energy_per_lane_fJ']:.1f}/lane)"
              f" Ipk {r['peak_current_mA']:.2f} mA  T {r['tree_transistors']} W {r['tree_gate_width_um']:.0f} um"
              f" ok {r['captures_ok(col0, both pulses)']}" + (f" LE {r['le']}" if 'le' in r else "") + (f" GLE {r['gle']}" if 'gle' in r else ""))


if __name__ == "__main__":
    main()
