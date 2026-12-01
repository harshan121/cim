"""V2.2 reduced-circuit sensing testbench: ONE real column (I+ col_i21fb or B2 col_conv21) on an N-row bitline pair,
with physically informed line coupling, neighbouring aggressor lines, the shared Vref chain (I+), and SA input
offset injection. Used by experiments E1 (coupling), E2 (reference), E3 (real B2 column).

  import col22; job, info = col22.job(Case(...)); res = col22.reduce(S.run(**job), info)

Nothing in the architecture is modified. The column subcircuits are copied VERBATIM from spice/v21/column_v21.spice
at run time; the only fixture change is a series voltage source at each SA input (inp_eff = line - vos), which
injects an input-referred offset without loading the line (gate input). vos = 0 reproduces the original column.

Circuit (per case):
  * cells: N explicit sram6t_split (I+) or sram6t (B2), PD 0.30 / PU 0.15 / AX 0.15 um (unchanged sizing)
  * bitlines: distributed, per row R = 0.53 ohm and capacitance per row:
      coupling "none":  0.18 fF to ground                       (the existing schematic model)
      other cases:      Cg to ground + Cc_in (BL <-> BLB) + Cc_out (BL <-> left aggressor line LA,
                        BLB <-> right aggressor line RA) from the E1 extraction (bitline structures, FasterCap)
  * aggressor lines LA / RA: same per-row C as the victim, own precharge; modes:
      quiet  : precharged, no discharge
      cell   : discharged by a cell-equivalent stack (access 0.15/0.13 in series with pull-down 0.30/0.13)
               gated by the victim's wordline node (same row, same timing: a neighbouring column reading a 0)
      fall@t : discharged by a 1.0 um NMOS (write-driver strength) whose gate rises at t (ns after WL input)
      rise@t : line pre-discharged to 0 V, pulled up by a 2.0 um PMOS at t (opposite-direction aggressor)
  * wordline(s): wldrv2 (V2.1 default wp 3.0 / wn 1.5 um) driving a 64-column distributed WL (parasitics.json);
      the victim column is at the FAR end. Gate load per column: I+ 1 access gate per WL, B2 2 gates.
  * unselected cells: worst-case background (they leak the expected-high line(s)), as in the V2 row study
  * Vref (I+ only): external source -> 200 ohm pin -> 64 chained vref_tap (20 ohm + 2x2 um NMOS decap), as built
      by macro21; the real column sits at the far tap; the 63 other columns' SA pairs are lumped into 8 groups
      (one StrongARM pair with m = 8 (7) times the device widths at taps 8, 16, ..., 56, 63; inputs on precharged
      m x 10 fF lines) that fire with the same SAE, so the shared-node kickback of 128 SAs is present
      (validated against the explicit 126-SA chain: see the report)
  * control: ideal PWL (20 ps edges): precharge released at 0.6 ns, WL driver input at 0.7 ns (t = 0 of all
      reported times), SAE at 0.7 ns + window, WL off at SAE (as macro21), SAE held for 1.0 ns
  * column logic inputs tied to a benign static state (no clocks); write path disabled (web = 1)
Measurements: line / Vref / SA-input waveforms, pre-sense SA input at SAE, dynamic input minimum during
regeneration, SA resolution time, decision correctness at SAE + 0.9 ns (both outputs resolved, complementary,
correct), kickback, accessed-cell disturbance, rail energies.
"""
import os
import re
import sys
from dataclasses import dataclass, field

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts"), os.path.join(REPO, "scripts", "v2")]
import simlib as S            # noqa: E402

PAR_SEG = {"bl_r": 0.53, "bl_c": 0.18e-15, "wl_r": 1.3, "wl_c": 0.36e-15, "wl_gate": 0.39e-15}
LIBS = ["cells/sram_6t.spice", "periphery/precharge.spice", "periphery/sense_amp.spice",
        "periphery/vref_dist.spice", "compute/boolean_logic.spice", "compute/full_adder.spice",
        "compute/column_latches.spice", "v21/datapath_v21.spice"]
T_PRE, T_EN = 0.6e-9, 0.7e-9
CORNERS = {"ss": (1.08, -40), "tt": (1.2, 27), "ff": (1.32, 125)}
# per-row coupling sets (fF): filled from results/v2.2/e1_blcap.json by load_coupling(); "none" = schematic model
COUPLING = {"none": {"cg": 0.18, "cc_in": 0.0, "cc_out": 0.0}}
# development windows as BUILT, measured in the stored full arrays: WL-driver output 50 % -> SAE 50 %
# (I+ 16 x 64 SS / TT scale runs and the FF contract run; B2 16 x 64 SS / TT scale runs and the FF 1.32 V 125 C screen)
WINDOW = {"iplus": {"ss": 1.03, "tt": 1.14, "ff": 1.19}, "b2": {"ss": 0.45, "tt": 0.55, "ff": 0.515}}
_WD = {}


def wd_delay(arch, corner):
    """WL-driver input -> output 50 % delay (s) with the 64-column load, measured once per (arch, corner)."""
    k = (arch, corner)
    if k in _WD:
        return _WD[k]
    vdd, temp = CORNERS[corner]
    gate = PAR_SEG["wl_gate"] / 2 if arch == "iplus" else PAR_SEG["wl_gate"]
    L = [f"Vwl vwldrv 0 {vdd}", f"Vin in 0 PWL(0 0 {T_EN} 0 {T_EN + 20e-12} {vdd})",
         "XWD in wd vwldrv 0 wldrv2 wp=3.0u wn=1.5u"]
    prev = "wd"
    for i in range(8):
        a_ = 63 / 8
        L += [f"RW{i} {prev} ws{i} {PAR_SEG['wl_r'] * a_}", f"CW{i} ws{i} 0 {a_ * (PAR_SEG['wl_c'] + gate)}"]
        prev = f"ws{i}"
    L += [f"RWL {prev} wlf {PAR_SEG['wl_r']}", "Cg wlf 0 1f"]
    w = S.run("\n".join(L), f"tran 2p {T_EN + 1e-9}", ["v(wd)"], tag="c22wd", corner=corner, temp=temp, libs=LIBS)
    _WD[k] = S.cross(w["time"], w["v(wd)"], vdd / 2, True, after=T_EN) - T_EN
    return _WD[k]


def load_coupling(path=os.path.join(REPO, "results", "v2.2", "e1_blcap.json")):
    import json
    if os.path.exists(path):
        for k, v in json.load(open(path))["per_row_fF"].items():
            COUPLING[k] = v
    return COUPLING


def _fixture_columns():
    """Copy col_i21fb / col_conv21 verbatim and add series offset sources at the SA inputs."""
    txt = open(os.path.join(REPO, "spice", "v21", "column_v21.spice")).read()
    out = []
    for name in ("wpath21", "col_i21fb", "col_conv21"):
        m = re.search(rf"^\.subckt {name}\b.*?^\.ends {name}\s*$", txt, re.S | re.M)
        out.append(m.group(0))
    s = "\n".join(out)
    s = s.replace(".subckt col_i21fb", ".subckt col_i21fb_os").replace(".ends col_i21fb", ".ends col_i21fb_os")
    s = s.replace(".subckt col_conv21", ".subckt col_conv21_os").replace(".ends col_conv21", ".ends col_conv21_os")
    # first line of each fixture subckt gets the offset parameters
    s = re.sub(r"(\.subckt col_i21fb_os [^\n]*(?:\n\+[^\n]*)*)", r"\1 vos1=0 vos2=0", s, count=1)
    s = re.sub(r"(\.subckt col_conv21_os [^\n]*(?:\n\+[^\n]*)*)", r"\1 vos=0", s, count=1)
    s = s.replace("XSA1 bl  vref sae1 sa1o sa1n vsa vss sense_amp",
                  "VOS1 bl bl_s1 {vos1}\nXSA1 bl_s1 vref sae1 sa1o sa1n vsa vss sense_amp")
    s = s.replace("XSA2 blb vref sae2 sa2o sa2n vsa vss sense_amp",
                  "VOS2 blb blb_s2 {vos2}\nXSA2 blb_s2 vref sae2 sa2o sa2n vsa vss sense_amp")
    s = s.replace("XSA bl blb sae do dn vsa vss sense_amp",
                  "VOS bl bl_s {vos}\nXSA bl_s blb sae do dn vsa vss sense_amp")
    assert s.count("VOS1") == 1 and s.count("VOS2") == 1 and s.count("VOS bl") == 1, "fixture substitution failed"
    return s


FIXTURE = _fixture_columns()


@dataclass
class Case:
    arch: str = "iplus"            # iplus | b2
    n: int = 16
    corner: str = "ss"
    window_ns: float = 1.03        # WL-driver OUTPUT 50 % -> SAE 50 % (the full-array definition, see WINDOW)
    a: int = 0                     # I+: q(ra) read on BL ; B2: the stored value read
    b: int = 0                     # I+: q(rb) read on BLB (BLB = not b)
    ra: int = -1                   # -1 = far end (N-1)
    rb: int = -2                   # -2 = N-2 (I+ only)
    coupling: str = "none"
    agg_l: str = "quiet"           # quiet | cell | fall@<ns> | rise@<ns>
    agg_r: str = "quiet"
    vref_ratio: float = 0.70
    vos: float = 0.0               # adverse input-referred offset magnitude (V), applied with the adverse sign
    sa_fire: bool = True
    t_after_ns: float = 1.0
    tag: str = "c22"
    extra: dict = field(default_factory=dict)


def _expect(c):
    """expected SA decisions: I+ (sa1: BL > Vref, sa2: BLB > Vref); B2 (BL > BLB)."""
    if c.arch == "iplus":
        return {"sa1": c.a == 1, "sa2": c.b == 0}
    return {"sa": c.a == 1}


def job(c: Case):
    vdd, temp = CORNERS[c.corner]
    n = c.n
    ra = n - 1 if c.ra == -1 else c.ra
    rb = (n - 2 if c.rb == -2 else c.rb) if c.arch == "iplus" else ra
    cp = COUPLING[c.coupling]
    t_sae = T_EN + wd_delay(c.arch, c.corner) + c.window_ns * 1e-9 - 10e-12   # SAE 50 % at the window end
    t_end = t_sae + c.t_after_ns * 1e-9
    e = 20e-12
    L = [f"Vdd vdd 0 {vdd}", f"Vcell vcell 0 {vdd}", f"Vpre vpre 0 {vdd}", f"Vsa vsa 0 {vdd}",
         f"Vwl vwldrv 0 {vdd}", f"Vlog vlog 0 {vdd}", "Vz z 0 0", f"Vone one 0 {vdd}",
         f"Vpchb pchb 0 PWL(0 0 {T_PRE} 0 {T_PRE + e} {vdd})"]
    sae_pwl = f"PWL(0 0 {t_sae} 0 {t_sae + e} {vdd if c.sa_fire else 0} {t_end} {vdd if c.sa_fire else 0})"
    L.append(f"Vsae sae 0 {sae_pwl}")
    # --- wordlines (driver input pulse T_EN .. t_sae) with a 64-column distributed load, victim at the far end
    if c.arch == "iplus":
        active = [("l", ra), ("r", rb)] if ra != rb else [("l", ra), ("r", ra)]
        gate = PAR_SEG["wl_gate"] / 2
    else:
        active = [("w", ra)]
        gate = PAR_SEG["wl_gate"]
    wlnode = {}
    for side, r in active:
        nm = f"{side}{r}"
        L.append(f"Vin{nm} in{nm} 0 PWL(0 0 {T_EN} 0 {T_EN + e} {vdd} {t_sae} {vdd} {t_sae + e} 0)")
        L.append(f"XWD{nm} in{nm} wd{nm} vwldrv 0 wldrv2 wp=3.0u wn=1.5u")
        prev = f"wd{nm}"
        nv = 63
        for k in range(8):
            a_ = nv / 8
            L += [f"RW{nm}_{k} {prev} ws{nm}_{k} {PAR_SEG['wl_r'] * a_}",
                  f"CW{nm}_{k} ws{nm}_{k} 0 {a_ * (PAR_SEG['wl_c'] + gate)}"]
            prev = f"ws{nm}_{k}"
        L.append(f"RWL{nm} {prev} wl{nm} {PAR_SEG['wl_r']}")
        wlnode[(side, r)] = f"wl{nm}"
    # --- bitlines and aggressor lines, distributed, with per-row coupling
    lines = ["bl", "blb", "la", "ra"]
    for ln in lines:
        prev = ln
        for r in range(n):
            L.append(f"R{ln}{r} {prev} {ln}_{r} {PAR_SEG['bl_r']}")
            L.append(f"C{ln}{r} {ln}_{r} 0 {cp['cg'] * 1e-15}")
            prev = f"{ln}_{r}"
    for r in range(n):
        if cp["cc_in"]:
            L.append(f"CCI{r} bl_{r} blb_{r} {cp['cc_in'] * 1e-15}")
        if cp["cc_out"]:
            L.append(f"CCL{r} bl_{r} la_{r} {cp['cc_out'] * 1e-15}")
            L.append(f"CCR{r} blb_{r} ra_{r} {cp['cc_out'] * 1e-15}")
    ic = []
    # aggressors
    for ln, mode in (("la", c.agg_l), ("ra", c.agg_r)):
        L.append(f"XPA{ln} {ln} {ln}x pchb vpre precharge")
        L.append(f"C{ln}x {ln}x 0 1f")
        L.append(f"R{ln}x {ln}x 0 1G")                # DC path for the unused precharge terminal
        start = vdd
        if mode == "cell":
            wl = list(wlnode.values())[0]
            L += [f"XAX{ln} {ln}_{n - 1} {wl} {ln}m 0 sg13_lv_nmos w=0.15u l=0.13u",
                  f"XPD{ln} {ln}m one 0 0 sg13_lv_nmos w=0.30u l=0.13u"]
        elif mode.startswith("fall@"):
            ta = T_EN + float(mode[5:]) * 1e-9
            L += [f"Vg{ln} g{ln} 0 PWL(0 0 {ta} 0 {ta + e} {vdd})",
                  f"XFD{ln} {ln} g{ln} 0 0 sg13_lv_nmos w=1.0u l=0.13u"]
        elif mode.startswith("rise@"):
            ta = T_EN + float(mode[5:]) * 1e-9
            start = 0.0
            # aggressor is held low (its precharge is replaced by a hold-low device until ta), then pulled up
            L[-2] = f"* {ln}: no precharge (pre-discharged rise aggressor)"
            L += [f"Vg{ln} g{ln} 0 PWL(0 {vdd} {ta} {vdd} {ta + e} 0)",
                  f"XRU{ln} {ln} g{ln} vpre vpre sg13_lv_pmos w=2.0u l=0.13u",
                  f"Vh{ln} h{ln} 0 PWL(0 {vdd} {ta} {vdd} {ta + e} 0)",
                  f"XRH{ln} {ln} h{ln} 0 0 sg13_lv_nmos w=1.0u l=0.13u"]
        ic += [f"v({ln})={start}"] + [f"v({ln}_{r})={start}" for r in range(n)]
    # cells
    cell = "wpd=0.30u wpu=0.15u wax=0.15u l=0.13u"
    hi_lines = [ln for ln, hi in (("bl", c.a == 1), ("blb", (c.b == 0) if c.arch == "iplus" else (c.a == 0))) if hi]
    for r in range(n):
        if c.arch == "iplus":
            wll = wlnode.get(("l", r), "0")
            wlr = wlnode.get(("r", r), "0")
            L.append(f"XC{r} bl_{r} blb_{r} {wll} {wlr} q{r} qb{r} vcell 0 sram6t_split {cell}")
        else:
            w = wlnode.get(("w", r), "0")
            L.append(f"XC{r} bl_{r} blb_{r} {w} q{r} qb{r} vcell 0 sram6t {cell}")
        if r == ra:
            v = c.a
        elif c.arch == "iplus" and r == rb:
            v = c.b
        else:
            # worst-case background: leak the expected-high line(s); q = 0 leaks BL, q = 1 leaks BLB
            if hi_lines == ["bl", "blb"]:
                v = r % 2
            elif hi_lines == ["bl"]:
                v = 0
            elif hi_lines == ["blb"]:
                v = 1
            else:
                v = r % 2
        ic += [f"v(q{r})={vdd * v}", f"v(qb{r})={vdd * (1 - v)}"]
    # column under test
    sgn = lambda exp: (1 if exp else -1) * c.vos
    ex = _expect(c)
    if c.arch == "iplus":
        L.append("XU bl blb pchb sae sae vref_c z z z z z z z one z z one "
                 "z z z z z z z one z one one f r res car tag wen "
                 "vpre vsa vlog vlog vlog vlog vlog vlog vdd 0 "
                 f"col_i21fb_os vos1={sgn(ex['sa1'])} vos2={sgn(ex['sa2'])}")
        # Vref chain: source -> 200 ohm -> 64 taps; real column at the last tap; 63 dummy SA pairs
        L.append(f"Vref vref_src 0 {round(c.vref_ratio * vdd, 4)}")
        L.append(f"Vsad vsad 0 {vdd}")
        L.append("Rvpin vref_src vt0 200")
        for k in range(64):
            L.append(f"XVT{k} vt{k} vt{k + 1} 0 vref_tap rseg=20")
            # 63 dummy columns lumped into 8 groups (taps 8, 16, ..., 56: 8 columns each; tap 63: 7 columns);
            # each group = ONE StrongARM pair with m-times device widths (kicked charge scales with width)
            m = 8 if (k + 1) % 8 == 0 and k + 1 <= 56 else (7 if k + 1 == 63 else 0)
            if m:
                sz = f"win={1.0 * m}u wl={0.5 * m}u wr={0.3 * m}u"
                L += [f"XDA{k} dl{k} vt{k + 1} sae da{k}o da{k}n vsad 0 sense_amp {sz}",
                      f"XDB{k} dlb{k} vt{k + 1} sae db{k}o db{k}n vsad 0 sense_amp {sz}",
                      f"Cdl{k} dl{k} 0 {10 * m}f", f"Cdlb{k} dlb{k} 0 {10 * m}f"]
                ic += [f"v(dl{k})={vdd}", f"v(dlb{k})={round(0.0, 3)}"]
        L.append("Rvc vt64 vref_c 0.001")
    else:
        L.append("XU bl blb pchb sae z z z z z z z one z z one z "
                 "z z z z z z z one z one one f r res car tag wen "
                 "vpre vsa vlog vlog vlog vlog vlog vlog vdd 0 "
                 f"col_conv21_os vos={sgn(ex['sa'])}")
    ic += [f"v(bl)={vdd}", f"v(blb)={vdd}"] + [f"v(bl_{r})={vdd}" for r in range(n)] + \
          [f"v(blb_{r})={vdd}" for r in range(n)]
    L.append(".ic " + " ".join(ic))
    L.append(FIXTURE)
    vec = ["v(bl)", "v(blb)", "v(la)", "v(ra)", "v(sae)", f"v(q{ra})", f"v(qb{ra})",
           "i(Vpre)", "i(Vsa)", "i(Vcell)", "i(Vwl)"] + [f"v({w})" for w in wlnode.values()]
    if c.arch == "iplus":
        vec += ["v(vref_c)", "v(xu.sa1o)", "v(xu.sa1n)", "v(xu.sa2o)", "v(xu.sa2n)", f"v(q{rb})", f"v(qb{rb})",
                "i(Vref)"]
    else:
        vec += ["v(xu.do)", "v(xu.dn)"]
    j = dict(body="\n".join(L), analysis=f"tran 10p {t_end}", vectors=vec, tag=c.tag, corner=c.corner,
             temp=temp, libs=LIBS)
    return j, {"case": c, "vdd": vdd, "ra": ra, "rb": rb, "t_sae": t_sae, "t_end": t_end, "expect": ex}


def reduce(w, info, keep_wave=False):
    c, vdd, ts = info["case"], info["vdd"], info["t_sae"]
    t = w["time"]
    ex = info["expect"]
    out = {"arch": c.arch, "n": c.n, "corner": c.corner, "window_ns": c.window_ns, "a": c.a, "b": c.b,
           "coupling": c.coupling, "agg_l": c.agg_l, "agg_r": c.agg_r, "vref_ratio": c.vref_ratio, "vos": c.vos}
    at = lambda k, x: float(np.interp(x, t, w[k]))
    t_sae50 = S.cross(t, w["v(sae)"], vdd / 2, True, after=ts - 0.1e-9) or ts
    tcap = info["t_end"] - 0.1e-9                      # decision checked 0.9 ns after SAE
    if c.arch == "iplus":
        pairs = {"sa1": ("v(bl)", "v(vref_c)", "v(xu.sa1o)", "v(xu.sa1n)"),
                 "sa2": ("v(blb)", "v(vref_c)", "v(xu.sa2o)", "v(xu.sa2n)")}
    else:
        pairs = {"sa": ("v(bl)", "v(blb)", "v(xu.do)", "v(xu.dn)")}
    ok_all = True
    for k, (p, m, o, nn) in pairs.items():
        sgn = 1.0 if ex[k] else -1.0
        d = sgn * (w[p] - w[m])                                  # signed SA input (correct-sign positive)
        pre = float(np.interp(t_sae50, t, d))
        win = (t >= t_sae50) & (t <= t_sae50 + 0.3e-9)
        od = sgn * (w[o] - w[nn])
        t_res = None
        idx = np.nonzero((t >= t_sae50) & (np.abs(w[o] - w[nn]) > vdd / 2))[0]
        if len(idx):
            t_res = float(t[idx[0]])
        win_r = (t >= t_sae50) & (t <= (t_res if t_res else t_sae50 + 0.3e-9))
        dyn = float(d[win_r].min()) if win_r.any() else pre
        ok = bool(at(o, tcap) > 0.8 * vdd and at(nn, tcap) < 0.2 * vdd) if ex[k] else \
            bool(at(nn, tcap) > 0.8 * vdd and at(o, tcap) < 0.2 * vdd)
        ok_all &= ok
        out[k] = {"pre_sense_V": pre - sgn * 0 - (c.vos if False else 0), "dyn_min_V": dyn,
                  "kick_V": float(d[win].min() - pre), "t_resolve_ps": (t_res - t_sae50) * 1e12 if t_res else None,
                  "correct": ok}
    out["correct"] = ok_all
    # line levels at SAE and kickback on the lines / Vref
    out["bl_at_sae"], out["blb_at_sae"] = at("v(bl)", t_sae50), at("v(blb)", t_sae50)
    win = (t >= t_sae50) & (t <= t_sae50 + 0.3e-9)
    out["kick_bl_V"] = float(w["v(bl)"][win].min() - out["bl_at_sae"])
    out["kick_blb_V"] = float(w["v(blb)"][win].min() - out["blb_at_sae"])
    if c.arch == "iplus":
        vr0 = round(c.vref_ratio * vdd, 4)
        out["vref_at_sae"] = at("v(vref_c)", t_sae50)
        out["vref_dev_pre_V"] = out["vref_at_sae"] - vr0
        out["vref_kick_min_V"] = float(w["v(vref_c)"][win].min() - out["vref_at_sae"])
        out["vref_kick_max_V"] = float(w["v(vref_c)"][win].max() - out["vref_at_sae"])
    # accessed-cell disturbance (WL window)
    m = (t >= T_EN) & (t <= ts + 0.1e-9)
    dist = 0.0
    cells = [(info["ra"], c.a)] + ([(info["rb"], c.b)] if c.arch == "iplus" and info["rb"] != info["ra"] else [])
    for r, val in cells:
        q, qb = w[f"v(q{r})"][m], w[f"v(qb{r})"][m]
        low, high = (q, qb) if val == 0 else (qb, q)
        dist = max(dist, float(np.max(low)), float(np.max(vdd - high)))
    out["disturb_V"] = dist
    # energies (fJ) from WL onset to the end
    e = {}
    for r, v in (("Vpre", vdd), ("Vsa", vdd), ("Vcell", vdd), ("Vwl", vdd)):
        e[r] = S.energy(t, w[f"i({r})"], v, T_EN, t[-1]) * 1e15
    if c.arch == "iplus":
        e["Vref"] = S.energy(t, w["i(Vref)"], round(c.vref_ratio * vdd, 4), T_EN, t[-1]) * 1e15
    out["energy_fJ"] = e
    if keep_wave:
        g = np.arange(T_EN - 0.1e-9, info["t_end"], 10e-12)
        keys = ["v(bl)", "v(blb)", "v(la)", "v(ra)", "v(sae)"] + (["v(vref_c)", "v(xu.sa1o)", "v(xu.sa1n)", "v(xu.sa2o)", "v(xu.sa2n)"]
                                                                if c.arch == "iplus" else ["v(xu.do)", "v(xu.dn)"])
        out["wave"] = {"t_ns": ((g - T_EN) * 1e9).round(3).tolist(),
                       **{k: np.interp(g, t, w[k]).round(4).tolist() for k in keys}}
    return out
