"""Optional circuit-derived cost model (V1).

Consumes per-operation measurements produced by `make characterize`
(characterization/*.json, measured with SG13G2 SPICE) and applies them to a V0
execution trace. Architectural event counters (cim.bank) are not changed. This
module produces a separate, labelled physical estimate.

Rules
- Costs are per column per instruction cycle, averaged over the measured data
  patterns. Array cost = per-column cost x number of columns. That scaling is an
  assumption: wordline-driver energy was measured with 4 columns per wordline.
- An operation with no measurement is reported in `unavailable` and contributes
  nothing. It is never estimated.
- Latency = number of fixed-length control cycles x cycle time. The cycle time is
  the one used in the measurement schedule, not a minimised clock period.
"""
import json

# trace op name -> characterised operation key
OP_KEY = {
    "READ": "READ",
    "LOGIC.AND": "LOGIC_2ROW", "LOGIC.OR": "LOGIC_2ROW", "LOGIC.NOR": "LOGIC_2ROW",
    "LOGIC.NAND": "LOGIC_2ROW", "LOGIC.XOR": "LOGIC_2ROW", "LOGIC.XNOR": "LOGIC_2ROW",
    "LOGIC.NOT": "LOGIC_1ROW", "LOGIC.PASS": "LOGIC_1ROW",
    "ADD_BIT": "ADD_BIT", "CLEAR_CARRY": "CLEAR_CARRY",
    "SET_TAG": "SET_TAG", "CLEAR_TAG": "CLEAR_TAG", "SET_ALL_TAGS": "SET_ALL_TAGS",
    "WRITE_RESULT": "WRITE_RESULT", "MASKED_WRITE_RESULT": "MASKED_WRITE_RESULT",
    "WRITE": "WRITE",
}
# instructions that take more than one circuit cycle
EXPANDS = {"COPY": ["READ", "WRITE_RESULT"]}


class CostModel:
    def __init__(self, data):
        self.data = data
        self.ops = data["ops"]
        self.cycle_ns = data["cycle_ns"]
        self.conditions = data["conditions"]

    @classmethod
    def load(cls, path):
        with open(path) as f:
            return cls(json.load(f))

    def keys_for(self, trace_op):
        if trace_op in EXPANDS:
            return EXPANDS[trace_op]
        return [OP_KEY.get(trace_op, trace_op)]

    def estimate(self, bank):
        """Physical estimate for everything recorded in bank.trace (needs CIMBank(trace=True))."""
        if not bank.tracing:
            raise ValueError("cost estimation needs a bank created with trace=True")
        cols = bank.cols
        per_op, rails, unavailable = {}, {}, {}
        cycles = 0
        for e in bank.trace:
            for key in self.keys_for(e["op"]):
                m = self.ops.get(key)
                if m is None or m.get("status") != "measured":
                    unavailable[key] = unavailable.get(key, 0) + 1
                    continue
                cycles += 1
                d = per_op.setdefault(key, {"count": 0, "energy_fJ": 0.0})
                d["count"] += 1
                d["energy_fJ"] += m["energy_fJ_per_col"]["total"] * cols
                for r, v in m["energy_fJ_per_col"].items():
                    if r != "total":
                        rails[r] = rails.get(r, 0.0) + v * cols
        total = sum(d["energy_fJ"] for d in per_op.values())
        return {
            "kind": "physical estimate (SPICE-characterised)", "source": self.conditions,
            "columns": cols, "cycles": cycles, "latency_ns": cycles * self.cycle_ns,
            "energy_fJ": total, "energy_fJ_per_column": total / cols if cols else 0.0,
            "energy_by_rail_fJ": rails, "energy_by_op": per_op, "unavailable": unavailable,
            "complete": not unavailable,
        }
