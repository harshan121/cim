"""V2.3 Phase D: reduced-column integration of asymmetric differential sensing into the REAL I+ column.

Derived from the V2.2 fixture (scripts/v22/col22.py, unchanged): the column text col_i21fb is copied verbatim and only
the two SA instances are replaced; the cells, bitlines (foundry coupling), WL driver + 64-column WL, aggressor lines,
datapath, write path and control are those of col22. The Vref chain is removed (no Vref input exists any more).

Sensing variant "S1" (two oppositely skewed StrongARMs, spice/v23/sense_amp_v23.spice sa_asym):
    SA1 -> NOR detector: inp = BLB (weak), inn = BL   outp = NOT A . NOT B -> sa1n ; outn = A + B -> sa1o
    SA2 -> AND detector: inp = BL (weak), inn = BLB   outp = A . B          -> sa2n ; outn = NOT(A.B) -> sa2o
  The column's amux21 / lut4 / carry21 then see  at = A+B, af = NOR, bt = AND, bf = NAND, i.e. the minterms
  m3 = A.B, m2 = A xor B, m1 = 0, m0 = NOR: every SYMMETRIC function and ADD are computed unchanged in one access;
  asymmetric functions (ANDN, A, B, NOT A, NOT B, NANDN) and SUB / CMPSUB need two accesses (READ a -> RES, OPR b).
  OPR / READ (single row on BLB, right port; BL idle = pseudo-reference): SA2 outp = B, outn = NOT B (all functions).
Offset injection: series source at the WEAK input of each SA, adverse sign (as col22).
Background (unselected cells): worst case per SA decision. For the mixed classes the two SAs want opposite
backgrounds, so both are run ("bg" = "bl": all unselected cells leak BL (q = 0); "blb": all leak BLB (q = 1)).

  import col23; j, info = col23.job(col23.Case(...)); r = col23.reduce(S.run(**j), info)
"""
import os
import re
import sys
from dataclasses import dataclass, field

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts"), os.path.join(REPO, "scripts", "v22")]
import simlib as S            # noqa: E402
import col22 as C             # noqa: E402

C.load_coupling()
LIBS = C.LIBS + ["v23/sense_amp_v23.spice"]


@dataclass
class Case:
    n: int = 16
    corner: str = "ss"
    window_ns: float = 0.30
    a: int = 0
    b: int = 0
    single: bool = False          # OPR / READ: only row b on the right port; BL idle
    bg: str = "auto"              # auto | bl | blb
    coupling: str = "foundry"
    vos: float = 0.0              # adverse offset magnitude at each SA weak input (V)
    sa: str = "S1"
    ww: float = 1.0               # weak input width (um)
    r: float = 2.0                # strength ratio
    lin: float = 0.13             # input-pair length (um)
    sa_fire: bool = True
    t_after_ns: float = 0.6
    skew_ps: float = 0.0          # delay of row a's LEFT WL rise relative to row b's RIGHT WL (row-address skew;
                                  # full array: ~20 ps at 16 rows, ~45 ps at 32 rows, from the 01-class transient)
    wl_lead_ps: float = 0.0       # WL-driver INPUT falls this long before SAE (0 = as built: WL stays on through the
                                  # regeneration). "auto" lead = the WL-driver delay (wl_lead_ps < 0): WL off at ~SAE
    tag: str = "c23"


def expect(c):
    if c.single:
        return {"and": c.b == 1, "nor": None}
    return {"and": c.a == 1 and c.b == 1, "nor": c.a == 0 and c.b == 0}


def _bg(c):
    if c.bg != "auto":
        return 0 if c.bg == "bl" else 1
    e = expect(c)
    if c.single:
        return 0 if e["and"] else 1
    if c.a == 1 and c.b == 1:
        return 0
    if c.a == 0 and c.b == 0:
        return 1
    return 0


def job(c: Case):
    c22 = C.Case(arch="iplus", n=c.n, corner=c.corner, window_ns=c.window_ns, a=c.a, b=c.b, coupling=c.coupling,
                 vos=0.0, sa_fire=c.sa_fire, t_after_ns=c.t_after_ns, tag=c.tag)
    j, info = C.job(c22)
    vdd = info["vdd"]
    ra, rb = info["ra"], info["rb"]
    lines = j["body"].split("\n")
    out = []
    drop = ("Vref ", "Vsad ", "Rvpin ", "XVT", "XDA", "XDB", "Cdl", "Rvc ")
    for ln in lines:
        if ln.startswith(drop):
            continue
        if c.single and (ln.startswith((f"Vinl{ra} ", f"XWDl{ra} ", f"RWLl{ra} ")) or
                         re.match(rf"^(RW|CW)l{ra}_\d", ln)):
            continue
        if ln.startswith(f"XC{ra} ") and c.single:
            ln = ln.replace(f" wll{ra} ", " 0 ")
        if c.wl_lead_ps and re.match(r"^Vin[lrw]?\d+ ", ln):
            lead = (C.wd_delay("iplus", c.corner) if c.wl_lead_ps < 0 else c.wl_lead_ps * 1e-12)
            m_ = re.match(r"(\S+ \S+ \S+ PWL\()([^)]*)\)", ln)
            v_ = m_.group(2).split()
            v_[6] = f"{float(v_[6]) - lead:.6e}"      # falling edge: (t_sae, VDD) (t_sae + e, 0)
            v_[8] = f"{float(v_[8]) - lead:.6e}"
            ln = m_.group(1) + " ".join(v_) + ")"
        if c.skew_ps and not c.single and ln.startswith(f"Vinl{ra} "):
            m_ = re.match(r"(\S+ \S+ \S+ PWL\()([^)]*)\)", ln)
            v_ = m_.group(2).split()
            v_[2] = f"{float(v_[2]) + c.skew_ps * 1e-12:.6e}"      # T_EN (0 V point) and T_EN + e (VDD point)
            v_[4] = f"{float(v_[4]) + c.skew_ps * 1e-12:.6e}"
            ln = m_.group(1) + " ".join(v_) + ")"
        if ln.startswith(".ic "):
            toks = [t for t in ln.split()[1:] if not re.match(r"v\(dlb?\d+\)", t)]
            bgv = _bg(c)
            for i, t in enumerate(toks):
                m = re.match(r"v\((q|qb)(\d+)\)=", t)
                if m and int(m.group(2)) not in (ra, rb):
                    v = bgv if m.group(1) == "q" else 1 - bgv
                    toks[i] = f"v({m.group(1)}{m.group(2)})={vdd * v}"
                if c.single and m and int(m.group(2)) == ra:
                    v = bgv if m.group(1) == "q" else 1 - bgv
                    toks[i] = f"v({m.group(1)}{m.group(2)})={vdd * v}"
            ln = ".ic " + " ".join(toks)
        if ln.startswith("XU bl blb pchb sae sae") and c.single:
            ln = ln.replace("XU bl blb pchb sae sae", "XU bl blb pchb 0 sae", 1)
        out.append(ln)
    body = "\n".join(out)
    e = expect(c)
    s_and = (1 if e["and"] else -1) * c.vos
    s_nor = (1 if e["nor"] else -1) * c.vos if e["nor"] is not None else 0.0
    prm = f"ww={c.ww}u r={c.r} lin={c.lin}u"
    # replace the two fixture SA instances (and their offset sources) inside col_i21fb_os
    body = body.replace("VOS1 bl bl_s1 {vos1}\nXSA1 bl_s1 vref sae1 sa1o sa1n vsa vss sense_amp",
                        f"VOS1 blb blb_s1 {{vos1}}\nXSA1 blb_s1 bl sae1 sa1n sa1o vsa vss sa_asym {prm}")
    body = body.replace("VOS2 blb blb_s2 {vos2}\nXSA2 blb_s2 vref sae2 sa2o sa2n vsa vss sense_amp",
                        f"VOS2 bl bl_s2 {{vos2}}\nXSA2 bl_s2 blb sae2 sa2n sa2o vsa vss sa_asym {prm}")
    assert body.count("sa_asym") == 2, "SA substitution failed"
    if c.sa == "S3":              # output-equalized / isolated variant (sense_amp_v23.spice sa_asym_eq), V2.3 §9C
        body = body.replace(" sa_asym ", " sa_asym_eq ")
        assert body.count("sa_asym_eq") == 2, "S3 substitution failed"
    body = re.sub(r"col_i21fb_os vos1=\S+ vos2=\S+", f"col_i21fb_os vos1={s_nor} vos2={s_and}", body)
    body += "\nCvrc vref_c 0 1f\nRvrc vref_c 0 1G"
    vec = [v for v in j["vectors"] if v not in ("v(vref_c)", "i(Vref)") and not (c.single and v == f"v(wll{ra})")]
    j2 = dict(j, body=body, vectors=vec, libs=LIBS)
    info2 = dict(info, case23=c, expect23=e)
    return j2, info2


def reduce(w, info):
    c, vdd, ts = info["case23"], info["vdd"], info["t_sae"]
    t = w["time"]
    e = info["expect23"]
    at = lambda k, x: float(np.interp(x, t, w[k]))
    t_sae = S.cross(t, w["v(sae)"], vdd / 2, True, after=ts - 0.1e-9) or ts
    tcap = info["t_end"] - 0.05e-9
    out = {"n": c.n, "corner": c.corner, "window_ns": c.window_ns, "a": c.a, "b": c.b, "single": c.single,
           "bg": c.bg, "vos": c.vos, "sa": c.sa, "ww": c.ww, "r": c.r, "lin": c.lin, "skew_ps": c.skew_ps,
           "wl_lead_ps": c.wl_lead_ps}
    D = w["v(bl)"] - w["v(blb)"]
    out["D_at_sae_mV"] = float(np.interp(t_sae, t, D)) * 1e3
    out["cm_at_sae_V"] = (at("v(bl)", t_sae) + at("v(blb)", t_sae)) / 2
    ok_all = True
    for k, (o, nn) in (("and", ("v(xu.sa2n)", "v(xu.sa2o)")), ("nor", ("v(xu.sa1n)", "v(xu.sa1o)"))):
        if e[k] is None:
            continue
        vo, vn = at(o, tcap), at(nn, tcap)
        ok = (vo > 0.8 * vdd and vn < 0.2 * vdd) if e[k] else (vn > 0.8 * vdd and vo < 0.2 * vdd)
        idx = np.nonzero((t >= t_sae) & (np.abs(w[o] - w[nn]) > vdd / 2))[0]
        t_res = float(t[idx[0]] - t_sae) * 1e12 if len(idx) else None
        out[k] = {"correct": bool(ok), "t_resolve_ps": t_res, "out": [round(vo, 3), round(vn, 3)]}
        ok_all &= ok
    out["correct"] = ok_all
    win = (t >= t_sae) & (t <= t_sae + 0.3e-9)
    for ln in ("bl", "blb"):
        v0 = at(f"v({ln})", t_sae)
        dv = w[f"v({ln})"][win] - v0
        out[f"kick_{ln}_mV"] = float(dv[np.argmax(np.abs(dv))]) * 1e3
    m = (t >= C.T_EN) & (t <= ts + 0.1e-9)
    dist = 0.0
    cells = ([(info["ra"], c.a)] if not c.single else []) + [(info["rb"], c.b)]
    for r, val in cells:
        q, qb = w[f"v(q{r})"][m], w[f"v(qb{r})"][m]
        low, high = (q, qb) if val == 0 else (qb, q)
        dist = max(dist, float(np.max(low)), float(np.max(vdd - high)))
    out["disturb_V"] = dist
    en = {}
    for r in ("Vpre", "Vsa", "Vcell", "Vwl"):
        en[r] = S.energy(t, w[f"i({r})"], vdd, C.T_EN, t[-1]) * 1e15
    out["energy_fJ"] = en
    return out


def classes(single=False, skew_ps=0.0):
    """(a, b, bg, skew_ps) cases that cover every decision with its worst background. With a skew, the 01 class
    (both lines fall) is run at +skew (BLB first: D > 0, stresses the AND detector) and -skew (BL first: stresses NOR)."""
    if single:
        return [(0, 0, "auto", 0.0), (0, 1, "auto", 0.0)]
    base = [(0, 0, "auto", 0.0), (1, 1, "auto", 0.0), (1, 0, "bl", 0.0), (1, 0, "blb", 0.0)]
    sk = [skew_ps, -skew_ps] if skew_ps else [0.0]
    return base + [(0, 1, bg, s) for s in sk for bg in ("bl", "blb")]
