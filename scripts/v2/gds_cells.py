"""Footprints of IHP SG13G2 SRAM reference cells from the foundry GDS (hierarchical bbox).

Reads a libs.ref/sg13g2_sram GDS, resolves SREF/AREF placements with their transforms
(reflection, 90-degree rotations, magnification ignored) and reports the bounding box of
the drawn geometry of selected structures, plus their transistor count from the matching
CDL. Used to calibrate peripheral area estimates (extracted, not estimated); the bbox of
a periphery leaf cell includes its share of routing and wells.

  python3 gds_cells.py [macro]   -> characterization/sg13g2_sram_cells.json
"""
import json
import math
import os
import re
import struct
import sys
import functools

PDK = os.path.expanduser(os.environ.get("PDK_ROOT", "~/eda/IHP-Open-PDK"))
LIB = os.path.join(PDK, "ihp-sg13g2", "libs.ref", "sg13g2_sram")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "characterization", "sg13g2_sram_cells.json")
PATTERNS = ["BITKIT_CELL", "BITKIT_16x2_SRAM", "DFPQD_MSAFFX2", "WLDRVX4", "WLDRV16X4", "BLDRV", "COLDRV13X4",
            "ROWDEC", "ROWREG", "CTRL", "COLCTRL", "DEC04", "CBUF", "LHPQX2", "DFNQX2", "INVX2", "NAND2X2"]


def records(path):
    with open(path, "rb") as f:
        while True:
            h = f.read(4)
            if len(h) < 4:
                return
            n, rt, _ = struct.unpack(">HBB", h)
            if n < 4:
                return
            yield rt, f.read(n - 4)


def real8(b):
    s = -1 if b[0] & 0x80 else 1
    return s * int.from_bytes(b[1:8], "big") / 2 ** 56 * 16 ** ((b[0] & 0x7f) - 64)


def scan(path):
    geo, refs, cur, el, unit = {}, {}, None, None, 1e-9
    for rt, d in records(path):
        if rt == 0x03:
            unit = real8(d[8:16])
        elif rt == 0x06:
            cur = d.rstrip(b"\0").decode()
            geo[cur], refs[cur] = [], []
        elif rt in (0x08, 0x09, 0x0A, 0x0B):          # BOUNDARY PATH SREF AREF
            el = {"t": rt, "refl": 0, "ang": 0.0, "cr": (1, 1)}
        elif rt == 0x12 and el is not None:
            el["name"] = d.rstrip(b"\0").decode()
        elif rt == 0x1A and el is not None:
            el["refl"] = (struct.unpack(">H", d)[0] >> 15) & 1
        elif rt == 0x1C and el is not None:
            el["ang"] = real8(d)
        elif rt == 0x13 and el is not None:
            el["cr"] = struct.unpack(">hh", d)
        elif rt == 0x10 and el is not None:
            el["xy"] = struct.unpack(">%di" % (len(d) // 4), d)
        elif rt == 0x11 and el is not None:
            if el["t"] in (0x08, 0x09):
                xs, ys = el["xy"][0::2], el["xy"][1::2]
                geo[cur].append((min(xs), min(ys), max(xs), max(ys)))
            else:
                refs[cur].append(el)
            el = None
    return geo, refs, unit


def transform(box, el):
    pts = [(box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])]
    out = []
    a = math.radians(el["ang"])
    for x, y in pts:
        if el["refl"]:
            y = -y
        x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
        out.append((x, y))
    xs, ys = [p[0] for p in out], [p[1] for p in out]
    return min(xs), min(ys), max(xs), max(ys)


def make_bbox(geo, refs):
    @functools.lru_cache(None)
    def bbox(s):
        bs = list(geo.get(s, []))
        for el in refs.get(s, []):
            cb = bbox(el["name"])
            if cb is None:
                continue
            tb = transform(cb, el)
            xy = el["xy"]
            if el["t"] == 0x0B:                     # AREF: origin, col corner, row corner
                c, r = el["cr"]
                ox, oy = xy[0], xy[1]
                cx, cy = (xy[2] - ox) / c, (xy[3] - oy) / c
                rx, ry = (xy[4] - ox) / r, (xy[5] - oy) / r
                corners = [(ox, oy), (ox + (c - 1) * cx + (r - 1) * rx, oy + (c - 1) * cy + (r - 1) * ry)]
                for px, py in corners:
                    bs.append((tb[0] + px, tb[1] + py, tb[2] + px, tb[3] + py))
            else:
                bs.append((tb[0] + xy[0], tb[1] + xy[1], tb[2] + xy[0], tb[3] + xy[1]))
        if not bs:
            return None
        return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))
    return bbox


def cdl_counts(path):
    s = open(path).read()
    subs = {}
    for m in re.finditer(r"\.SUBCKT (\S+)(.*?)\.ENDS", s, re.S):
        body = m.group(2)
        mos = len(re.findall(r"^M\S+", body, re.M))
        inst = re.findall(r"^X\S+ .*?/ (\S+)", body, re.M | re.S)
        subs[m.group(1)] = (mos, inst)

    @functools.lru_cache(None)
    def total(n):
        if n not in subs:
            return 0
        mos, inst = subs[n]
        return mos + sum(total(i) for i in inst)
    return total, subs


def main(macro="RM_IHPSG13_1P_1024x64_c2_bm_bist"):
    geo, refs, unit = scan(os.path.join(LIB, "gds", macro + ".gds"))
    bbox = make_bbox(geo, refs)
    um = unit * 1e6
    total, subs = cdl_counts(os.path.join(LIB, "cdl", macro + ".cdl"))
    out = {"macro": macro, "provenance": "extracted from foundry GDS (bounding box of drawn geometry) and CDL",
           "cells": {}}
    for s in sorted(geo):
        if not any(p in s for p in PATTERNS):
            continue
        b = bbox(s)
        if b is None:
            continue
        w, h = (b[2] - b[0]) * um, (b[3] - b[1]) * um
        # CDL names differ in prefix (RM_IHPSG13_1024x64_c2_1P_X vs RM_IHPSG13_1P_X); match by suffix
        suf = s.split("_1P_")[-1] if "_1P_" in s else s
        cand = [n for n in subs if n.endswith(suf) or n == s]
        tr = total(cand[0]) if cand else None
        out["cells"][s] = {"w_um": round(w, 3), "h_um": round(h, 3), "area_um2": round(w * h, 2),
                           "transistors": tr, "um2_per_transistor": round(w * h / tr, 2) if tr else None}
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1)
    for k, v in out["cells"].items():
        print(f"{k:45s} {v['w_um']:8.2f} x {v['h_um']:8.2f}  {v['area_um2']:10.1f} um2  T={v['transistors']}  "
              f"{v['um2_per_transistor']} um2/T")


if __name__ == "__main__":
    main(*sys.argv[1:])
