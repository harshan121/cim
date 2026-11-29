"""Transistor and gate count of SPICE subcircuits (flattened through the project netlists).

  python3 count_devices.py column_unit_v2 column_unit_v2s column_unit_v2d column_unit_v2r
Prints per subcircuit: MOSFETs (flattened), total gate width (um), and the per-block breakdown.
"""
import glob
import os
import re
import sys
import functools

SP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "spice")
DEV = ("sg13_lv_nmos", "sg13_lv_pmos", "sg13_hv_nmos", "sg13_hv_pmos")


def parse():
    subs = {}
    for f in glob.glob(os.path.join(SP, "**", "*.spice"), recursive=True):
        txt = open(f).read()
        txt = re.sub(r"\n\+", " ", txt)
        for m in re.finditer(r"^\.subckt\s+(\S+)(.*?)^\.ends", txt, re.S | re.M | re.I):
            name, body = m.group(1), m.group(2)
            hdr = body.split("\n", 1)[0]
            defaults = dict(re.findall(r"(\w+)=([\w.{}]+)", hdr))
            lines = [l.split("*", 1)[0].strip() for l in body.split("\n")[1:]]
            subs.setdefault(name, (defaults, [l for l in lines if l.startswith(("X", "x"))]))
    return subs


SUBS = parse()


def val(v, env):
    v = v.strip("{}")
    v = env.get(v, v)
    try:
        return float(str(v).rstrip("u")) if str(v).endswith("u") or re.match(r"^[\d.]+$", str(v)) else None
    except ValueError:
        return None


@functools.lru_cache(None)
def count(name):
    """-> (devices, total_width_um, {child: n})"""
    defaults, lines = SUBS[name]
    n, wsum, kids = 0, 0.0, {}
    for l in lines:
        tok = l.split()
        params = dict(re.findall(r"(\w+)=([\w.{}?:>*\- ]+?)(?=\s+\w+=|$)", l))
        model = next((t for t in tok if t in DEV), None)
        if model:
            n += 1
            w = params.get("w", "0")
            wv = val(w, defaults) if "{" in w or w.endswith("u") else None
            if wv is None:                       # parameter expression: use subckt default when simple
                key = w.strip("{}").split()[0]
                wv = val(defaults.get(key, "0"), {}) or 0.0
            wsum += wv
            continue
        sub = next((t for t in tok[1:] if t in SUBS), None)
        if sub:
            c = count(sub)
            n += c[0]
            wsum += c[1]
            kids[sub] = kids.get(sub, 0) + 1
    return n, wsum, kids


if __name__ == "__main__":
    for s in sys.argv[1:]:
        n, w, kids = count(s)
        print(f"{s}: {n} MOSFETs, total W {w:.1f} um; blocks {kids}")
