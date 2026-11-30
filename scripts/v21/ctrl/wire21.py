"""Physically bounded control-wire R / C for SG13G2 (analytical; no extraction tool is installed here).

  python3 scripts/v21/ctrl/wire21.py -> results/v2.1/ctrl/wire21.json

Sources (PDK documents, ihp-sg13g2/libs.doc/doc, read with pdftotext):
  SG13G2_os_process_spec.pdf rev 1.2: RSMET2..5 = 73 / 88 / 103 mOhm/sq (min / target / max), DWMET2 = -56 / -16 / +24 nm,
    TMET2..5 = 490 nm, TILD1..4 = 540 nm, eps_r = 4.1, CAMET2/3 = 68 aF/um^2 (area only; no lateral coupling given).
  SG13G2_os_layout_rules.pdf: Mn.a min width 0.20 um, Mn.b min space 0.21 um.
  Column pitch: 2.81 um, from the IHP SRAM macro GDS (RM_IHPSG13_1P_BITKIT_CELL placement, 64x64 macro).
Capacitance: Sakurai & Tamaru, IEEE Trans. Electron Devices 30(2), 1983 (line over a ground plane, and the coupling to
neighbours at spacing s): Cg = eps [1.15 (w/h) + 2.80 (t/h)^0.222], Cc = eps [0.03 (w/h) + 0.83 (t/h) - 0.07 (t/h)^0.222]
(s/h)^-1.34. Planes above AND below are approximated as 2 Cg (dense crossing routing), which overestimates C when the
crossing layers are sparse. Accuracy of the formulas: about 10 % in their published range; the environment assumption
dominates. The result is a RANGE for the layout test structure to confirm, not an extraction.
Reference (the scal21 / macro21 wire model): 0.44 Ohm/um, 0.15 fF/um, 2.4 um column pitch.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
EPS = 4.1 * 8.854e-12 * 1e-6          # F / um
T, H = 0.49, 0.54
REF_R, REF_C, REF_PITCH, PITCH = 0.44, 0.15e-15, 2.4, 2.81


def cg(w):
    return EPS * (1.15 * w / H + 2.80 * (T / H) ** 0.222)


def cc(w, s):
    return EPS * (0.03 * w / H + 0.83 * T / H - 0.07 * (T / H) ** 0.222) * (s / H) ** -1.34


def case(name, w, s, rsq, dw, planes, neighbours, miller=1.0):
    r = rsq / (w + dw * 1e-3)
    c = planes * cg(w) + neighbours * miller * cc(w, s)
    L = PITCH / REF_PITCH
    return {"case": name, "width_um": w, "space_um": s, "R_ohm_per_um": r, "C_fF_per_um": c * 1e15,
            "R_scale": r / REF_R * L, "C_scale": c / REF_C * L}


def main():
    cs = [case("min-width M2/M3, typical, one plane, no neighbours", 0.20, 10, 0.088, -16, 1, 0),
          case("min-width, typical, planes above+below, quiet min-space neighbours", 0.20, 0.21, 0.088, -16, 2, 2),
          case("min-width, WORST R (max sheet, -56 nm), dense, quiet neighbours", 0.20, 0.21, 0.103, -56, 2, 2),
          case("min-width, worst R, dense, neighbours switching opposite (Miller 2)", 0.20, 0.21, 0.103, -56, 2, 2, 2.0),
          case("designed trunk: 0.6 um wide, 0.6 um space, dense, typical", 0.60, 0.60, 0.088, -16, 2, 2),
          case("designed trunk: 0.6 um wide, shielded (grounded neighbours 0.6 um), worst R", 0.60, 0.60, 0.103, -56, 2, 2)]
    json.dump({"note": __doc__, "cases": cs}, open(os.path.join(REPO, "results", "v2.1", "ctrl", "wire21.json"), "w"),
              indent=1)
    for c in cs:
        print(f"R {c['R_ohm_per_um']:.3f} Ohm/um  C {c['C_fF_per_um']:.3f} fF/um  -> scal21 scale R x{c['R_scale']:.2f}"
              f" C x{c['C_scale']:.2f}   {c['case']}")


if __name__ == "__main__":
    main()
