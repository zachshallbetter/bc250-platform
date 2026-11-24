#!/usr/bin/env python3
"""Test double for qemu-system-x86_64: plays a fixed serial transcript. Runs nothing it reads.

FAKE_QEMU_MODE selects the behavior: "ok" (default), "hang" (never shows a login prompt),
"exit3" (exits with status 3 after poweroff), "interactive" (echoes typed lines until poweroff). FAKE_QEMU_ARGV, if set, receives the argument list.
FAKE_QEMU_VERSION overrides the reported version, FAKE_QEMU_ROBIN=1 lists the robin-pci-stub
device for "-device help", and FAKE_QEMU_ROBIN_SERIAL names a recorded transcript to play back
when the Robin enumeration script is typed; FAKE_QEMU_DISCOVERY_SERIAL does the same for
the discovery probe script. FAKE_QEMU_STDERR names a file written to stderr before exit.
"""
import json
import os
import sys
import time

if len(sys.argv) > 1 and sys.argv[1] == "--version":
    print(os.environ.get("FAKE_QEMU_VERSION", "QEMU emulator version 0.0.0 (fake test double)"))
    raise SystemExit(0)
if sys.argv[1:] == ["-device", "help"]:
    print('name "edu", bus PCI')
    if os.environ.get("FAKE_QEMU_ROBIN") == "1":
        print('name "robin-pci-stub", bus PCI, desc "Robin PCI enumeration stub (AMDGPU stays disabled)"')
    raise SystemExit(0)
if os.environ.get("FAKE_QEMU_ARGV"):
    with open(os.environ["FAKE_QEMU_ARGV"], "w", encoding="utf-8") as handle:
        json.dump(sys.argv[1:], handle)
mode = os.environ.get("FAKE_QEMU_MODE", "ok")


def say(text):
    sys.stdout.write(text)
    sys.stdout.flush()


say("ISOLINUX 6.04 fake\nboot: \n\n")
if mode == "hang":
    time.sleep(60)
    raise SystemExit(0)
say("Welcome to Alpine Linux 3.24\nKernel 6.0.0-fake on x86_64 (/dev/ttyS0)\n\nlocalhost login: ")
sys.stdin.readline()
say("root\nWelcome to Alpine!\n\nlocalhost:~# ")
if mode == "interactive":  # echo typed lines like a shell until poweroff
    while True:
        line = sys.stdin.readline()
        if not line or "poweroff" in line:
            raise SystemExit(0)
        say(line.strip("\x03\n") + "\nout: " + line.strip("\x03\n") + "\n\x1b[1;34mlocalhost:~# \x1b[m")
script = sys.stdin.readline()
if "ROBIN-DISCOVERY-END" in script:
    with open(os.environ["FAKE_QEMU_DISCOVERY_SERIAL"], encoding="utf-8") as handle:
        say(handle.read() + "localhost:~# ")
elif "ROBIN-PCI-END" in script:
    with open(os.environ["FAKE_QEMU_ROBIN_SERIAL"], encoding="utf-8") as handle:
        say(handle.read() + "localhost:~# ")
elif "SPIKE-BEGIN" in script:
    # Enumerates the device but reports no register accesses, so the trace must fail.
    say("@@SPIKE-BEGIN@@\nENUM 0000:00:01.0 0x1234 0x11e8 0x10 0x00ff00 0x00000000fea00000 "
        "0x00000000feafffff 0x0000000000040200\nPROBE-EXIT 0\n@@SPIKE-END@@\nlocalhost:~# ")
else:
    say("@@BC250-SMOKE-BEGIN@@\nx86_64\n6.0.0-fake\nvendor_id\t: AuthenticAMD\ncpu family\t: 15\n"
        "model name\t: QEMU Virtual CPU version 2.5+\nflags\t\t: fpu sse sse2\x1b[6n\n"
        "PCI 0000:00:00.0 0x8086 0x29c0 0x060000\nACPI DSDT\n@@BC250-SMOKE-END@@\nlocalhost:~# ")
sys.stdin.readline()
if os.environ.get("FAKE_QEMU_STDERR"):
    with open(os.environ["FAKE_QEMU_STDERR"], encoding="utf-8") as handle:
        sys.stderr.write(handle.read())
raise SystemExit(3 if mode == "exit3" else 0)
