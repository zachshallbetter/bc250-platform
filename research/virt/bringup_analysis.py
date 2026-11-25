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

`RegisterTaintTracker` (below) is that register-level dataflow companion. It is
fed per retired instruction by the ROM harness and follows each SMN read's
destination register through moves, ALU ops, stores, reloads, compares and
conditional branches, so it classifies SMN reads even when every read returns 0
(where value matching cannot link anything). It over-approximates: ALU results
inherit the union of their source taints, and a conditional instruction merges
taint instead of replacing it, because the tracker does not evaluate conditions.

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


@dataclass
class _TaintState:
    reads: int = 0
    read_pcs: set = field(default_factory=set)
    store_sites: list = field(default_factory=list)    # (pc, dst) non-stack RAM stores
    io_write_sites: list = field(default_factory=list) # (pc, dst) writes to MMIO/SMN
    consume_pcs: set = field(default_factory=set)      # reloads of a non-stack slot
    spill_pcs: set = field(default_factory=set)        # stack stores (sp-based/push)
    reload_pcs: set = field(default_factory=set)       # reloads of a stack slot
    compare_pcs: set = field(default_factory=set)      # flag-setting use
    branch_pcs: set = field(default_factory=set)       # conditional branch on it


_EMPTY = frozenset()


class RegisterTaintTracker:
    """Instruction-level dataflow for SMN reads, independent of read values.

    The harness reports each retired instruction as one abstract operation:
      load(pc, [(reg, (kind, addr)), ...])  kind is "smn", "mem" or "other"
      store(pc, [(reg, (kind, dst)), ...], stack)  kind "mem" (RAM) or an I/O
                                            kind; stack: base was sp / push
      alu(pc, srcs, dsts, reads_flags=, writes_flags=, conditional=, is_branch=)
    Registers are architectural numbers (0-15). An SMN load taints its
    destination register with that SMN address; taint then flows as described
    in the module docstring. Stack spills propagate taint but are reported apart
    from struct stores, so a push/pop of a read value is not mistaken for a
    stored identity. A write of a tainted value to MMIO/SMN is recorded as an
    I/O write (read-modify-write when it targets the address that was read),
    never as a stored identity.
    """

    def __init__(self) -> None:
        self._reg: dict[int, frozenset] = {}
        self._flags: frozenset = _EMPTY
        self._mem: dict[int, tuple] = {}            # addr -> (taint, stack)
        self._smn: dict[int, _TaintState] = {}

    def _st(self, addr: int) -> _TaintState:
        return self._smn.setdefault(addr, _TaintState())

    def _set(self, reg: int, taint: frozenset) -> None:
        if taint:
            self._reg[reg] = taint
        else:
            self._reg.pop(reg, None)

    def load(self, pc: int, pairs) -> None:
        for reg, (kind, addr) in pairs:
            if kind == "smn":
                st = self._st(addr)
                st.reads += 1
                st.read_pcs.add(pc)
                self._set(reg, frozenset({addr}))
            elif kind == "mem" and addr in self._mem:
                taint, stack = self._mem[addr]
                self._set(reg, taint)
                for a in taint:
                    (self._st(a).reload_pcs if stack else self._st(a).consume_pcs).add(pc)
            else:
                self._set(reg, _EMPTY)

    def store(self, pc: int, pairs, stack: bool) -> None:
        for reg, (kind, dst) in pairs:
            taint = self._reg.get(reg, _EMPTY)
            if kind != "mem":
                for a in taint:
                    self._st(a).io_write_sites.append((pc, dst))
                continue
            if not taint:
                self._mem.pop(dst, None)
                continue
            self._mem[dst] = (taint, stack)
            for a in taint:
                st = self._st(a)
                if stack:
                    st.spill_pcs.add(pc)
                else:
                    st.store_sites.append((pc, dst))

    def alu(self, pc: int, srcs, dsts, *, reads_flags: bool, writes_flags: bool,
            conditional: bool, is_branch: bool) -> None:
        taint = frozenset().union(*(self._reg.get(r, _EMPTY) for r in srcs))
        if is_branch:
            for a in taint | (self._flags if reads_flags else _EMPTY):
                self._st(a).branch_pcs.add(pc)
        if writes_flags:
            self._flags = (self._flags | taint) if conditional else taint
            for a in taint:
                self._st(a).compare_pcs.add(pc)
        for d in dsts:
            self._set(d, (self._reg.get(d, _EMPTY) | taint) if conditional else taint)

    def classify(self) -> dict:
        out: dict[int, dict] = {}
        for addr, st in self._smn.items():
            if st.consume_pcs:
                role = "stored_identity"
            elif st.store_sites:
                role = "stored_unread"
            elif st.branch_pcs and st.reads >= POLL_THRESHOLD and len(st.read_pcs) <= 2:
                role = "polled_gate"
            elif any(dst == addr for _, dst in st.io_write_sites):
                role = "read_modify_write"
            elif st.io_write_sites:
                role = "forwarded_to_io"
            elif st.branch_pcs:
                role = "tested_once"
            else:
                role = "read_unused"
            out[addr] = {
                "role": role,
                "reads": st.reads,
                "read_pcs": sorted(st.read_pcs),
                "store_sites": sorted(set(st.store_sites)),
                "io_write_sites": sorted(set(st.io_write_sites)),
                "consume_pcs": sorted(st.consume_pcs),
                "spill_pcs": sorted(st.spill_pcs),
                "reload_pcs": sorted(st.reload_pcs),
                "compare_pcs": sorted(st.compare_pcs),
                "branch_pcs": sorted(st.branch_pcs),
                "attribution": "register_dataflow_overapprox",
            }
        return out
