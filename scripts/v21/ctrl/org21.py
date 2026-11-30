"""Physical organization comparison: 1x64, 1x128 (G1), 1x256 (G1), 2x128, 4x64 (lockstep SIMD banks).

  python3 scripts/v21/ctrl/org21.py [rows] -> results/v2.1/ctrl/org21_<rows>r.json

Every number carries its label:
  [M-red] scal21 reduced-circuit measurement (SS, tree to the slowest leaf, endpoint coverage where available)
  [A]     analytical from measured parts      [E] estimate (assumption stated)      [PDK-ref] IHP macro geometry
Organization models (all lanes execute the same command; banks are lockstep, not independent):
  1x64   existing tree (G0), one row periphery for 64 columns
  1x128  G1 tree over 128 columns, one row periphery (WL driver sized for 128 columns)
  1x256  G1 tree over 256 columns, one row periphery (WL driver sized for 256 columns)
  2x128  centre-fed: a root driver in the middle feeds two 128-column halves (scal21 'ctrgle' = G1 at the centre);
         row decoder shared at the centre, two WL drivers per row (the IHP macro organization [PDK-ref])
  4x64   four 64-column banks, each with its own G0 tree, fed by a branch buffer from a global spine (the scal21
         'hier3' topology: branch buffer per 4 groups = per 64 columns); four WL drivers per row, shared predecode
Area [E]: cells 3.0 um^2 (IHP 6T: 2.81 x 1.07 um [PDK-ref]) x 1.1 for the I+ split-wordline cell [E];
column unit 219 (I+) / 224 (B2) transistors x 2.5..4.0 um^2 per transistor incl. local routing [E];
row periphery per row per WL driver: 12 transistors x 3 um^2, the final driver scaled with its column count [E];
control: tree gate width x 2 um^2/um (PMOS + NMOS + spacing) [E] x 25 distributed control nets [code: macro21 nets];
global spine for banked forms: 25 nets x 0.41 um min-pitch (Metal3) x spine length [E].
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
R = os.path.join(REPO, "results", "v2.1", "ctrl")
PITCH = 2.81
NETS = 25
W_MIN_SS = 290.0
CLK_VALID_SS = 431.0          # ps, measured register clk -> valid into the RES net (array, SS)
WIN_IN = 80.0                 # ps of launch -> valid that lies inside the existing local window


def load(name, N):
    p = os.path.join(R, name)
    if not os.path.exists(p):
        return None
    x = json.load(open(p))["N"].get(str(N))
    if x is None:
        return None
    return {"delay_ps": x["delay_max_ps"], "width_ps": x["width_min_ps"], "E_fJ": x["energy_per_pulse_fJ"],
            "gate_um": x["tree_gate_width_um"], "valid": x.get("VALID"), "coverage":
            (x.get("endpoints_captured_both"), x.get("endpoints_total")), "src": name}


def main():
    rows = int(sys.argv[1]) if len(sys.argv) > 1 else 64
    wires = {"schematic": "", "worst_plausible": "_w1.9_3.19"}
    org = {"1x64": ("existing_g16", 64, 1, 64), "1x128": ("gle_g16", 128, 1, 128),
           "1x256": ("gle_g16", 256, 1, 256), "2x128": ("ctrgle_g16", 256, 2, 128), "4x64": ("hier3gle_g16", 256, 4, 64)}
    out = {"rows": rows, "orgs": {}}
    for name, (var, N, banks, cpb) in org.items():
        d = {"lanes": N, "banks": banks, "cols_per_bank": cpb, "timing": {}}
        for wk, sfx in wires.items():
            cand = [f"scal21_{var}_ss_1.08_-40{sfx}_sss_1.08_-40_nom.json", f"scal21_{var}_ss_1.08_-40{sfx}_sss_1.08_-40.json",
                    f"scal21_{var}_ss_1.08_-40{sfx}.json"]
            m = next((load(c, N) for c in cand if load(c, N)), None)
            if m:
                ok_w = (m["width_ps"] or 0) >= W_MIN_SS
                m["pulse_ok"] = ok_w and (m["valid"] is not False)
                m["launch_to_valid_ps"] = m["delay_ps"] + CLK_VALID_SS
                m["k_local_own_window_G100"] = -(-int(m["launch_to_valid_ps"] - WIN_IN + 100) // 50)
            d["timing"][wk] = m
        # area [E]
        col = {a: N * (219 * a + rows * 3.0 * 1.1) for a in (2.5, 4.0)}
        rowp = rows * banks * 12 * 3.0 * max(1.0, cpb / 64)
        m0 = d["timing"]["schematic"]
        ctrl = NETS * (m0["gate_um"] if m0 else 0) * 2.0
        spine = NETS * 0.41 * (N * PITCH / 2 if banks > 1 else 0)
        tot = {a: col[a] + rowp + ctrl + spine for a in col}
        d["area_um2_E"] = {"columns": col, "row_periphery": rowp, "control_trees": ctrl, "global_spine": spine,
                           "total": tot, "array_efficiency_cells_over_total":
                           {a: N * rows * 3.0 * 1.1 / tot[a] for a in tot}}
        d["control_energy_per_net_pulse_fJ"] = m0["E_fJ"] if m0 else None
        d["control_energy_per_net_pulse_per_lane_fJ"] = (m0["E_fJ"] / N) if m0 else None
        out["orgs"][name] = d
    json.dump(out, open(os.path.join(R, f"org21_{rows}r.json"), "w"), indent=1, default=float)
    for n, d in out["orgs"].items():
        s = d["timing"]["schematic"]
        wv = d["timing"]["worst_plausible"]
        f = lambda m: "n/a" if not m else (f"{m['delay_ps']:.0f} ps w{m['width_ps']:.0f} "
                                            f"{'OK' if m['pulse_ok'] else 'FAIL'} cov {m['coverage']} k{m['k_local_own_window_G100']}")
        a = d["area_um2_E"]
        print(f"{n:6s} lanes {d['lanes']:3d} | schem {f(s)} | worst {f(wv)} | area {a['total'][2.5]/1e3:.0f}-{a['total'][4.0]/1e3:.0f}k um2"
              f" eff {a['array_efficiency_cells_over_total'][4.0]:.2f}-{a['array_efficiency_cells_over_total'][2.5]:.2f}"
              f" ctrl E/lane {d['control_energy_per_net_pulse_per_lane_fJ'] or 0:.1f} fJ")


if __name__ == "__main__":
    main()
