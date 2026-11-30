"""Prepare (do NOT launch) the 2 x 128 (256-lane) I+ full-array contract simulation for the 32 GB machine.

  python3 scripts/v21/queue/prep_2x128.py [k_local k_sense t_carq]   -> results/v2.1/queue/prep_2x128/
      config.json   the frozen configuration (to be reviewed before launch)
      netlist.sha256, stats.json (device / node / vector counts, memory and runtime estimates)
      run_2x128.sh  the launch command (systemd unit, memory cap) for the 32 GB machine

Organization: 16 rows x 256 columns, G = 16, G1 global chain (SS-sized, nominal wire) fed at the centre (two 128-column
halves: the scal21 'ctrgle' circuit, structurally identical, see physical_organization_study.md), local cbuf 2.4,
wldrv2 4.5 / 2.25 um with first stage 0.6 / 1.2 um (the wl21 'inv2_4.5' point: 128-column half rise 215 ps at SS).
NOTE: the array builder models ONE wordline per row across all 256 columns; the 2 x 128 central-decoder form (two
128-column wordlines per row) is approximated by driving the full row with the 4.5 driver. This is conservative for
the wordline (the 256-column far end is slower than a 128-column half: 297 vs 215 ps at SS, wl21_wide.json).
Program: contract21.PROG (shortened worst path). Contract: k_local / k_sense / t_carq as passed (defaults: the
analytical values for 256 lanes, see config.json 'derivation'); review against the final timing configuration.
Selective saving: register outputs and the CAR D node of ALL columns (completion / checker); bitlines, f, cout only of
probe columns (first / last of each 16-column group); clocks of every group.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts", "v21"), os.path.join(REPO, "scripts", "v21", "ctrl"), os.path.join(REPO, "scripts")]
import macro21 as M          # noqa: E402
import model21 as MD         # noqa: E402
import contract21 as K       # noqa: E402

OUT = os.path.join(REPO, "results", "v2.1", "queue", "prep_2x128")


def devices(body):
    return sum(1 for l in body.splitlines() if l[:1] in "XxMm")


def cfg_for(cols, kl, ks, cq, g1=True):
    g = tuple(round(0.3 * k, 3) for k in MD.le_global(MD.load("ss_1.08_-40"), cols, 16)) if g1 else ()
    return M.Cfg(arch="i21fb", rows=16, cols=cols, corner="ss", vdd=1.08, temp=-40, wl_driver="inv2", group=16,
                 gbuf_wn=2.4, lbuf_wn=2.4, t_lpost=kl, t_spost=ks, t_carq=cq, gchain=g,
                 feed="centre" if g1 else "end", wl_wp=4.5 if g1 else 3.0, wl_wn=2.25 if g1 else 1.5,
                 wl_w1n=0.6 if g1 else 0.0, wl_w1p=1.2 if g1 else 0.0, **K.TIMING["i21fb"])


def build_job(kl, ks, cq):
    """The 2 x 128 job with selective saving (shared with run_2x128.py)."""
    cfg = cfg_for(256, kl, ks, cq)
    mem = M.random_mem(16, 256, seed=7)
    j, info = M.job(cfg, K.PROG, mem, tag="scl")
    probe = sorted({c for g in range(16) for c in (16 * g, 16 * g + 15)})
    keep = [f"v(xu{c}.xcl.d)" for c in range(256)]          # CAR D of every column (checker), cheap
    for v in j["vectors"] + [f"v({n}_g{g})" for n in ("ck_car", "ck_tag") for g in range(16)]:
        m = None
        for pre in ("v(bl", "v(blb", "v(f", "v(xu", "v(vref"):
            if v.startswith(pre):
                tail = v[len(pre):].split(".")[0].rstrip(")")
                if tail.isdigit():
                    m = int(tail)
        if m is None or m in probe:
            keep.append(v)
    j["vectors"] = list(dict.fromkeys(keep))
    return cfg, j, info, probe


def main():
    kl, ks, cq = (int(x) for x in sys.argv[1:4]) if len(sys.argv) > 3 else (18, 11, 2)
    os.makedirs(OUT, exist_ok=True)
    cfg, j, info, probe = build_job(kl, ks, cq)
    body = j["body"]
    sha = hashlib.sha256(body.encode()).hexdigest()
    # reference: the 16 x 64 SS contract run (measured: 93 min, peak <= 3.6 GB; full program run: 123 min, 5.55 GB)
    ref = M.job(cfg_for(64, 16, 8, 0, g1=False), K.PROG, M.random_mem(16, 64, seed=7), tag="scl")[0]
    d256, d64 = devices(body), devices(ref["body"])
    ratio = d256 / d64
    t_end_ns = (len(info["ticks"]) + 12) * cfg.tick * 1e9
    stats = {"devices_2x128": d256, "devices_16x64": d64, "ratio": ratio, "saved_vectors": len(j["vectors"]),
             "simulated_ns": t_end_ns, "netlist_sha256": sha, "netlist_bytes": len(body),
             "memory_estimate_GB": {"basis": "16x64 measured: 1.7 GB base, one jump to 5.55 GB (cause not identified)",
                                    "linear_in_devices": round(5.55 * ratio, 1),
                                    "note": "ESTIMATE [E]. ngspice sparse-matrix memory grows at least linearly with "
                                            "devices; the jump mechanism is unknown, so the linear value may be "
                                            "exceeded. Cap the unit at 28 GB on a 32 GB VM and treat an OOM there "
                                            "as a measured infeasibility, not something to extrapolate."},
             "runtime_estimate_h": {"basis": "16x64 SS contract run: 93 min for 30.25 ns",
                                    "linear": round(93 / 60 * ratio * t_end_ns / 30.25, 1),
                                    "superlinear_x1.5": round(1.5 * 93 / 60 * ratio * t_end_ns / 30.25, 1)}}
    conf = {"cfg": {k: (list(v) if isinstance(v, tuple) else v) for k, v in cfg.__dict__.items()},
            "program": [str(p) for p in K.PROG], "probe_columns": probe,
            "derivation": {"k_local": f"{kl}: G1 centre-fed tree 429 ps (schematic wire, scal21) + 431 ps clk->valid - 80 ps "
                                      "inside the window + 100 ps guard -> ceil(880/50) = 18 [A]",
                           "k_sense": f"{ks}: 290 ps (64 columns) + 128 ps extra tree delay (429 - 301) + 100 ps -> 11 [A]",
                           "t_carq": f"{cq}: reduced circuit +51 ps per tick; array 38 ps at 64 columns needs 2 ticks for "
                                     ">= 100 ps (pending the 2-tick reduced result)",
                           "status": "PROPOSED; review with the final timing configuration and the extracted wire C "
                                     "before launch"}}
    json.dump(conf, open(os.path.join(OUT, "config.json"), "w"), indent=1)
    json.dump(stats, open(os.path.join(OUT, "stats.json"), "w"), indent=1)
    open(os.path.join(OUT, "netlist.sha256"), "w").write(sha + "  2x128_body\n")
    cap = 28
    open(os.path.join(OUT, "run_2x128.sh"), "w").write(f"""#!/bin/bash
# 2 x 128 I+ contract run, for the 32 GB machine ONLY. Do not launch before the review (config.json 'status').
# Reproducibility gate (run first, on the target machine):
#   1) python3 scripts/v21/queue/check_env21.py                 (tool / model versions)
#   2) python3 scripts/v21/queue/prep_2x128.py {kl} {ks} {cq}   and compare netlist.sha256 with {sha[:16]}...
#   3) rerun scale_i21fb_16x8_tt_1.2_27_rs into a scratch name and compare with the stored summary (MIGRATION.md)
#   4) rerun scal21 ctrgle_g16 ss 1.08 -40 1 1 ss_1.08_-40 and compare with the stored JSON (tree, 256 columns)
set -e
cd {REPO}
systemd-run --user --unit=v21j-2x128 -p MemoryMax={cap}G -p MemorySwapMax=0 -p Nice=10 --working-directory={REPO} \\
  /bin/bash -c "python3 scripts/v21/queue/run_2x128.py {kl} {ks} {cq} > results/v2.1/queue/prep_2x128/run.log 2>&1"
""")
    os.chmod(os.path.join(OUT, "run_2x128.sh"), 0o755)
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
