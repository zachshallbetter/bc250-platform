"""VIRT-022 board capture: read-only collector against a synthetic sysfs root, bundle verification and
normalization into VIRT-013 observation records (offline, synthetic)."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import board_capture as capture
    import parity_compare as parity

COLLECTOR = ROOT / "tools" / "board_capture_collect.sh"
FIXTURES = ROOT / "research/virt/parity/fixtures"
BUNDLE = FIXTURES / "board-capture-synthetic"
PROVENANCE = FIXTURES / "board-capture-synthetic.provenance.json"
VIRTUAL = ROOT / "research/virt/parity/virtual-robin-enumeration.json"
EVIDENCE = ROOT / "research/virt/robin-acquisition-evidence.json"
KERNEL_ARGS = ("console=ttyS0,115200 modules=loop,squashfs,sd-mod,usb-storage quiet nomodeset "
               "module_blacklist=amdgpu initcall_blacklist=amdgpu_init")
# BAR rows as Linux prints them: the community unit A sizes and flags at synthetic host addresses.
ROBIN_RESOURCE = [(0xb0000000, 0xbfffffff, 0x14220c), (0, 0, 0), (0xa0000000, 0xa01fffff, 0x14220c), (0, 0, 0),
                  (0xf000, 0xf0ff, 0x40101), (0xfd800000, 0xfd87ffff, 0x40200)] + [(0, 0, 0)] * 7
SYNTHETIC_FUNCTIONS = {"0000:00:00.0": ("0x1022", "0x1630"), "0000:00:08.1": ("0x1022", "0x1635")}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def make_sysroot(root, *, driver=None, robin=("0000:01:00.0",), cmdline=KERNEL_ARGS, amdgpu=False, dri=(),
                 release="6.18.60-0-virt"):
    """A synthetic guest filesystem with only what the collector reads."""
    write(root / "proc/cmdline", cmdline + "\n")
    write(root / "proc/sys/kernel/osrelease", release + "\n")
    devices = root / "sys/bus/pci/devices"
    for bdf, (vendor, device) in SYNTHETIC_FUNCTIONS.items():
        write(devices / bdf / "vendor", vendor + "\n")
        write(devices / bdf / "device", device + "\n")
    for bdf in robin:
        attrs = {"vendor": "0x1002", "device": "0x13fe", "subsystem_vendor": "0x1022", "subsystem_device": "0x0000",
                 "revision": "0x00", "class": "0x030000",
                 "resource": "".join(f"0x{s:016x} 0x{e:016x} 0x{f:016x}\n" for s, e, f in ROBIN_RESOURCE)}
        for name, value in attrs.items():
            write(devices / bdf / name, value if name == "resource" else value + "\n")
        if driver:
            (root / "sys/bus/pci/drivers" / driver).mkdir(parents=True, exist_ok=True)
            (devices / bdf / "driver").symlink_to(f"../../../bus/pci/drivers/{driver}")
    if amdgpu:
        (root / "sys/module/amdgpu").mkdir(parents=True)
    for node in dri:
        write(root / "dev/dri" / node, "")
    return root


def collect(sysroot, out):
    return subprocess.run(["sh", str(COLLECTOR), str(out)], env={**os.environ, "BC250_CAPTURE_ROOT": str(sysroot)},
                          capture_output=True, text=True)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class CaptureTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.contract = parity.load_contract()
        self.virtual = load(VIRTUAL)
        self.provenance = capture.load_provenance(PROVENANCE)

    def capture(self, **sysroot):
        out = self.tmp / "bundle"
        result = collect(make_sysroot(self.tmp / "root", **sysroot), out)
        self.assertEqual(result.returncode, 0, result.stderr)
        return out

    def compare(self, bundle, provenance=None):
        record = capture.normalize(bundle, provenance or self.provenance, self.contract)
        return record, parity.compare(record, self.virtual, self.contract)


class CollectorTests(CaptureTestCase):
    def test_committed_bundle_is_the_collector_output_for_the_synthetic_root(self):
        bundle = self.capture()
        produced = sorted(p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file())
        committed = sorted(p.relative_to(BUNDLE).as_posix() for p in BUNDLE.rglob("*") if p.is_file())
        self.assertEqual(produced, committed)
        for rel in produced:
            self.assertEqual((bundle / rel).read_bytes(), (BUNDLE / rel).read_bytes(), rel)

    def test_collector_reads_only_the_allowlisted_attributes(self):
        bundle = self.capture()
        files = {p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file()}
        robin = "sys/bus/pci/devices/0000:01:00.0/"
        self.assertEqual(files, {"MANIFEST.sha256", "collector.txt", "proc/cmdline", "proc/sys/kernel/osrelease",
                                 "state/pci_functions", "state/amdgpu_module", "state/dri_nodes",
                                 *(robin + name for name in ("vendor", "device", "subsystem_vendor", "subsystem_device",
                                                             "revision", "class", "resource", "driver.name"))})

    def test_collector_never_overwrites(self):
        out = self.tmp / "exists"
        out.mkdir()
        result = collect(make_sysroot(self.tmp / "root"), out)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(list(out.iterdir()), [])

    def test_bound_driver_and_drm_nodes_are_recorded(self):
        bundle = self.capture(driver="amdgpu", amdgpu=True, dri=("card0", "renderD128", "by-path"))
        files, _ = capture.verify_bundle(bundle)
        obs = capture.observations(files)
        self.assertEqual((obs["gpu.driver"], obs["guest.amdgpu_module"]), ("amdgpu", "present"))
        self.assertEqual(obs["guest.drm_nodes"], ["card0", "renderD128"])


class BundleVerificationTests(CaptureTestCase):
    def assertRefused(self, bundle, message):
        with self.assertRaisesRegex(parity.ParityError, message):
            capture.verify_bundle(bundle)
        out = self.tmp / "out.json"
        args = ["normalize", str(bundle), "--provenance", str(PROVENANCE), "--out", str(out)]
        with patch("sys.stderr"):
            self.assertEqual(capture.main(args), 2)
        self.assertFalse(out.exists())

    def test_tampered_file_is_refused(self):
        bundle = self.capture()
        write(bundle / "proc/cmdline", "console=ttyS0,115200\n")
        self.assertRefused(bundle, "proc/cmdline does not match its manifest hash")

    def test_unlisted_file_is_refused(self):
        bundle = self.capture()
        write(bundle / "state/extra", "x\n")
        self.assertRefused(bundle, "not in the manifest: state/extra")

    def test_listed_file_missing_is_refused(self):
        bundle = self.capture()
        (bundle / "state/dri_nodes").unlink()
        self.assertRefused(bundle, "missing from the bundle: state/dri_nodes")

    def test_path_escape_in_manifest_is_refused(self):
        bundle = self.capture()
        with (bundle / "MANIFEST.sha256").open("a") as handle:
            handle.write(f"{hashlib.sha256(b'').hexdigest()}  ./state/../../outside\n")
        self.assertRefused(bundle, "invalid path")

    def test_symlink_in_bundle_is_refused(self):
        bundle = self.capture()
        (bundle / "state/link").symlink_to("/etc/hosts")
        self.assertRefused(bundle, "symlink")


class NormalizationTests(CaptureTestCase):
    def test_committed_synthetic_bundle_matches_the_virtual_run_but_is_not_evidence(self):
        record, report = self.compare(BUNDLE)
        self.assertEqual(record["origin"], "synthetic_fixture")
        self.assertEqual(record["provenance"]["kernel_args"], self.contract["reference_profile"]["guest"]["kernel_args"])
        self.assertEqual(record["provenance"]["source_sha256"],
                         hashlib.sha256((BUNDLE / "MANIFEST.sha256").read_bytes()).hexdigest())
        self.assertEqual(report["verdict"], "match", report)
        self.assertFalse(report["counts_as_evidence"])
        outcomes = {row["id"]: row["outcome"] for row in report["rows"]}
        self.assertEqual((outcomes["gpu.bdf"], outcomes["gpu.bar_addresses"]), ("allowed_difference",) * 2)

    def test_board_capture_origin_comes_only_from_provenance_and_still_needs_the_profile(self):
        bundle = self.capture()
        claimed = {**self.provenance, "origin": "board_capture"}
        record, report = self.compare(bundle, claimed)
        self.assertEqual((record["origin"], report["verdict"], report["counts_as_evidence"]),
                         ("board_capture", "match", True))
        for key, value in (("board_fingerprint", None), ("installed_bios_sha256", None),
                           ("bios_settings_evidence_sha256", None), ("boot", "warm")):
            with self.subTest(key):
                _, report = self.compare(bundle, {**claimed, key: value})
                self.assertEqual(report["verdict"], "inadmissible")
                self.assertFalse(report["counts_as_evidence"])

    def test_missing_required_file_yields_incomplete(self):
        bundle = self.capture()
        (bundle / "sys/bus/pci/devices/0000:01:00.0/resource").unlink()
        lines = [l for l in (bundle / "MANIFEST.sha256").read_text().splitlines() if not l.endswith("/resource")]
        write(bundle / "MANIFEST.sha256", "\n".join(lines) + "\n")
        _, report = self.compare(bundle)
        self.assertEqual(report["verdict"], "incomplete")
        self.assertIn("gpu.bar0.size_bytes", report["missing"])

    def test_scenario_contradictions_are_inadmissible(self):
        cases = {
            "bound driver": dict(driver="amdgpu"),
            "second Robin function": dict(robin=("0000:01:00.0", "0000:02:00.0")),
            "guard missing": dict(cmdline=KERNEL_ARGS.replace(" initcall_blacklist=amdgpu_init", "")),
            "AMDGPU module loaded": dict(amdgpu=True),
            "different kernel": dict(release="6.18.52-0-lts"),
        }
        for name, sysroot in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.tmp / "root", ignore_errors=True)
                shutil.rmtree(self.tmp / "bundle", ignore_errors=True)
                _, report = self.compare(self.capture(**sysroot))
                self.assertEqual(report["verdict"], "inadmissible", name)
                self.assertTrue(report["admissibility"]["physical"])

    def test_malformed_attribute_is_refused(self):
        bundle = self.capture()
        files, _ = capture.verify_bundle(bundle)
        files["sys/bus/pci/devices/0000:01:00.0/revision"] = "0xzz\n"
        with self.assertRaisesRegex(parity.ParityError, "revision value"):
            capture.observations(files)

    def test_provenance_rejects_unknown_fields_and_other_origins(self):
        for doc in ({**self.provenance, "extra": 1}, {**self.provenance, "origin": "community_capture"}):
            path = self.tmp / "provenance.json"
            path.write_text(json.dumps(doc))
            with self.assertRaises(parity.ParityError):
                capture.load_provenance(path)


class CommunityResourceTests(unittest.TestCase):
    """The parser on real board output: community unit A's raw sysfs resource file, hash-checked against the
    acquisition evidence. The raw files are not redistributed; set BC250_COMMUNITY_RAW_DIR to run this."""

    def test_community_resource_file_reproduces_the_recorded_bars(self):
        raw_dir = os.environ.get("BC250_COMMUNITY_RAW_DIR")
        if not raw_dir:
            self.skipTest("BC250_COMMUNITY_RAW_DIR is not set")
        evidence = load(EVIDENCE)["pci_capture"]
        raw = (Path(raw_dir) / "gpu-resources.txt").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), evidence["sources"]["gpu-resources.txt"]["sha256"])
        rows = capture.parse_resource("".join(line + "\n" for line in raw.decode().splitlines()
                                              if not line.startswith("$ ")))
        parsed = parity.bar_observations(rows)
        recorded = parity.observe_community_capture(parity.load_contract())["observations"]
        keys = [k for k in recorded if k.startswith("gpu.bar")]
        self.assertEqual({k: parsed[k] for k in keys}, {k: recorded[k] for k in keys})

        lspci = (Path(raw_dir) / "lspci-gpu-vvv.txt").read_bytes()
        self.assertEqual(hashlib.sha256(lspci).hexdigest(), evidence["sources"]["lspci-gpu-vvv.txt"]["sha256"])
        # Only the GPU function's block: it runs from its header to the next unindented device header.
        lines = lspci.decode().splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith("01:00.0 "))
        end = next((i for i in range(start + 1, len(lines)) if lines[i] and not lines[i][0].isspace()), len(lines))
        text = "\n".join(lines[start:end])
        self.assertIn("[1002:13fe]", text)
        self.assertIn("Subsystem: Advanced Micro Devices, Inc. [AMD] Device [1022:0000]", text)
        units = {"K": 1 << 10, "M": 1 << 20, "G": 1 << 30}
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("Region ") and "[size=" in line:
                index = line.split()[1].rstrip(":")
                size = line.rsplit("[size=", 1)[1].rstrip("]")
                expected = int(size[:-1]) * units[size[-1]] if size[-1] in units else int(size)
                self.assertEqual(parsed[f"gpu.bar{index}.size_bytes"], expected, line)


if __name__ == "__main__":
    unittest.main()
