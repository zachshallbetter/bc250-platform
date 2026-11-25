# Paired physical/virtual comparison (VIRT-013)

[Issue #162](https://github.com/zachshallbetter/bc250-platform/issues/162) · **L0, offline** · [Contract](robin-enumeration-contract.json) · [Comparator](../../../tools/parity_compare.py) · Schemas: [contract](../../../schemas/parity-contract.schema.json), [observation record](../../../schemas/parity-observation.schema.json), [comparison report](../../../schemas/parity-comparison.schema.json).

G3.6 needs calibration and held-out observations from a fingerprinted board, but until now nothing said how a board run and a virtual run would be compared. This contract defines one scenario, one stock reference profile, and the rule for each observation. A comparator then applies it to two observation records. It is exercised here only with the archived virtual run and synthetic or community physical inputs. No board has been captured.

## Reference profile and scenario

Profile `stock-p300-alpine-virt-driver-gated`:

| Input | Pinned value |
|---|---|
| BIOS | Stock P3.00 (`BC250_3.00.ROM`, SHA-256 `07595ca3…045c`), stored settings unchanged |
| Guest | Alpine 3.24.4 virt ISO `157d353f…`, kernel `1e8ac7ae…` (`6.18.60-0-virt`), initramfs `255d0282…` |
| Kernel arguments | `console=ttyS0,115200 modules=loop,squashfs,sd-mod,usb-storage quiet nomodeset module_blacklist=amdgpu initcall_blacklist=amdgpu_init` |

Scenario `robin-pci-enumeration-driver-gated`: boot to a serial shell with AMDGPU disabled, inventory the Robin PCI function and confirm no driver binds. It is the scenario [VIRT-007's stub boot](../ROBIN-PCI-STUB.md) runs today, chosen because it needs no register access on either side.

- **Physical side.** A cold boot of a commissioned board. It needs a PLAT-001 `device_id` in `board_fingerprint`, the stock P3.00 installed BIOS hash, evidence that active settings are unchanged, and the same guest inputs. Capture method and authorization stay with LAB-003 and LAB-004.
- **Virtual side.** The patched QEMU 11.1.3 build on the pinned upstream revision with q35, TCG, networking disabled and stub discovery off. The archived report must show a successful VIRT-007 enumeration, gated driver binding and no physical-device access. The normalized record preserves the successful stop and the QEMU binary and stub source digests.

Both real origins need a nonblank `source` and `source_sha256` identifying the archived capture bundle or raw virtual report. A physical record also needs `bios_settings_state: stock_unchanged` and `bios_settings_evidence_sha256`, the digest of the separate reviewed artifact supporting that status for the captured configuration. Keep the artifact with the capture so reviewers can verify it. The installed image digest identifies the firmware, and the public workbench export reconstructs defaults from menu definitions. Neither establishes the board's active settings. Use `unknown` if the settings assessment has not been made. The comparator checks the recorded status and the presence of a well-formed digest. It cannot verify the underlying assessment or authenticate an input's origin from the normalized record alone.

## What must match

| Rule | Observations |
|---|---|
| `exact` | Robin function count, vendor/device, subsystem, revision, class and bound driver (none); BAR0, BAR2, BAR4 and BAR5 size and type; whether BAR1 and BAR3 are implemented; AMDGPU module absent; no DRM nodes; all three driver guards on the running command line; kernel release |
| `allowed_difference` | PCI address (q35 root bus versus the board's bridge) and BAR host addresses (assigned at boot) |
| `not_compared` | Other PCI functions (q35 chipset versus the board's FCH), CPU model (TCG `qemu64` versus Zen 2), ACPI tables (QEMU firmware versus the BC-250 BIOS) |

BAR types come from the Linux resource flags in `/sys/bus/pci/devices/<bdf>/resource`: `io`, `memory-32` or `memory-64`, with `-prefetchable` when set.

## Verdicts

The comparator decides the verdict in this order:

1. `inadmissible`: either record fails the profile or reports a state that contradicts the scenario. Both sides must independently show one Robin function, no bound driver, no AMDGPU module or DRM nodes, all three command-line guards and the pinned kernel release. Equal contradictory values still fail.
2. `mismatch`: an `exact` observation differs. The report names each differing field.
3. `incomplete`: a required observation is missing on either side. The report names each one, and an incomplete comparison is never a match.
4. `match`: every required observation is present on both sides and every exact one is equal.

Every report keeps the contract digest and both record digests. Its `gates_promoted` list is always empty. The report schema allows `counts_as_evidence` only for a match between a physical `board_capture` and a virtual `qemu_run` with no admissibility problems. G2.6 and G3.6 still need their own evidence review, with calibration and held-out runs from the same board.

## Offline results

The [virtual record](virtual-robin-enumeration.json) is regenerated from the archived [VIRT-007 report](../robin-pci/report.json) by `observe-robin-report`, and a test checks that the two stay identical. The physical inputs below are the [synthetic fixtures](fixtures/), labeled as such, plus the community unit A capture.

| Physical input | Verdict | Detail |
|---|---|---|
| `physical-match.json` (synthetic) | `match` | PCI address and BAR addresses differ as allowed; not evidence |
| `physical-mismatch.json` (synthetic) | `mismatch` | `gpu.subsystem`, `gpu.bar5.size_bytes` |
| `physical-missing.json` (synthetic) | `incomplete` | `gpu.bar4.size_bytes`, `gpu.bar4.type`, `guest.drm_nodes` |
| `board-capture-synthetic/` (synthetic, [collector](#physical-capture-adapter-virt-022) output) | `match` | PCI address and BAR addresses differ as allowed; not evidence |
| Community unit A ([acquisition evidence](../robin-acquisition-evidence.json)) | `inadmissible` | Community capture, no project fingerprint, unknown installed BIOS hash, unknown guest inputs and arguments, AMDGPU bound. Its kernel release also differs. Its identity and BAR sizes and types equal the virtual run's, which follows from the stub being built from that capture. |

```sh
python3 tools/parity_compare.py observe-robin-report research/virt/robin-pci/report.json --out /tmp/virtual.json
python3 tools/parity_compare.py compare --physical research/virt/parity/fixtures/physical-mismatch.json \
  --virtual research/virt/parity/virtual-robin-enumeration.json --out /tmp/report.json
python3 -m unittest tests.test_parity_compare -v
```

The compare command exits 0 on a match, 1 on any other verdict and 2 on invalid input, including wrong field types. The report adapter exits 2 on a failed or unqualified run even when there is retained guest inventory. Neither command overwrites an output file. With contract 0.2.0, regenerate any older virtual record from its archived report and use the additional provenance fields for physical captures.

## Limitations and next steps

- This scenario covers PCI enumeration with AMDGPU disabled. Register behavior, discovery transport, driver binding, firmware, interrupts and outputs need their own scenarios and contracts.
- The physical capture adapter below exists but has run only against a synthetic sysfs root. Running it on a board, and the authorization for that run, still belong to the PLAT-001 inventory and the LAB-003 and LAB-004 manifests.
- The comparator does not decide which runs are calibration and which are held-out. G3.6's dataset rules stay in the fidelity-gate record.

## Physical capture adapter (VIRT-022)

[Issue #203](https://github.com/zachshallbetter/bc250-platform/issues/203) · **L0 offline; the later board run is read-only** · [Collector](../../../tools/board_capture_collect.sh) · [Adapter](../../../tools/board_capture.py) · [Provenance schema](../../../schemas/board-capture-provenance.schema.json)

The board-side collector is a POSIX `sh` script for the reference guest. It needs busybox and no root. It reads only attribute files the kernel already exports:

- the vendor and device of every PCI function;
- for each `1002:13fe` function, also the subsystem, revision, class and `resource` files and the name of the bound driver (`none` when unbound);
- `/proc/cmdline`, the kernel release, whether `/sys/module/amdgpu` exists, and the `card*` and `renderD*` names in `/dev/dri`.

It opens no config space, `resourceN`, debugfs, DMI or device node, and collects no serial numbers. It writes only into a new output directory, ending with a `MANIFEST.sha256` that lists every file.

The host adapter refuses a bundle with a missing manifest, a hash mismatch, an unlisted or missing file, a symlink or a path escape (exit 2). It parses the files into the contract's observations, so a file that is absent leaves its observation missing and the comparison `incomplete`. It then adds the operator's provenance file. The record's `source_sha256` is the manifest digest.

What the collector measures and what the operator declares stay separate:

- **Measured:** the Robin function count, IDs, class, BARs and driver, the running kernel command line (`kernel_args`) and release, the AMDGPU module and DRM nodes.
- **Declared:** origin (`board_capture` or `synthetic_fixture`), board fingerprint, installed BIOS hash, settings state and evidence digest, boot type, and guest image, kernel and initramfs hashes.

Admissibility is still the comparator's decision. A `board_capture` record without the PLAT-001 fingerprint, the stock P3.00 hash, the settings evidence digest and a cold boot is `inadmissible`.

```sh
sh tools/board_capture_collect.sh /tmp/capture            # in the guest on the board
python3 tools/board_capture.py normalize /tmp/capture --provenance provenance.json --out physical.json
python3 tools/parity_compare.py compare --physical physical.json \
  --virtual research/virt/parity/virtual-robin-enumeration.json --out report.json
python3 -m unittest tests.test_board_capture -v
```

Tests run the collector against a synthetic sysfs root. The committed [synthetic bundle](fixtures/board-capture-synthetic/) must equal its output byte for byte, and it compares `match` against the virtual record without counting as evidence. The tests also check:

- tampered, unlisted, missing, symlinked and escaping files are refused;
- a missing `resource` file yields `incomplete`;
- a bound driver, a second Robin function, a missing guard, a loaded AMDGPU module or a different kernel yields `inadmissible`;
- a `board_capture` origin missing any physical provenance requirement is refused.

The collector produced the identical bundle under macOS `sh` and `dash`. It has not run under busybox `ash` or on a board.

Set `BC250_COMMUNITY_RAW_DIR` to a local copy of community unit A's `gpu-resources.txt` and `lspci-gpu-vvv.txt` to check the parser on real board output. The test first checks both files against the SHA-256 values in the [acquisition evidence](../robin-acquisition-evidence.json). Parsing the raw `resource` file then reproduces the BAR sizes and types recorded there, and the sizes agree with `lspci`'s regions. The raw files are not redistributed, and without them that test is skipped.
