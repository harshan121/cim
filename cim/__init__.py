"""Reconfigurable Compute-in-Memory, V0 functional model (bit-accurate, not cycle-accurate)."""
from .array import MemoryArray
from .bank import CIMBank, COUNTER_DEFS
from . import encoding, isa, kernels

__all__ = ["MemoryArray", "CIMBank", "COUNTER_DEFS", "encoding", "isa", "kernels"]
