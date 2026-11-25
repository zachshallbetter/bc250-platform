"""Analysis engine for the Robin pre-flash 'smallest next experiment' (#183/#176).

The open question blocking the SMN config/fuse block (ROBIN-BRINGUP-REGISTERS.md
P2) is: for each SMN read the mask ROM issues before flash, is the value used as
a **stored identity** (read once, written into a struct, consumed later) or as a
**polled gate** (read repeatedly in place until a bit settles)? The answer
chooses the device model: an identity read needs a plausible value; a gate needs
a settling model.

This module classifies that from an execution event stream, so the ROM-gated
experiment reduces to: run the stock ROM with the P1/P5 device models wired in,
feed every SMN read, memory write and memory read here, and read the verdict.
It holds no firmware and makes no hardware claim; it only organises observed
events. A classification is an experiment assumption until a real run produces
the stream.

SPDX-License-Identifier: GPL-3.0-or-later
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class _SmnState:
    reads: int = 0
    first_pc: int | None = None
    distinct_read_pcs: set = field(default_factory=set)
    last_value: int | None = None
    stored_at: set = field(default_factory=set)   # memory addresses holding this read's value
    store_pc: int | None = None
    consumed_pcs: set = field(default_factory=set)


# A value seen this many times or more from one SMN address, with no store in
# between, reads as an in-place poll (a gate) rather than a one-shot identity read.
POLL_THRESHOLD = 3


class SmnConsumptionClassifier:
    """Classify each SMN address as a stored identity, a polled gate, or unused.

    Feed events in execution order:
      smn_read(pc, addr, value) - the ROM read `value` from SMN `addr` at `pc`.
      mem_write(pc, dst, value) - a store of `value` to local memory `dst`.
      mem_read(pc, src)         - a load from local memory `src`.
    Then call classify().
    """

    def __init__(self) -> None:
        self._smn: dict[int, _SmnState] = {}
        # Reverse index: a recently-read SMN value -> the SMN addrs that produced it.
        self._value_to_smn: dict[int, set] = {}
        # local mem addr -> smn addr whose value it currently holds.
        self._mem_holds: dict[int, int] = {}

    def smn_read(self, pc: int, addr: int, value: int) -> None:
        st = self._smn.setdefault(addr, _SmnState())
        st.reads += 1
        if st.first_pc is None:
            st.first_pc = pc
        st.distinct_read_pcs.add(pc)
        st.last_value = value
        # Only distinctive (nonzero) values can be tracked through memory; 0 is
        # ambiguous (too many sources), so it is read but not value-linked.
        if value != 0:
            self._value_to_smn.setdefault(value, set()).add(addr)

    def mem_write(self, pc: int, dst: int, value: int) -> None:
        producers = self._value_to_smn.get(value)
        if producers:
            # Attribute the store to the SMN read(s) that produced this value.
            for addr in producers:
                st = self._smn[addr]
                st.stored_at.add(dst)
                if st.store_pc is None:
                    st.store_pc = pc
            self._mem_holds[dst] = next(iter(producers))
        else:
            # dst now holds an unrelated value; it no longer mirrors an SMN read.
            self._mem_holds.pop(dst, None)

    def mem_read(self, pc: int, src: int) -> None:
        addr = self._mem_holds.get(src)
        if addr is not None:
            self._smn[addr].consumed_pcs.add(pc)

    def classify(self) -> dict:
        out: dict[int, dict] = {}
        for addr, st in self._smn.items():
            if st.stored_at and st.consumed_pcs:
                role = "stored_identity"
            elif st.stored_at:
                role = "stored_unread"
            elif st.reads >= POLL_THRESHOLD and len(st.distinct_read_pcs) <= 2:
                role = "polled_gate"
            else:
                role = "read_once_unused"
            out[addr] = {
                "role": role,
                "reads": st.reads,
                "store_pc": st.store_pc,
                "consume_pcs": sorted(st.consumed_pcs),
                "ambiguous_zero": st.last_value == 0 and not st.stored_at,
            }
        return out
