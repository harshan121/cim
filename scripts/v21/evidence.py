"""V2.1 evidence retention: run ngspice jobs keeping the generated netlist, the simulator log, the
raw wrdata output (compressed) and the reduced summary, so that every V2.1 claim has inspectable
raw evidence (results/v2.1/evidence/<name>/).

  run_keep(jobs, names, reduce=None, signals=None, workers=None)
     jobs     list of simlib.run kwargs
     names    evidence directory names
     reduce   optional f(i, waveform_dict) -> json-serializable summary
     signals  optional predicate(name) -> keep this vector in waveforms.npz (default: all)
"""
import gzip
import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "v2"))
import simlib as S                                     # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
EVID = os.path.join(REPO, "results", "v2.1", "evidence")


def _safe(k):
    return k.replace("(", "_").replace(")", "").replace(".", "_").replace("#", "_")


def save(name, w, summary=None, signals=None, meta=None):
    d = os.path.join(EVID, name)
    os.makedirs(d, exist_ok=True)
    src = w.get("__dir__")
    if src:
        for f in ("tb.sp", "ngspice.log"):
            if os.path.exists(os.path.join(src, f)):
                shutil.copy2(os.path.join(src, f), os.path.join(d, f))
        shutil.rmtree(src, ignore_errors=True)
    keep = {k: np.asarray(v, dtype=np.float32) for k, v in w.items()
            if k != "__dir__" and (signals is None or k == "time" or signals(k))}
    np.savez_compressed(os.path.join(d, "waveforms.npz"), **{_safe(k): v for k, v in keep.items()})
    with open(os.path.join(d, "signals.json"), "w") as f:
        json.dump({_safe(k): k for k in keep}, f, indent=0)
    if summary is not None:
        with open(os.path.join(d, "summary.json"), "w") as f:
            json.dump(summary, f, indent=1, default=float)
    if meta is not None:
        with open(os.path.join(d, "meta.json"), "w") as f:
            json.dump(meta, f, indent=1, default=str)
    return d


def run_keep(jobs, names, reduce=None, signals=None, workers=None, metas=None):
    workers = workers or int(os.environ.get("CIM_WORKERS", "2"))
    out = [None] * len(jobs)

    def one(i):
        w = S.run(**dict(jobs[i], keep=True))
        s = reduce(i, w) if reduce else None
        save(names[i], w, s, signals, metas[i] if metas else None)
        out[i] = s
        return s
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, range(len(jobs))))
    return out
