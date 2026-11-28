"""Physically grounded cost model for V2 programs.

Inputs: a characterization table (JSON, e.g. characterization/sg13g2_v2.json,
written by scripts/v2/characterize_v2.py from transistor-level simulation) and
the statistics of a cim.v2.Machine run. The table is replaceable: post-layout
or silicon numbers in the same format can be dropped in.

Energy of one hardware cycle class k for an array with C columns:
    E_k(C) = C * e_col_k                     per-column rails (precharge/bitlines,
                                             sense amps, column logic, write drivers)
           + (C / C_ref) * e_wl_k            wordline (load proportional to C,
                                             measured on a C_ref-column row)
           + e_ctl_k                         shared control buffers + decoders
Each term carries a provenance label:
    measured        directly simulated on the characterized array
    scaled          linear scaling of a measured term to another column count
    not_characterized   reported as a count only (no energy)
Latency is the controller schedule (ticks x tick length) per cycle class, plus the
command overhead (accept/decode/response). Leakage is the measured standby power
per cell and per column unit multiplied by the run time.
"""
import json

from .isa import cycles as cycle_classes

CLASSES = ("compute2", "compute1", "sense0", "latch", "write")   # + "write_masked" if characterized


class CostModel:
    def __init__(self, table):
        self.t = table
        self.meta = table["metadata"]
        self.c_ref = table["metadata"]["wordline_columns"]

    @classmethod
    def load(cls, path):
        with open(path) as f:
            return cls(json.load(f))

    def class_energy(self, k, cols):
        e = self.t["cycle_classes"][k]["energy_fJ"]
        col = cols * e["per_column"]
        wl = (cols / self.c_ref) * e["wordline_row"]
        ctl = e["shared_control"]
        return {"per_column_total": col, "wordline": wl, "shared_control": ctl,
                "total": col + wl + ctl,
                "provenance": {"per_column_total": "measured" if cols == self.meta["array_cols"] else "scaled",
                               "wordline": "measured" if cols == self.c_ref else "scaled",
                               "shared_control": "measured"}}

    def class_latency_ns(self, k):
        return self.t["cycle_classes"][k]["latency_ns"]

    def estimate(self, machine, banks_active=None):
        """Energy / latency estimate for everything a Machine executed (its stats)."""
        st = machine.stats
        cols, rows = machine.cols, machine.rows
        nb = banks_active or len(machine.banks)
        out = {"energy_fJ": {}, "latency_ns": 0.0, "cycles": {}, "provenance": {}}
        tot = 0.0
        counts = {k: st["cycles_" + k] for k in CLASSES}
        # writes are characterized unmasked and masked (half-selected columns) separately;
        # bank-lockstep execution counts each cycle once per bank
        if "write_masked" in self.t["cycle_classes"]:
            nm = st["masked_write_cycles"]
            counts["write_masked"] = nm
            counts["write"] -= nm
        for k, n in counts.items():
            out["cycles"][k] = n
            if not n:
                continue
            ce = self.class_energy(k, cols)
            e = n * ce["total"] * nb
            out["energy_fJ"][k] = e
            out["provenance"][k] = ce["provenance"]
            tot += e
            out["latency_ns"] += n * self.class_latency_ns(k)
        out["latency_ns"] += st["instructions"] * self.t["timing"]["command_overhead_ns"]
        lk = self.t["leakage"]
        p_leak = nb * (rows * cols * lk["per_cell_nW"] + cols * lk["per_column_unit_nW"])   # nW
        out["leakage_fJ"] = p_leak * out["latency_ns"] * 1e-3      # nW x ns = 1e-18 J = 1e-3 fJ
        out["dynamic_fJ"] = tot
        out["total_fJ"] = tot + out["leakage_fJ"]
        out["per_lane_fJ"] = out["total_fJ"] / (cols * nb)
        out["not_characterized"] = {
            "data_in_bits": st["data_in_bits"], "data_out_bits": st["data_out_bits"],
            "reduction_ops": st["reduction_ops"], "lane_moves": st["lane_moves"],
            "note": "I/O transfer, the shared accumulator and host-side lane moves have no "
                    "transistor-level model; their cost is reported as counts only"}
        out["scope"] = self.t["scope"]
        out["metadata"] = self.meta
        return out


def program_cycles(program):
    """Cycle-class histogram of a list of instructions (without executing them)."""
    h = {k: 0 for k in CLASSES}
    for ins in program:
        for c in cycle_classes(ins):
            h[c] += 1
    return h
