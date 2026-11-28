"""Shared setup for the V2 SPICE experiments (scripts/v2/*).

Adds scripts/ (simlib, column_tb) and the repo root (cim) to sys.path, and
defines the V2 result locations and the worker limit.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
REPO = os.path.dirname(SCRIPTS)
for p in (SCRIPTS, REPO):
    if p not in sys.path:
        sys.path.insert(0, p)

import simlib as S   # noqa: E402

RESULTS = os.path.join(REPO, "results", "v2")
PLOTS = os.path.join(RESULTS, "plots")
CHAR = os.path.join(REPO, "characterization")
WORKERS = int(os.environ.get("CIM_WORKERS", 8))
LEVEL = os.environ.get("CIM_LEVEL", "standard")      # quick | standard | extended


def run_many(jobs):
    return S.run_many(jobs, workers=min(WORKERS, max(1, len(jobs))))


def run_eval(jobs, fn, chunk=None):
    """Run jobs in chunks and reduce each waveform with fn(i, w) right away, so that at most
    one chunk of waveforms is in memory (long array programs are ~100 MB each)."""
    chunk = chunk or max(1, WORKERS)
    out = []
    for k in range(0, len(jobs), chunk):
        ws = run_many(jobs[k:k + chunk])
        out += [fn(k + i, w) for i, w in enumerate(ws)]
        del ws
    return out


def save(name, obj):
    os.makedirs(RESULTS, exist_ok=True)
    path = os.path.join(RESULTS, name)
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, sort_keys=True, default=float)
    return path


def load(name):
    with open(os.path.join(RESULTS, name)) as f:
        return json.load(f)


def plots():
    os.makedirs(PLOTS, exist_ok=True)
    return PLOTS
