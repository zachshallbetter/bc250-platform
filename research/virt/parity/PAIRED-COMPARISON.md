# Paired physical/virtual comparison (VIRT-013)

[Issue #162](https://github.com/zachshallbetter/bc250-platform/issues/162) · **L0, offline** · [Contract](robin-enumeration-contract.json) · [Comparator](../../../tools/parity_compare.py) · Schemas: [contract](../../../schemas/parity-contract.schema.json), [observation record](../../../schemas/parity-observation.schema.json), [comparison report](../../../schemas/parity-comparison.schema.json).

G3.6 needs calibration and held-out observations from a fingerprinted board, but until now nothing said how a board run and a virtual run would be compared. This contract defines one scenario, one stock reference profile, and the rule for each observation. A comparator then applies it to two observation records. It is exercised here only with the archived virtual run and synthetic or community physical inputs. No board has been captured.

## Reference profile and scenario

Profile `stock-p300-alpine-virt-driver-gated`:

| Input | Pinned value |
|---|---|
| BIOS | Stock P3.00 (`BC250_3.00.ROM`, SHA-256 `07595ca3…045c`), stored settings unchanged |
| Guest | Alpine 3.24.4 virt ISO `157d353f…`, kernel `1e8ac7ae…`, initramfs `255d0282…` |
| Kernel arguments | `console=ttyS0,115200 modules=loop,squashfs,sd-mod,usb-storage quiet nomodeset module_blacklist=amdgpu initcall_blacklist=amdgpu_init` |

Scenario `robin-pci-enumeration-driver-gated`: boot to a serial shell with AMDGPU disabled, inventory the Robin PCI function and confirm no driver binds. It is the scenario [VIRT-007's stub boot](../ROBIN-PCI-STUB.md) runs today, chosen because it needs no register access on either side.

- **Physical side.** A cold boot of a commissioned board. It needs a project board fingerprint (PLAT-001), an installed BIOS hash equal to stock P3.00, and the same guest inputs. Capture method and authorization stay with LAB-003 and LAB-004.
- **Virtual side.** The patched QEMU 11.1.3 build with the stub's discovery mode off.

## What must match

| Rule | Observations |
|---|---|
| `exact` | Robin function count, vendor/device, subsystem, revision, class and bound driver (none); BAR0, BAR2, BAR4 and BAR5 size and type; whether BAR1 and BAR3 are implemented; AMDGPU module absent; no DRM nodes; all three driver guards on the running command line; kernel release |
| `allowed_difference` | PCI address (q35 root bus versus the board's bridge) and BAR host addresses (assigned at boot) |
| `not_compared` | Other PCI functions (q35 chipset versus the board's FCH), CPU model (TCG `qemu64` versus Zen 2), ACPI tables (QEMU firmware versus the BC-250 BIOS) |

BAR types come from the Linux resource flags in `/sys/bus/pci/devices/<bdf>/resource`: `io`, `memory-32` or `memory-64`, with `-prefetchable` when set.

## Verdicts

The comparator decides the verdict in this order:

1. `inadmissible`: either record's provenance fails the profile. Examples: wrong or unknown BIOS hash, no board fingerprint, different guest inputs or kernel arguments, a warm boot, discovery on, or a bound driver.
2. `mismatch`: an `exact` observation differs. The report names each differing field.
3. `incomplete`: a required observation is missing on either side. The report names each one, and an incomplete comparison is never a match.
4. `match`: every required observation is present on both sides and every exact one is equal.

Every report keeps the contract digest and both record digests. Its `gates_promoted` list is always empty. `counts_as_evidence` can be true only for a match between a physical `board_capture` and a virtual `qemu_run`. Even then, G2.6 and G3.6 still need their own evidence review, with calibration and held-out runs from the same board.

## Offline results

The [virtual record](virtual-robin-enumeration.json) is regenerated from the archived [VIRT-007 report](../robin-pci/report.json) by `observe-robin-report`, and a test checks that the two stay identical. The physical inputs below are the [synthetic fixtures](fixtures/), labeled as such, plus the community unit A capture.

| Physical input | Verdict | Detail |
|---|---|---|
| `physical-match.json` (synthetic) | `match` | PCI address and BAR addresses differ as allowed; not evidence |
| `physical-mismatch.json` (synthetic) | `mismatch` | `gpu.subsystem`, `gpu.bar5.size_bytes` |
| `physical-missing.json` (synthetic) | `incomplete` | `gpu.bar4.size_bytes`, `gpu.bar4.type`, `guest.drm_nodes` |
| Community unit A ([acquisition evidence](../robin-acquisition-evidence.json)) | `inadmissible` | Community capture, no project fingerprint, unknown installed BIOS hash, unknown guest inputs and arguments, AMDGPU bound. Its kernel release also differs. Its identity and BAR sizes and types equal the virtual run's, which follows from the stub being built from that capture. |

```sh
python3 tools/parity_compare.py observe-robin-report research/virt/robin-pci/report.json --out /tmp/virtual.json
python3 tools/parity_compare.py compare --physical research/virt/parity/fixtures/physical-mismatch.json \
  --virtual research/virt/parity/virtual-robin-enumeration.json --out /tmp/report.json
python3 -m unittest tests.test_parity_compare -v
```

The command exits 0 on a match, 1 on any other verdict and 2 on invalid input. It never overwrites an output file.

## Limitations and next steps

- This scenario covers PCI enumeration with AMDGPU disabled. Register behavior, discovery transport, driver binding, firmware, interrupts and outputs need their own scenarios and contracts.
- There is no physical capture adapter yet. A board-side capture would collect the vendor, device, subsystem, revision, class and resource files for the GPU function, the driver link, `/sys/module/amdgpu`, `/dev/dri` and `/proc/cmdline`. That belongs to the PLAT-001 inventory and the LAB-003 manifest, not to this comparator.
- The comparator does not decide which runs are calibration and which are held-out. G3.6's dataset rules stay in the fidelity-gate record.
