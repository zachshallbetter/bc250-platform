"""Check Robin's synthetic BAR5 index latches in paused, local QEMU."""

import argparse
from contextlib import ExitStack, closing
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

from qemu_smoke import sha256_file
from robin_pci_boot import MODEL_SOURCE, QEMU_REVISION

ARCHIVE = MODEL_SOURCE.with_name("report.json")
BAR5 = 0xFEB00000  # Fixed address assigned by this q35 test.
PCI_CONFIG = 0x80000800  # 0000:00:01.0 on the test machine.
DATA = BAR5 + 4
LOW, HIGH = (BAR5, 0xFFFF0000), (BAR5 + 0x18, 3)
SIGNATURE = 0x28211407
REFUSED = 0xFFFFFFFF


def connect(stack, directory, name, proc):
    sock = stack.enter_context(closing(socket.socket(socket.AF_UNIX)))
    sock.settimeout(3)
    deadline = time.monotonic() + 5
    while True:
        try:
            sock.connect(str(directory / name))
            return stack.enter_context(sock.makefile("rw", encoding="ascii"))
        except (FileNotFoundError, ConnectionRefusedError):
            if proc.poll() is not None or time.monotonic() >= deadline:
                raise ValueError(f"QEMU did not open its {name} socket")
            time.sleep(0.05)


def qtest(stream, command):
    stream.write(command + "\n")
    stream.flush()
    response = stream.readline().split()
    fields = 2 if command.startswith(("inl ", "readl ")) else 1
    if len(response) != fields or response[0] != "OK":
        raise ValueError(f"QTest did not acknowledge {command}")
    return int(response[1], 0) if len(response) == 2 else None


def qmp(stream, command, *, wait_for_reset=False):
    stream.write(json.dumps({"execute": command}) + "\n")
    stream.flush()
    reply = None
    reset = False
    for _ in range(8):
        message = json.loads(stream.readline())
        if "error" in message:
            raise ValueError(f"QMP rejected {command}: {message['error']}")
        if "return" in message:
            reply = message["return"]
        reset |= message.get("event") == "RESET" and message.get("data", {}).get("guest") is False
        if reply is not None and (reset or not wait_for_reset):
            return reply
    raise ValueError(f"QMP did not complete {command}")


def check_latches(bus, monitor):
    observations = {}

    def read(label, address, expected):
        value = bus(f"readl {address:#x}")
        if value != expected:
            raise ValueError(f"{label}: expected {expected:#x}, received {value!r}")
        observations[label] = value

    def enable_bar():
        bus(f"outl 0xcf8 {PCI_CONFIG:#x}")
        if bus("inl 0xcfc") != 0x13FE1002:
            raise ValueError("expected the synthetic Robin function at 0000:00:01.0")
        for register, value in ((0x24, BAR5), (0x04, 0x02)):
            bus(f"outl 0xcf8 {PCI_CONFIG + register:#x}")
            bus(f"outl 0xcfc {value:#x}")

    def write(latch):
        address, value = latch
        bus(f"writel {address:#x} {value:#x}")

    enable_bar()
    read("ready_before_reset", BAR5 + 0x58184, 0x80000000)
    read("unlatched_at_start", DATA, REFUSED)
    write(LOW)
    write(HIGH)
    read("both_latches_before_reset", DATA, SIGNATURE)

    for label, first, second in (("low", LOW, HIGH), ("high", HIGH, LOW)):
        monitor()
        enable_bar()
        read(f"ready_after_{label}_test_reset", BAR5 + 0x58184, 0x80000000)
        write(first)
        read(f"only_{label}_after_reset", DATA, REFUSED)
        write(second)
        read(f"both_latches_after_{label}_test_reset", DATA, SIGNATURE)
    return observations


def run(binary):
    pinned = json.loads(ARCHIVE.read_text(encoding="utf-8"))["qemu"]
    digest = sha256_file(binary)
    if digest != pinned["binary_sha256"] or sha256_file(MODEL_SOURCE) != pinned["stub_source_sha256"]:
        raise ValueError("QEMU binary and stub must match the pinned Robin inventory report")
    with tempfile.TemporaryDirectory(prefix="robin-reset-", dir="/tmp") as tmp, ExitStack() as stack:
        directory = Path(tmp)
        command = [str(binary.resolve()), "-machine", "q35", "-accel", "tcg", "-S",
                   "-nodefaults", "-display", "none", "-serial", "none", "-monitor", "none", "-nic", "none",
                   "-device", "robin-pci-stub,addr=01.0,discovery=on"]
        for name in ("qtest", "qmp"):
            command.extend([f"-{name}", f"unix:{directory / name},server=on,wait=off"])
        proc = stack.enter_context(subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        stack.callback(proc.kill)
        bus = connect(stack, directory, "qtest", proc)
        monitor = connect(stack, directory, "qmp", proc)
        greeting = json.loads(monitor.readline())
        if "QMP" not in greeting:
            raise ValueError("missing QMP greeting")
        qmp(monitor, "qmp_capabilities")

        def require_stopped():
            if qmp(monitor, "query-status").get("running") is not False:
                raise ValueError("virtual CPUs must remain stopped")

        def reset():
            qmp(monitor, "system_reset", wait_for_reset=True)
            require_stopped()

        require_stopped()
        observations = check_latches(lambda command: qtest(bus, command), reset)
    return {"issue": "VIRT-007", "profile": "q35-robin-synthetic-index-reset",
            "qemu_revision": QEMU_REVISION, "qemu_version": pinned["version"], "qemu_binary_sha256": digest,
            "stub_source_sha256": pinned["stub_source_sha256"],
            "virtual_cpus": "stopped", "driver_binding": "gated", "physical_device_accessed": False,
            "observations": observations, "stop": "synthetic_index_reset_verified_driver_gated"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qemu", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.qemu), indent=2))
    except (OSError, ValueError) as exc:
        print(f"robin_pci_reset: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
