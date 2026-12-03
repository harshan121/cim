"""V2.3 circuit audit: flatten the ACTUAL SPICE subcircuits (spice/**) and report, per column unit and per block,
the transistor count, total gate width (area proxy) and every device with W / L, plus the per-SA input loading.

  python3 scripts/v23/audit23.py [subckt ...]   -> results/v2.3/audit_devices.json and a printed table

Area proxies only (count, sum W*L, sum W); no layout exists for the column units.
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SP = os.path.join(REPO, "spice")
OUT = os.path.join(REPO, "results", "v2.3")
MOS = ("sg13_lv_nmos", "sg13_lv_pmos")
UNIT = {"u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15, "m": 1e-3}


def num(s):
    s = s.strip()
    m = re.fullmatch(r"([-+]?[0-9.]+(?:e[-+]?\d+)?)([unpfm]?)", s, re.I)
    if m:
        return float(m.group(1)) * UNIT.get(m.group(2).lower(), 1.0)
    return None


def ev(expr, env):
    e = expr.strip()
    if e.startswith("{") and e.endswith("}"):
        e = e[1:-1]
    v = num(e)
    if v is not None:
        return v
    if e in env:
        return env[e]
    py = re.sub(r"(\w+)\s*>\s*0\s*\?\s*(\w+)\s*:\s*(.+)", r"(\2 if \1 > 0 else \3)", e)
    py = re.sub(r"\b([0-9.]+)u\b", r"(\1e-6)", py)
    return float(eval(py, {}, dict(env)))


def parse():
    subs = {}
    for f in glob.glob(os.path.join(SP, "**", "*.spice"), recursive=True):
        lines, cur = [], None
        for raw in open(f):
            line = raw.split(" $")[0].rstrip() if not raw.lstrip().startswith("*") else ""
            if not line.strip():
                continue
            if line.startswith("+") and lines:
                lines[-1] += " " + line[1:]
            else:
                lines.append(line)
        for line in lines:
            tok = re.findall(r"\S+=\{[^}]*\}|\{[^}]*\}|\S+", line)
            if tok[0].lower() == ".subckt":
                name = tok[1]
                pins = [t for t in tok[2:] if "=" not in t]
                params = {t.split("=")[0]: t.split("=", 1)[1] for t in tok[2:] if "=" in t}
                cur = subs.setdefault(name, {"pins": pins, "params": params, "body": [], "file": os.path.relpath(f, REPO)})
                cur["body"] = []
            elif tok[0].lower() == ".ends":
                cur = None
            elif cur is not None:
                cur["body"].append(tok)
    return subs


def flatten(subs, name, env=None, path="", out=None):
    out = [] if out is None else out
    s = subs[name]
    e = {}
    for k, v in s["params"].items():
        e[k] = ev(v, e) if k not in (env or {}) else env[k]
    e.update(env or {})
    for tok in s["body"]:
        if not tok[0].upper().startswith("X"):
            continue
        args = [t for t in tok[1:] if "=" not in t]
        kw = {t.split("=")[0]: t.split("=", 1)[1] for t in tok[1:] if "=" in t and not t.startswith("mm_ok")}
        model = args[-1]
        if model in MOS:
            w, l = ev(kw.get("w", "0"), e), ev(kw.get("l", "0.13u"), e)
            out.append({"path": path + tok[0], "type": "n" if "nmos" in model else "p", "d": args[0], "g": args[1],
                        "s": args[2], "w_um": round(w * 1e6, 4), "l_um": round(l * 1e6, 4)})
        elif model in subs:
            child = {k: ev(v, e) for k, v in kw.items()}
            flatten(subs, model, child, path + tok[0] + ".", out)
    return out


BLOCKS = {  # column-unit instance prefixes -> block (both I+ and B2 columns)
    "XPRE": "precharge", "XSA1": "SA1", "XSA2": "SA2", "XSA": "SA", "XM": "operand mux (amux21)",
    "XL": "LUT (lut4)", "XC": "carry (carry21)", "XR": "result select (rsel21)", "XRL": "RES dff",
    "XCL": "CAR latch", "XTL": "TAG dff", "XW": "write path (wpath21)", "XOA": "OPA dff", "XOI": "OPA inv",
}


def summarize(devs):
    n = len(devs)
    return {"n_transistors": n, "sum_w_um": round(sum(d["w_um"] for d in devs), 3),
            "sum_wl_um2": round(sum(d["w_um"] * d["l_um"] for d in devs), 4)}


def column(subs, name):
    devs = flatten(subs, name)
    blocks = {}
    for d in devs:
        top = d["path"].split(".")[0]
        b = BLOCKS.get(top, top)
        blocks.setdefault(b, []).append(d)
    return {"total": summarize(devs), "blocks": {b: summarize(v) for b, v in blocks.items()},
            "devices": devs}


def main():
    subs = parse()
    names = sys.argv[1:] or ["col_i21fb", "col_conv21", "sense_amp", "sense_amp_skew_n", "sense_amp_skew_p",
                             "sram6t", "sram6t_split", "precharge", "wldrv2", "dff", "lut4", "carry21", "rsel21",
                             "amux21", "wpath21", "carry_latch21", "vref_tap", "cbuf", "cbufi"]
    res = {}
    for n in names:
        if n in subs:
            res[n] = column(subs, n)
            res[n]["file"] = subs[n]["file"]
            res[n]["pins"] = subs[n]["pins"]
            res[n]["params"] = subs[n]["params"]
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, "audit_devices.json"), "w"), indent=1)
    for n, r in res.items():
        print(f"{n:18s} {r['file']:36s} T={r['total']['n_transistors']:4d}  sumW={r['total']['sum_w_um']:8.2f} um"
              f"  sumWL={r['total']['sum_wl_um2']:.3f} um2")
        if n.startswith("col_"):
            for b, v in r["blocks"].items():
                print(f"      {b:24s} T={v['n_transistors']:4d}  sumW={v['sum_w_um']:7.2f}")


if __name__ == "__main__":
    main()
