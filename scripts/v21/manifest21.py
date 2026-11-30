"""Build results/v2.1/RUN_MANIFEST.md from the retained evidence (meta.json + summary.json of
every run in results/v2.1/evidence) and the stand-alone V2.1 studies.

  python3 manifest21.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
EVID = os.path.join(REPO, "results", "v2.1", "evidence")
PURPOSE = {"ref_": "Phase 0 reference reproduction (validated flow)",
           "scr_": "candidate screening (16 x 4, 64-column wordline, flat buffers)",
           "scale_": "instantiated array (hierarchical control, 4 T wordline drivers)"}
CMD = {"ref_": "python3 scripts/v21/ref_repro.py",
       "scr_": "python3 scripts/v21/screen21.py <arch> <corner> <vdd> <temp> <t_sa> <t_dev> <tag> <t_lset> <t_sa_load> <read_single>",
       "scale_": "python3 scripts/v21/scale21.py <arch> <rows> <cols> <corner> <vdd> <temp> <t_sa> <t_dev> <t_lset> <read_single>"}
STUDIES = [
    ("Pin loads of the column units", "scripts/v21/pincap21.py", "results/v2.1/pincap21.json"),
    ("Control-tree screening (lumped loads)", "scripts/v21/tree21.py", "results/v2.1/tree21.json"),
    ("Wordline-driver comparison", "scripts/v21/wl21.py", "results/v2.1/wl21.json"),
    ("Harness validation against the RTL-driven reference", "scripts/v21/val_iref_harness.py",
     "results/v2.1/dev/val_iref_harness.log"),
    ("Controller tick breakdown (RTL trace)", "(inline, docs/v2.1/reference_reproduction.md)",
     "results/v2.1/regression/controller_tick_breakdown.txt"),
    ("Aliasing bug reproduction", "(inline)", "results/v2.1/regression/aliasing_bug_demo.txt"),
]


def main():
    rows = []
    for d in sorted(os.listdir(EVID)):
        pre = next((p for p in PURPOSE if d.startswith(p)), None)
        meta = json.load(open(os.path.join(EVID, d, "meta.json"))) if os.path.exists(os.path.join(EVID, d, "meta.json")) else {}
        summ = json.load(open(os.path.join(EVID, d, "summary.json"))) if os.path.exists(os.path.join(EVID, d, "summary.json")) else {}
        cfg = meta.get("cfg") or meta.get("opts") or {}
        arch = cfg.get("arch") or meta.get("arch") or ("iref (RTL flow)" if d.startswith("ref_I") else "A (RTL flow)")
        conf = ", ".join(f"{k}={cfg[k]}" for k in ("rows", "cols", "corner", "vdd", "temp", "t_dev", "t_sa", "t_lset",
                                                    "t_sa_load", "group", "wl_driver", "read_single") if k in cfg)
        mism = summ.get("n_mismatch", summ.get("mismatches"))
        res = f"mismatches {mism}"
        for k in ("res_setup_slack_min_ps", "opa_setup_slack_min_ps", "sense_margin_min_mV", "guard_low_min_mV",
                  "disturb_max_V"):
            if summ.get(k) is not None:
                res += f"; {k} {summ[k]:.1f}" if isinstance(summ[k], (int, float)) else ""
        rows.append(f"| `{d}` | {PURPOSE.get(pre, '-')} | {arch} | {conf} | `{CMD.get(pre, '-')}` | {res} | "
                    f"`results/v2.1/evidence/{d}/` |")
    out = ["# V2.1 run manifest\n",
           "Every V2.1 simulation with retained evidence: the generated netlist `tb.sp`, `ngspice.log`, raw vectors "
           "`waveforms.npz` (in the review archive) and `summary.json` / `meta.json`.\n",
           "| Run | Purpose | Circuit | Configuration | Command | Result | Evidence |", "|---|---|---|---|---|---|---|"]
    out += rows
    out += ["", "## Stand-alone studies\n", "| Study | Script | Result |", "|---|---|---|"]
    out += [f"| {a} | `{b}` | `{c}` |" for a, b, c in STUDIES]
    open(os.path.join(REPO, "results", "v2.1", "RUN_MANIFEST.md"), "w").write("\n".join(out) + "\n")
    print(len(rows), "runs")


if __name__ == "__main__":
    main()
