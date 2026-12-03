"""V2.3 row-control (wordline activation path) testbench: W0 (as built) .. W4, I+ (split WL) and B2, 16/32/64 rows.

Circuit = the row path of scripts/v21/macro21.build, verbatim for W0:
  in_aen -> XB_aen cbuf(1.2/2.4) -> aen -> one row gate per row (rowsp<g> for B2; rowsel<g>e x 2 for I+, the
  right-port gates through aenb = AND(aen, both) and a separate ben buffer) -> rs -> wldrv2 (wp 3 / wn 1.5) ->
  64-column wordline RC (1.3 ohm + 0.36 fF wire + gate per column; split cell: half gate per port).
  Predecoders (pdec2 / pdec1) on static, settled addresses (decode happens during precharge, as scheduled).
  Every row gate and every WL driver is instantiated (they are the enable load and the leakage); only the selected
  wordlines carry their 64-column RC (unselected WLs do not switch).
Optional aen wire (wire=1): Metal routing along the rows, 1.2 um row pitch, 0.15 fF/um, 0.44 ohm/um (parasitics.json
estimates). macro21 has NO enable wire; W0 is reported both ways.

Candidates:
  W0  as built: one cbuf (wn 1.2 / wp 2.4) drives every row gate
  W1  resized enable buffer: cbuf with final stage wn 4.8 / wp 9.6 (first stage 2.4 / 4.8; non-inverting)
  W2  W1 global driver + one local cbuf (1.2 / 2.4) per group of 8 rows
  W3  W1 global driver + one local cbuf (1.2 / 2.4) per group of 16 rows
  W5  = W4 with 16-row groups: the group select IS the top predecoder output (address bits 4-5, pdec2 group 2 at
      64 rows; pdec1 at 32; one group at 16 rows), so no group decoder is needed (no extra devices counted)
  W4  predecoded row select WITHOUT enable (static during precharge) + per-8-row local enable gated at the driver:
      wl = INV(NAND2(sel, eg)) (spice/v23/rowctl_v23.spice wldrv_g); the local enable eg = AND(group select, aen)
      toggles only in the addressed group (hierarchical / divided-wordline decode, Amrutur-Horowitz); the group
      select is static (ideal level here; its decoder = one NAND per group, added to the device count)
Measurements (input in_aen 50 % rising / falling -> far-end WL 50 %), operand rows ra = 0 (left port) and
rb = R - 1 (right port; B2: ra only):
  t_on / t_off (near and far end), operand skew (I+: |t_on(wll ra) - t_on(wlr rb)| at the far end), output pulse
  width, energy per activation (all row-path rails), standby leakage (enable low), transistor count / total width,
  minimum input pulse that reaches >= 0.9 VDD at the far end ("swallow" limit) from a pulse-width sweep.
  python3 scripts/v23/rowctl23.py run    -> results/v2.3/rowctl23.json
"""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts")]
import simlib as S            # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")
PAR = json.load(open(os.path.join(REPO, "characterization", "parasitics.json")))["per_segment"]
LIBS = ["periphery/row_select.spice", "v21/rows_v21.spice", "periphery/ctrl_buffer.spice",
        "compute/boolean_logic.spice", "v21/datapath_v21.spice", "v23/rowctl_v23.spice"]
CORNERS = {"ss": (1.08, -40), "tt": (1.2, 27), "ff": (1.32, 125)}
COLS = 64
T0 = 0.5e-9                   # enable input rises
WIRE_C_PER_ROW = 1.2 * 0.15e-15
WIRE_R_PER_ROW = 1.2 * 0.44
WORKERS = int(os.environ.get("CIM_WORKERS", "8"))


def groups(nbits):
    g, k = [], 0
    while k < nbits:
        g.append(list(range(k, min(k + 2, nbits))))
        k += 2
    return g


def build(arch, R, var, corner, pulse, wire):
    vdd, _ = CORNERS[corner]
    split = arch == "iplus"
    nb = max(1, (R - 1).bit_length())
    gs = groups(nb)
    ra, rb = 0, R - 1
    e = 20e-12
    L = [f"Vcbg vcbg 0 {vdd}", f"Vdec vdec 0 {vdd}", f"Vrow vrow 0 {vdd}", f"Vwl vwldrv 0 {vdd}",
         f"Vone one 0 {vdd}"]
    en = f"PWL(0 0 {T0} 0 {T0 + e} {vdd} {T0 + pulse} {vdd} {T0 + pulse + e} 0)"
    L.append(f"Vin_aen in_aen 0 {en}")
    if split:
        L.append(f"Vin_ben in_ben 0 {en}")
        L.append("Vin_both in_both 0 0")              # two-row access (OP2): both = 0
    # static addresses: port a -> ra, port b -> rb
    ports = ("a", "b") if split else ("a",)
    for port, row in zip(ports, (ra, rb)):
        for k in range(nb):
            L.append(f"Va{port}{k} in_{port}{k} 0 {vdd if (row >> k) & 1 else 0}")
        for gi, g in enumerate(gs):
            outs = " ".join(f"y{port}{gi}_{i}" for i in range(1 << len(g)))
            ins = " ".join(f"in_{port}{k}" for k in g)
            L.append(f"XPD{port}{gi} {ins} vdec {outs} vdec 0 {'pdec2' if len(g) == 2 else 'pdec1'}")
    cnt = {"n": 0, "w": 0.0}
    # ---- enable distribution
    gsize = {"W2": 8, "W3": 16, "W4": 8, "W5": 16}.get(var)
    if var == "W0":
        L.append("XB_aen in_aen aen0 vcbg 0 cbuf wn=1.2u wp=2.4u")
        if split:
            L.append("XB_ben in_ben ben0 vcbg 0 cbuf wn=1.2u wp=2.4u")
    else:
        L.append("XB_aen in_aen aen0 vcbg 0 cbuf wn=4.8u wp=9.6u")
        if split:
            L.append("XB_ben in_ben ben0 vcbg 0 cbuf wn=4.8u wp=9.6u")
    if split:
        L.append("XB_both in_both both vcbg 0 cbuf")
    nets = ("aen", "ben") if split else ("aen",)

    def trunk(net):
        """enable node seen by row r: global trunk (optional RC per row); local buffers for W2..W4."""
        prev = f"{net}0"
        nodes = {}
        for r in range(R):
            if wire:
                L.append(f"R{net}t{r} {prev} {net}t{r} {WIRE_R_PER_ROW}")
                L.append(f"C{net}t{r} {net}t{r} 0 {WIRE_C_PER_ROW}")
                prev = f"{net}t{r}"
            nodes[r] = prev if wire else f"{net}0"
        if gsize:
            loc = {}
            for g0 in range(0, R, gsize):
                tap = nodes[g0 + gsize // 2 - 1]
                if var in ("W4", "W5"):
                    # group-gated local enable: eg = AND(group select, enable); the group select is static
                    # (decoded from the upper address bits during precharge; modelled as an ideal level, its
                    # decoder counted separately in static_overhead)
                    row = ra if net == "aen" else rb
                    gv = vdd if g0 <= row < g0 + gsize else 0
                    L.append(f"Vgs{net}{g0} gs{net}{g0} 0 {gv}")
                    L.append(f"XLG{net}{g0} gs{net}{g0} {tap} {net}gn{g0} vcbg 0 nand2w wn=1.2u wp=1.2u")
                    lw = 1.2 * gsize / 8          # local enable inverter scaled with the group size (W5: 2.4 / 4.8)
                    L.append(f"XLB{net}{g0} {net}gn{g0} {net}g{g0} vcbg 0 inv wn={lw:.1f}u wp={2 * lw:.1f}u")
                else:
                    L.append(f"XLB{net}{g0} {tap} {net}g{g0} vcbg 0 cbuf wn=1.2u wp=2.4u")
                for r in range(g0, g0 + gsize):
                    loc[r] = f"{net}g{g0}"
            return loc
        return nodes
    en_nodes = {n: trunk(n) for n in nets}
    rw, cw = PAR["wl_r_ohm_per_col"], PAR["wl_c_fF_per_col"] * 1e-15
    gate = PAR["wl_gate_c_fF_per_col"] / (2 if split else 1) * 1e-15
    wls = {}
    for r in range(R):
        la = [f"ya{gi}_{(r >> g[0]) & ((1 << len(g)) - 1)}" for gi, g in enumerate(gs)]
        lb = [f"yb{gi}_{(r >> g[0]) & ((1 << len(g)) - 1)}" for gi, g in enumerate(gs)] if split else []
        ea = en_nodes["aen"][r]
        if var not in ("W4", "W5"):
            if split:
                eb = en_nodes["ben"][r]
                if r == 0:      # one shared aenb = AND(aen, both), as macro21 (driven from the global enable)
                    L.append("XAB1 aen0 both aenbn vrow 0 nand2")
                    L.append("XAB2 aenbn aenb vrow 0 inv wn=1.2u wp=2.4u")
                L.append(f"XRS{r} {' '.join(la)} {ea} {' '.join(lb)} 0 rs{r} vrow 0 rowsel{len(gs)}e")
                L.append(f"XRR{r} {' '.join(la)} aenb {' '.join(lb)} {eb} rsr{r} vrow 0 rowsel{len(gs)}e")
                lines = ((f"rs{r}", f"wll{r}", ra), (f"rsr{r}", f"wlr{r}", rb))
            else:
                L.append(f"XRS{r} {' '.join(la)} {ea} rs{r} vrow 0 rowsp{len(gs)}")
                lines = ((f"rs{r}", f"wl{r}", ra),)
            for rsn, wln, sel in lines:
                L.append(f"XWD_{wln} {rsn} {wln} vwldrv 0 wldrv2 wp=3.0u wn=1.5u")
                wls[wln] = r == sel
        else:
            # static select (no enable): rowsp<g> with its enable input tied high; then gated driver
            if split:
                eb = en_nodes["ben"][r]
                L.append(f"XSA{r} {' '.join(la)} one sa{r} vrow 0 rowsp{len(gs)}")
                L.append(f"XSB{r} {' '.join(lb)} one sb{r} vrow 0 rowsp{len(gs)}")
                # left WL: port a ; right WL: port b (OP2). Single-row (both = 1) right-port select = sa | sb,
                # static, outside the timing path; the two-row case is simulated.
                L.append(f"XWD_wll{r} sa{r} {ea} wll{r} vwldrv 0 wldrv_g wp=3.0u wn=1.5u")
                L.append(f"XWD_wlr{r} sb{r} {eb} wlr{r} vwldrv 0 wldrv_g wp=3.0u wn=1.5u")
                wls[f"wll{r}"] = r == ra
                wls[f"wlr{r}"] = r == rb
            else:
                L.append(f"XSA{r} {' '.join(la)} one sa{r} vrow 0 rowsp{len(gs)}")
                L.append(f"XWD_wl{r} sa{r} {ea} wl{r} vwldrv 0 wldrv_g wp=3.0u wn=1.5u")
                wls[f"wl{r}"] = r == ra
    for wln, sel in wls.items():
        if not sel:
            continue
        prev = wln
        for c in range(COLS):
            L.append(f"RW{wln}_{c} {prev} {wln}_{c} {rw}")
            L.append(f"CW{wln}_{c} {wln}_{c} 0 {cw + gate}")
            prev = f"{wln}_{c}"
    sel = [w for w, s in wls.items() if s]
    vec = [f"v({w})" for w in sel] + [f"v({w}_{COLS - 1})" for w in sel] + ["v(in_aen)"] + \
          [f"i({v})" for v in ("Vcbg", "Vdec", "Vrow", "Vwl")]
    return "\n".join(L), vec, sel


def count(body):
    """transistor count / total width of the row path, by flattening the subcircuits used (audit23 parser)."""
    sys.path.insert(0, HERE)
    import audit23 as A
    subs = A.parse()
    n, w = 0, 0.0
    for ln in body.split("\n"):
        if not ln.startswith("X"):
            continue
        toks = re.findall(r"\S+=\{[^}]*\}|\{[^}]*\}|\S+", ln)
        pos = [t for t in toks[1:] if "=" not in t]
        sub = pos[-1]
        prm = {k: v for k, v in (t.split("=", 1) for t in toks[1:] if "=" in t)}
        devs = A.flatten(subs, sub, env={k: A.num(v) for k, v in prm.items()})
        n += len(devs)
        w += sum(d["w_um"] for d in devs)
    return n, w


def measure(arch, R, var, corner, pulse=1.0e-9, wire=1):
    vdd, temp = CORNERS[corner]
    body, vec, sel = build(arch, R, var, corner, pulse, wire)
    t_end = T0 + pulse + 1.5e-9
    w = S.run(body=body, analysis=f"tran 2p {t_end}", vectors=vec, tag=f"rc_{var}{R}", corner=corner, temp=temp,
              libs=LIBS, save_only=True)
    t = w["time"]
    tin_r, tin_f = T0 + 10e-12, T0 + pulse + 10e-12
    out = {"arch": arch, "rows": R, "var": var, "corner": corner, "pulse_in_ps": pulse * 1e12, "wire": wire}
    for wl in sel:
        for end, node in (("near", wl), ("far", f"{wl}_{COLS - 1}")):
            v = w[f"v({node})"]
            on = S.cross(t, v, vdd / 2, True, after=T0)
            off = S.cross(t, v, vdd / 2, False, after=on) if on else None
            out[f"{wl}_{end}"] = {"t_on_ps": None if on is None else (on - tin_r) * 1e12,
                                  "t_off_ps": None if off is None else (off - tin_f) * 1e12,
                                  "vmax": float(np.max(v)),
                                  "width_ps": None if (on is None or off is None) else (off - on) * 1e12}
    fars = [out[f"{wl}_far"]["t_on_ps"] for wl in sel]
    out["skew_ps"] = (max(fars) - min(fars)) if (len(fars) == 2 and None not in fars) else None
    E = 0.0
    for s_ in ("Vcbg", "Vdec", "Vrow", "Vwl"):
        E += S.energy(t, w[f"i({s_})"], vdd, T0 - 0.1e-9, t[-1])
    out["energy_fJ"] = E * 1e15
    m = t <= T0 - 0.05e-9
    out["leak_nW"] = float(sum(-np.mean(w[f"i({s_})"][m]) * vdd for s_ in ("Vcbg", "Vdec", "Vrow", "Vwl"))) * 1e9
    n, wt = count(body)
    if var == "W4":                         # static group-select decoder: one nand3 (6 T, 3 x (0.6 + 0.9) um) per group
        ng = (R // 8) * (2 if arch == "iplus" else 1)
        n += 6 * ng
        wt += 4.5 * ng
    out["transistors"] = n
    out["sum_w_um"] = wt
    return out


def run_w5():
    """W5 addendum (same circuits / measurements as run(); separate output so the main sweep is untouched)."""
    jobs = [(arch, R, "W5", corner, 1.0e-9, 1) for arch in ("iplus", "b2") for R in (16, 32, 64)
            for corner in ("ss", "tt", "ff")]
    jobs += [(arch, 64, "W5", "ss", p * 1e-9, 1) for arch in ("iplus", "b2") for p in (0.10, 0.15, 0.20, 0.25, 0.30, 0.40)]
    with ThreadPoolExecutor(WORKERS) as ex:
        res = list(ex.map(lambda j: measure(*j), jobs))
    json.dump({"doc": __doc__, "results": res}, open(os.path.join(OUT, "rowctl23_w5.json"), "w"), indent=1)


def run():
    jobs = []
    for arch in ("iplus", "b2"):
        for R in (16, 32, 64):
            for var in ("W0", "W1", "W2", "W3", "W4"):
                for corner in ("ss", "tt", "ff"):
                    jobs.append((arch, R, var, corner, 1.0e-9, 1))
            for corner in ("ss",):
                jobs.append((arch, R, "W0", corner, 1.0e-9, 0))           # as-modelled in macro21 (no enable wire)
    # pulse-swallow sweep, SS, 64 rows
    for arch in ("iplus", "b2"):
        for var in ("W0", "W1", "W2", "W4"):
            for p in (0.10, 0.15, 0.20, 0.25, 0.30, 0.40):
                jobs.append((arch, 64, var, "ss", p * 1e-9, 1))
    with ThreadPoolExecutor(WORKERS) as ex:
        res = list(ex.map(lambda j: measure(*j), jobs))
    json.dump({"doc": __doc__, "results": res}, open(os.path.join(OUT, "rowctl23.json"), "w"), indent=1)
    for r in res:
        if r["pulse_in_ps"] == 1000:
            f = [k for k in r if k.endswith("_far")]
            print(r["arch"], r["rows"], r["var"], r["corner"], "wire", r["wire"],
                  {k: (round(r[k]["t_on_ps"] or -1), round(r[k]["t_off_ps"] or -1)) for k in f},
                  "skew", r["skew_ps"] and round(r["skew_ps"], 1), "E %.0f fJ" % r["energy_fJ"],
                  "leak %.1f nW" % r["leak_nW"], "T", r["transistors"], "W %.0f" % r["sum_w_um"])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "w5":
        run_w5()
    elif len(sys.argv) > 1 and sys.argv[1] == "one":
        print(json.dumps(measure(sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5]), indent=1))
    else:
        run()
