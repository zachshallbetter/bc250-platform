"""Robin pre-flash bring-up device models (VIRT-014 / #183).

Dependency-free, firmware-free building blocks for the registers the mask ROM
polls on the way to its first flash read. Each model implements a device
*contract* that is `code_found` from the recorded ROM instruction sequences
(PR #181), i.e. the behaviour the ROM's own loop requires — NOT a guessed
hardware response. Models whose return *values* are unknown (the SMN
config/fuse block) are deliberately left out: they are `hypothesis`-grade and
blocked on evidence (see ROBIN-BRINGUP-REGISTERS.md).

Scope of what these models establish:
- They reproduce the *control-flow contract* each register imposes on the ROM
  (wait-for-value, wait-for-set, wait-for-clear), and the polarity conflict
  that makes blanket bit-forcing impossible.
- They do NOT establish the register's silicon semantics, and running them
  against the actual ROM to confirm they advance it is ROM-gated (the ROM is
  not in this workspace). Until that run exists, "the ROM advances past X under
  model M" stays an experiment assumption.

Grades follow ROBIN-BRINGUP-REGISTERS.md. No firmware byte, key or payload is
read or stored here.

SPDX-License-Identifier: GPL-3.0-or-later
"""
from __future__ import annotations

from dataclasses import dataclass, field

BIT0 = 0x1


class HangDetected(Exception):
    """A poll loop exceeded its budget without its condition becoming true.

    Represents a device that never satisfies the ROM's wait (a stuck clock, a
    command that never completes). The real early-init stall (an unmodeled
    0x03200420 reading 0 forever) is exactly this condition.
    """


@dataclass
class FreeRunningCounter:
    """Model of the 0x03200420 counter the ROM polls at PC 0xffff012c.

    ROM contract (`code_found`, PR #181 R4):
        ldr r2, [0x03200420]; cmp r2, #0x4b0; bls  -> loop while value <= 0x4b0
    i.e. a wait-for-value poll that passes once the read exceeds 0x4b0. A real
    free-running counter advances every read; `step = 0` models a stuck counter
    (the observed stall) and never passes.
    """

    step: int = 0x40
    value: int = 0

    def read(self) -> int:
        self.value = (self.value + self.step) & 0xFFFFFFFF
        return self.value

    def wait_exceeds(self, threshold: int = 0x4B0, budget: int = 100000) -> int:
        """Poll until a read exceeds `threshold`; return the read count.

        Raises HangDetected if the budget is hit first (step == 0).
        """
        for i in range(1, budget + 1):
            if self.read() > threshold:
                return i
        raise HangDetected(f"counter did not exceed {threshold:#x} in {budget} reads")


@dataclass
class SelfClearingCommandRegister:
    """Model of the self-clearing command register at [r4+0x400] (PC 0xffff4f38).

    ROM contract (`code_found`, PR #181):
        str r3(=1), [r4,#0x400]   ; kick
        ldr r3, [r4,#0x400]; tst r3,#1; bne  -> loop while bit0 SET
    Write 1 to start; bit0 reads 1 while busy and the ROM spins until it CLEARS.
    This polarity (wait-for-clear) is the opposite of the earlier PLL/fabric
    wait-for-set polls, which is why no single blanket injected value passes
    both.

    `latency` = number of busy reads before bit0 clears after a kick.
    `latency = None` models a command that never completes (bit0 stays set),
    a representable failure the ROM's loop would hang on.
    """

    latency: int | None = 2
    _busy_reads_left: int = field(default=0, init=False)
    _armed: bool = field(default=False, init=False)

    def write(self, value: int) -> None:
        if value & BIT0:              # kick: write 1 to start
            self._armed = True
            self._busy_reads_left = -1 if self.latency is None else self.latency

    def read(self) -> int:
        if not self._armed:
            return 0                  # never kicked -> idle, bit0 clear
        if self._busy_reads_left < 0:
            return BIT0               # never-completing command: bit0 stuck set
        if self._busy_reads_left == 0:
            self._armed = False       # completed: bit0 now clear
            return 0
        self._busy_reads_left -= 1
        return BIT0                   # still busy

    def run_command(self, budget: int = 100000) -> int:
        """Kick, then poll until bit0 clears (the ROM's loop). Return poll count.

        Raises HangDetected if bit0 never clears within `budget`.
        """
        self.write(1)
        for i in range(1, budget + 1):
            if not (self.read() & BIT0):
                return i
        raise HangDetected("command register bit0 never cleared")


def poll_until(read, *, bit: int, want_set: bool, budget: int = 100000) -> int:
    """Generic bit poll. Return the number of reads until the condition holds.

    `want_set=True` waits for the bit to become 1 (wait-for-set); `False` waits
    for it to become 0 (wait-for-clear). Raises HangDetected on budget.
    """
    mask = 1 << bit
    for i in range(1, budget + 1):
        is_set = bool(read() & mask)
        if is_set == want_set:
            return i
    raise HangDetected(f"bit {bit} did not reach {'set' if want_set else 'clear'} in {budget} reads")


def blanket_value_cannot_satisfy_both(blanket: int, bit: int = 0) -> bool:
    """True iff a single constant read-back value cannot satisfy BOTH a
    wait-for-set and a wait-for-clear poll on `bit` (the P5 finding).

    A constant `blanket` makes every read identical, so one of the two polls
    can never terminate: this returns True for every constant, demonstrating
    why bit-forcing cannot drive a sequence that mixes the two polarities.
    """
    mask = 1 << bit
    const_is_set = bool(blanket & mask)
    # wait-for-set terminates iff const_is_set; wait-for-clear iff not. A single
    # constant can satisfy at most one. Both satisfied would need both True.
    return not (const_is_set and not const_is_set)
