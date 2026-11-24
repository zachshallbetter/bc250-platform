"""Bounded QEMU smoke test: boot a generic x86-64 Linux guest under TCG, read its inventory, power it off (VIRT-001).

The guest is a generic QEMU q35 PC. It is not a model of the BC-250, the AMD Robin
APU or its firmware. The harness:

* runs qemu-system-x86_64 with TCG only (no HVF/KVM), no network, no passthrough and
  no host devices, booting a verified local ISO read-only (snapshot mode);
* drives the serial console with a fixed script (log in as the live image's root,
  print the CPU, PCI and ACPI inventory between markers, power off). No input from
  the command line or the guest is ever executed on the host or sent to the guest;
* passes only if the boot marker, the complete inventory and a clean QEMU exit all
  happen before the timeout. Anything else exits nonzero and keeps the serial log.
"""
import argparse
import hashlib
import json
import os
import re
import selectors
import shutil
import subprocess
import sys
import time
from pathlib import Path

HARNESS = {"tool": "tools/qemu_smoke.py", "version": "0.1"}
BEGIN, END = "@@BC250-SMOKE-BEGIN@@", "@@BC250-SMOKE-END@@"
LABEL = "generic QEMU q35 TCG guest; NOT BC-250 or AMD Robin hardware"
# Fixed guest script. Markers are printed with printf so the echoed command line never contains them.
INVENTORY = (
    "printf '@@%s@@\\n' BC250-SMOKE-BEGIN; uname -m; uname -r; "
    "grep -m1 '^vendor_id' /proc/cpuinfo; grep -m1 '^cpu family' /proc/cpuinfo; "
    "grep -m1 '^model name' /proc/cpuinfo; grep -m1 '^flags' /proc/cpuinfo; "
    "for d in /sys/bus/pci/devices/*; do echo PCI $(basename $d) $(cat $d/vendor) $(cat $d/device) $(cat $d/class); done; "
    "for t in /sys/firmware/acpi/tables/*; do [ -f $t ] && echo ACPI $(basename $t); done; "
    "printf '@@%s@@\\n' BC250-SMOKE-END"
)
DEFAULT_TIMEOUT = 600
MAX_STDERR_BYTES = 64 * 1024


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def qemu_command(qemu, image, memory_mib=512, extra_args=()):
    """The only command line this harness runs. Paths are passed as arguments, never through a shell.

    ``extra_args`` adds QEMU-emulated test devices and drives (VIRT-003); the smoke baseline adds none.
    """
    extra = list(extra_args)
    return [qemu, "-accel", "tcg", "-machine", "q35", "-cpu", "qemu64", "-smp", "1", "-m", str(memory_mib),
            "-nodefaults", "-display", "none", "-monitor", "none", "-serial", "stdio", "-nic", "none",
            "-snapshot", *extra, "-cdrom", str(image), "-boot", "d", "-no-reboot"]


class SerialSession:
    """State machine over serial output: returns the text to type next, if any. No I/O of its own."""

    def __init__(self, script=None, end=END, parse=None):
        self.script = script or INVENTORY
        self.end = end
        self.parse = parse or parse_inventory
        self.buffer = ""
        self.state = "booting"
        self.boot_marker = False
        self.inventory = None

    def feed(self, text):
        self.buffer += text.replace("\r", "")
        tail = self.buffer[-400:]
        if self.state == "booting" and re.search(r"login: ?$", tail):
            self.boot_marker = True
            self.state = "login_sent"
            return "root\n"
        if self.state == "login_sent" and re.search(r"(?m)^[\w.-]*:?~?# ?$", tail):
            self.state = "inventory_sent"
            return self.script + "\n"
        if self.state == "inventory_sent" and self.end in self.buffer:
            self.inventory = self.parse(self.buffer)
            self.state = "poweroff_sent"
            return "poweroff\n"
        return None


def parse_inventory(text):
    """Extract the inventory block printed between the markers; None if incomplete."""
    text = text.replace("\r", "")
    start = text.rfind(BEGIN)
    end = text.find(END, start + 1) if start >= 0 else -1
    if start < 0 or end < 0:
        return None
    lines = [line.strip() for line in text[start + len(BEGIN):end].splitlines() if line.strip()]
    out = {"arch": None, "kernel": None, "cpu": {}, "pci": [], "acpi_tables": []}
    plain = []
    for line in lines:
        if line.startswith("PCI "):
            parts = line.split()
            if len(parts) == 5:
                out["pci"].append({"bdf": parts[1], "vendor": parts[2], "device": parts[3], "class": parts[4]})
        elif line.startswith("ACPI "):
            out["acpi_tables"].append(line.split(None, 1)[1])
        elif ":" in line and line.split(":", 1)[0].strip() in ("vendor_id", "cpu family", "model name", "flags"):
            key, value = (s.strip() for s in line.split(":", 1))
            out["cpu"][key.replace(" ", "_")] = value.split() if key == "flags" else value
        else:
            plain.append(line)
    if len(plain) >= 2:
        out["arch"], out["kernel"] = plain[0], plain[1]
    complete = bool(out["arch"] and out["cpu"].get("vendor_id") and out["pci"] and out["acpi_tables"])
    return out if complete else None


def _type(proc, reply):
    """Write ``reply`` to the guest's serial input, if there is any."""
    if reply and proc.stdin:
        try:
            proc.stdin.write(reply.encode("ascii"))
            proc.stdin.flush()
        except BrokenPipeError:
            pass  # QEMU exited before reading; the checks after the run report why


def run(qemu, image, timeout, log_path, clock=time.monotonic, session=None, extra_args=()):
    """Boot, drive the session, and return (result dict, exit code). Always writes the serial log.

    A session may also define ``tick()``, called about once a second and after every read; whatever text
    it returns is typed into the guest. The workbench's interactive shell uses it to send typed input.
    """
    command = qemu_command(qemu, image, extra_args=extra_args)
    started = clock()
    session = session or SerialSession()
    tick = getattr(session, "tick", None)
    reason = None
    stderr = bytearray()
    stderr_truncated = False
    # The context manager closes all three pipes and reaps the process on every exit path,
    # including an exception raised while driving the session.
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc, \
            selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        selector.register(proc.stderr, selectors.EVENT_READ)
        try:
            while True:
                remaining = timeout - (clock() - started)
                if remaining <= 0:
                    reason = "timeout"
                    break
                if proc.poll() is not None and not selector.select(0):
                    break
                for key, _ in selector.select(min(remaining, 1.0)):
                    chunk = os.read(key.fileobj.fileno(), 4096)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    if key.fileobj is proc.stderr:
                        available = MAX_STDERR_BYTES - len(stderr)
                        stderr.extend(chunk[:available])
                        stderr_truncated |= len(chunk) > available
                        continue
                    _type(proc, session.feed(chunk.decode("utf-8", "replace")))
                if tick:
                    _type(proc, tick())
                if proc.poll() is not None and not selector.get_map():
                    break
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)
            if proc.stdin:
                try:
                    proc.stdin.close()
                except BrokenPipeError:
                    pass
    duration = round(clock() - started, 1)
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    diagnostics = stderr.decode("utf-8", "replace")
    if stderr_truncated:
        diagnostics += "\n--- qemu stderr truncated ---\n"
    Path(log_path).write_text(session.buffer + ("\n--- qemu stderr ---\n" + diagnostics if diagnostics else ""),
                              encoding="utf-8")
    if reason is None:
        if not session.boot_marker:
            reason = "no_login_prompt"
        elif session.inventory is None:
            reason = "inventory_incomplete"
        elif session.state != "poweroff_sent":
            reason = "no_poweroff"
        elif proc.returncode != 0:
            reason = f"qemu_exit_{proc.returncode}"
    result = {"passed": reason is None, "failure": reason, "duration_seconds": duration,
              "timeout_seconds": timeout, "qemu_exit_code": proc.returncode, "command": command,
              "serial_log": str(log_path), "inventory": session.inventory}
    return result, (0 if reason is None else 1)


def qemu_version(qemu):
    out = subprocess.run([qemu, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                         timeout=30, check=False).stdout
    return out.splitlines()[0].strip() if out else "unknown"


def manifest(result, qemu, image, image_meta):
    """Archive record for a passing run, labelled generic QEMU."""
    return {
        "schema_version": "0.1",
        "manifest_kind": "generic_qemu_guest_manifest",
        "label": LABEL,
        "bc250_hardware": False,
        "harness": dict(HARNESS),
        "qemu": {"version": qemu_version(qemu), "binary": Path(qemu).name,
                 "binary_sha256": sha256_file(os.path.realpath(qemu)),
                 "accelerator": "tcg", "machine": "q35", "cpu_model": "qemu64", "firmware": "QEMU's bundled default PC firmware (SeaBIOS)",
                 "network": "none", "passthrough": "none",
                 "command": [Path(result["command"][0]).name]
                 + ["<image>" if arg == str(image) else arg for arg in result["command"][1:]]},
        "image": {**image_meta, "sha256": sha256_file(image), "bytes": Path(image).stat().st_size},
        "run": {"passed": result["passed"], "duration_seconds": result["duration_seconds"],
                "timeout_seconds": result["timeout_seconds"]},
        "guest": result["inventory"],
        "limitations": [
            "Generic QEMU q35 machine with the qemu64 CPU model under TCG; it shows nothing about BC-250 or AMD Robin behavior.",
            "PCI, CPUID and ACPI values are QEMU's defaults as seen by the guest.",
            "No BC-250 ROM, passthrough, privileged device, host firmware or physical board was used.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--image", type=Path, required=True, help="verified local ISO (never downloaded here)")
    parser.add_argument("--image-sha256", required=True, help="expected SHA-256; the run refuses a mismatch")
    parser.add_argument("--image-url", default=None)
    parser.add_argument("--image-version", default=None)
    parser.add_argument("--checksum-verified", action="store_true",
                        help="record that the image matched the distribution's published checksum")
    parser.add_argument("--signing-key-fingerprint", default=None,
                        help="record the fingerprint of the key whose signature over the image was verified")
    parser.add_argument("--qemu", default=shutil.which("qemu-system-x86_64"))
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--log", type=Path, required=True, help="serial log path (kept on every outcome)")
    parser.add_argument("--manifest", type=Path, help="new manifest file to create on a pass (never overwritten)")
    args = parser.parse_args(argv)
    if not args.qemu or not Path(args.qemu).is_file():
        parser.error("qemu-system-x86_64 not found")
    if not 30 <= args.timeout <= 3600:
        parser.error("timeout must be between 30 and 3600 seconds")
    if sha256_file(args.image) != args.image_sha256.lower():
        parser.error("image SHA-256 does not match --image-sha256")
    result, code = run(args.qemu, args.image, args.timeout, args.log)
    print(json.dumps({k: v for k, v in result.items() if k != "inventory"}, indent=1))
    if code == 0 and args.manifest:
        meta = {"file_name": args.image.name, "url": args.image_url, "version": args.image_version,
                "checksum_verified": args.checksum_verified,
                "signature_verified": args.signing_key_fingerprint is not None}
        if args.signing_key_fingerprint:
            meta["signing_key_fingerprint"] = args.signing_key_fingerprint
        with open(args.manifest, "x", encoding="utf-8") as handle:
            handle.write(json.dumps(manifest(result, args.qemu, args.image, meta), indent=1, sort_keys=True) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
