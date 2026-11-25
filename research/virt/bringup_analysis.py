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

**Value-equality is a heuristic, not proven dataflow.** The event stream is
`(pc, addr, value)` only — it carries no register-level taint — so a store of a
value equal to an earlier SMN read is only *evidence* that the read's value was
stored, never proof. When a stored value could have come from more than one SMN
read (two addresses returned the same value), the attribution is **ambiguous**
and no address is credited with a unique identity: such addresses are reported
with role `ambiguous` and `ambiguous: true`, and every attribution carries
`attribution: "value_match_heuristic"`. Proven dataflow would need taint
tracking in the harness; until then a classification is an experiment
assumption, and ambiguous ones are not even that.

It holds no firmware and makes no hardware claim.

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
    stored: bool = False                 # a value-equal store was seen (heuristic)
    store_pc: int | None = None
    consumed_pcs: set = field(default_factory=set)
    ambiguous_store: bool = False        # the store value was shared by >1 SMN addr
    ambiguous_consume: bool = False      # the load could not be uniquely attributed


# A value seen this many times or more from one SMN address, with no store in
# between, reads as an in-place poll (a gate) rather than a one-shot identity read.
POLL_THRESHOLD = 3


class SmnConsumptionClassifier:
    """Classify each SMN address as stored_identity / polled_gate / stored_unread
    / read_once_unused / ambiguous, from a (pc, addr, value) event stream.

    Feed events in execution order:
      smn_read(pc, addr, value) - the ROM read `value` from SMN `addr` at `pc`.
      mem_write(pc, dst, value) - a store of `value` to local memory `dst`.
      mem_read(pc, src)         - a load from local memory `src`.
    Then call classify(). All store/consume links are value-equality heuristics
    (see the module docstring); ambiguity is preserved, never resolved by picking
    an arbitrary producer.
    """

    def __init__(self) -> None:
        self._smn: dict[int, _SmnState] = {}
        # Value-match index (heuristic, NOT dataflow): a nonzero SMN-read value ->
        # the set of SMN addrs that have produced it.
        self._value_to_smn: dict[int, set] = {}
        # local mem addr -> frozenset of SMN addrs whose value it may hold. A set
        # with >1 member means the slot's origin is ambiguous.
        self._mem_holds: dict[int, frozenset] = {}

    def smn_read(self, pc: int, addr: int, value: int) -> None:
        st = self._smn.setdefault(addr, _SmnState())
        st.reads += 1
        if st.first_pc is None:
            st.first_pc = pc
        st.distinct_read_pcs.add(pc)
        st.last_value = value
        # Zero is too common to attribute to any producer, so it is read but never
        # value-linked through memory.
        if value != 0:
            self._value_to_smn.setdefault(value, set()).add(addr)

    def mem_write(self, pc: int, dst: int, value: int) -> None:
        producers = self._value_to_smn.get(value) if value != 0 else None
        if producers:
            holders = frozenset(producers)
            self._mem_holds[dst] = holders
            ambiguous = len(holders) > 1    # same value from >1 SMN addr => ambiguous
            for addr in holders:
                st = self._smn[addr]
                st.stored = True
                if st.store_pc is None:
                    st.store_pc = pc
                if ambiguous:
                    st.ambiguous_store = True
        else:
            # Overwritten with an untracked value (incl. 0): the slot no longer
            # mirrors any SMN read, so drop the stale match.
            self._mem_holds.pop(dst, None)

    def mem_read(self, pc: int, src: int) -> None:
        holders = self._mem_holds.get(src)
        if not holders:
            return
        ambiguous = len(holders) > 1
        for addr in holders:
            st = self._smn[addr]
            st.consumed_pcs.add(pc)
            if ambiguous:
                st.ambiguous_consume = True

    def classify(self) -> dict:
        out: dict[int, dict] = {}
        for addr, st in self._smn.items():
            ambiguous = st.ambiguous_store or st.ambiguous_consume
            if ambiguous:
                role = "ambiguous"          # cannot distinguish producers from this stream
            elif st.stored and st.consumed_pcs:
                role = "stored_identity"
            elif st.stored:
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
                "attribution": "value_match_heuristic",   # never proven dataflow
                "ambiguous": ambiguous,
                "ambiguous_zero": st.last_value == 0 and not st.stored,
            }
        return out
