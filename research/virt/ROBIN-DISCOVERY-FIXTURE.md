# Robin indexed discovery fixture

[VIRT-007](https://github.com/zachshallbetter/bc250-platform/issues/104) · L0 · [Experiment manifest](robin-discovery-fixture.json) · [Acquisition evidence](ROBIN-ACQUISITION.md).

## Experiment

The Python fixture replays the initial indexed discovery read described by upstream Linux `v6.18.52` (`8f3741e6feb045da5b406df0a80b42a1adfb289b`). Its selected profile takes the readiness and size values from the pinned unit A capture. The following indexed transactions are inferred from the upstream code. The pinned source and archived observations are identified by revision and SHA-256 in the [acquisition record](robin-acquisition-evidence.json). [Memory discovery](https://github.com/gregkh/linux/blob/8f3741e6feb045da5b406df0a80b42a1adfb289b/drivers/gpu/drm/amd/amdgpu/amdgpu_discovery.c#L270-L314) · [Indexed reads](https://github.com/gregkh/linux/blob/8f3741e6feb045da5b406df0a80b42a1adfb289b/drivers/gpu/drm/amd/amdgpu/amdgpu_device.c#L568-L608)

1. Read the sampled readiness and memory-size values. The experiment models the immediate-ready branch and stops if the readiness bit is clear.
2. Compute the VRAM-relative discovery start by subtracting 64 KiB from the size. At 8 GiB this gives `0x1ffff0000`. Write the low index for each 32-bit read and the high index when it changes. Express offsets in bytes relative to the modeled BAR5.
3. Read 10 KiB through the index and data registers in memory. The only available range holds an original format fixture with one fictional IP record (`0xff00`, version 1.2.3). Its outer record is 156 bytes. Validate signatures, bounds, and the outer and IPDS checksums.
4. Stop at the discovery boundary. Driver binding remains gated under G3.3 and M5. The runner has no guest, PCI function, kernel driver, or physical backend. [Fidelity gates](FIDELITY-GATES.md)

An unsupported register operation, unset index, or address outside the fixture raises a stop with the offending register offset. MM_DATA is read-only. Hardware poll timing, direct aperture access, the system-memory fallback and the newer kernel's scratch-register lookup remain outside this fixture. All reads, index writes, and reported hashes belong to the software model. The report keeps the synthetic buffer digest separate from the acquisition record's ROM and runtime hashes.

## Reproduce

```sh
python3 tools/robin_discovery_fixture.py
python3 tools/robin_discovery_fixture.py --scenario not-ready
python3 tools/robin_discovery_fixture.py --scenario bad-checksum
python3 -m unittest discover -s tests -p test_robin_discovery_fixture.py -v
```

| Scenario | Observed stop | Bytes read |
|---|---|---:|
| Nominal | `discovery_validated_driver_binding_gated` | 10,240 |
| Not ready | `readiness_unmodeled` | 0 |
| Bad checksum | `invalid_discovery_checksum` | 10,240 |

A zero exit code means the selected scenario reached its expected stop, including the two expected refusals. The nominal run reports 5,123 modeled accesses and trace SHA-256 `a422db3110d7fb597cd4c0993564cb5a1ca61a9c3bd21887955e06300a80e0e0`. The trace digest covers ordered operation, byte offset, and value tuples serialized as compact JSON. The runner executes locally without networking, writes its report to standard output, and leaves no device state to roll back.

## QEMU guest test

**Hypothesis.** On the pinned Alpine guest with AMDGPU disabled, a fixed userspace probe can retrieve the Python fixture's full 10 KiB over the PCI stub's opt-in indexed BAR5 path. Disabling the window should stop at readiness. Corrupting the outer checksum, the IP discovery structure (IPDS) checksum, or the IPDS table bounds should produce distinct rejections. Indexed reads outside the synthetic buffer and direct reads of an unsupported BAR5 offset should be refused by the modeled device.

The [stub build](ROBIN-PCI-STUB.md#reproduce) generates a C header from the Python fixture. The C device exposes two read-only inputs for readiness and memory size, two index latches, and read-only indexed data. Only aligned 32-bit accesses to these registers are modeled. Other operations and out-of-range data requests return a memory transaction error. The index latches clear on reset. The default enumeration profile leaves the whole window disabled.

The [fixed guest probe](robin-pci/discovery-probe.s) is assembled locally and delivered via a read-only virtual FAT drive. The launcher boots the pinned Alpine kernel with the same AMDGPU guards as the enumeration experiment. Inside the guest, the launch script checks those guards again, requires exactly one matching PCI function and an absent AMDGPU module and driver symlink, then enables PCI decoding for the stub and opens its BAR5 resource. For payload reads, the guest verifies the outer signature, declared length and checksum. Alpine reports the byte count and SHA-256 for valid and checksum-rejected payloads. The host compares both against the expected original or bit-flipped Python buffer. The test uses a 90-second boot bound, no guest network, and requires a clean shutdown. Stopping QEMU discards all modeled state.

| Case | Observed outcome | Guest byte count |
|---|---|---:|
| `--discovery on` | `synthetic_discovery_read_driver_gated`, matching the Python buffer SHA-256 | 10,240 |
| `--discovery off` | `discovery_readiness_unavailable`, probe exit 40 | 0 |
| `--discovery bad-checksum` | `discovery_checksum_rejected_driver_gated`, probe exit 43 with the expected changed digest | 10,240 |
| `--discovery out-of-range` | `discovery_range_reads_rejected_driver_gated`, probe exit 45 with three corroborating QEMU refusal records | 0 |
| `--discovery bad-ipds-checksum` | `discovery_ipds_checksum_rejected_driver_gated`, probe exit 47 | 10,240 |
| `--discovery bad-ipds-bounds` | `discovery_ipds_bounds_rejected_driver_gated`, probe exit 48 | 10,240 |
| `--discovery ipds-record` | `synthetic_ipds_record_decoded_driver_gated`, fixture ID `0xff00`, instance 0, version 1.2.3 | 10,240 |

For the IPDS cases, the header generator preserves the table body and recomputes the outer checksum. The checksum case alters the stored IPDS checksum. The bounds case moves the directory offset to the last word of the generated buffer while retaining the original table length. The guest verifies the outer header and checksum first, then bounds the IPDS extent before dereferencing it. It checks the inner checksum, signature, version and declared length on the valid path. The host compares the reported SHA-256 with the exact fault-specific buffer. [IPDS checksum report](robin-pci/discovery-bad-ipds-checksum.json) · [IPDS bounds report](robin-pci/discovery-bad-ipds-bounds.json)

[Enabled report](robin-pci/discovery-on.json) · [Enabled serial inventory](robin-pci/discovery-on.txt) · [Disabled report](robin-pci/discovery-off.json) · [Disabled serial inventory](robin-pci/discovery-off.txt)

The range probe first checks a valid indexed read, then checks the aligned word immediately before the buffer, the word at its exclusive end, and direct BAR5 byte offset `0x8`. The three refused reads returned all ones in this guest. The host requires the modeled device's three refusal records in order, so the guest values alone cannot pass the experiment. [Range report](robin-pci/discovery-out-of-range.json) · [QEMU refusals](robin-pci/discovery-out-of-range-qemu.txt) · [Checksum report](robin-pci/discovery-bad-checksum.json)

### IP record decoding

**Hypothesis.** The guarded Alpine guest can follow the IPDS v2 die entry and decode the fixture's one IP record from the bytes it retrieved over BAR5. It passes only if the guest payload digest matches the full fixture and the emitted hardware ID, instance and version match the independent Python decoder.

The [guest decoder](robin-pci/decode-ipds-record.sh) runs from the same read-only drive after the fixed probe accepts the checksums and table bounds. It bounds the die header and the full record before reading them. It accepts one die, one IP record and one 32-bit base field, and reports only the record identity and version. Unsupported layouts stop at the record without treating its base field as a register address. The die offset is relative to the beginning of the buffer, as in the pinned Linux parser. The report pins the guest decoder alongside the existing probe, QEMU and guest inputs. [Linux parser](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_discovery.c#L867-L920) · [Linux layout](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/include/discovery.h)

Two boots produced identical parsed guest inventories and marked transcript SHA-256 values. This extends the last observed stage to a decoded synthetic IP record. No AMDGPU registration, IP block selection, or subsequent register request was observed. The decoder tests cover unsupported layouts and truncation in local files. The QEMU runs cover the nominal record. [Run report](robin-pci/discovery-ipds-record.json) · [Guest serial inventory](robin-pci/discovery-ipds-record.txt)

Use the launcher from the build instructions with any `--discovery` case above and fresh log and report paths. These cases need `llvm-mc`, `llvm-objcopy`, and `llvm-readelf`. A zero launcher exit means the selected case reached its expected stop. The archives pin the guest probe source and binary, QEMU binary, fixture header, guest inputs, and marked guest transcripts by SHA-256.

**Gate.** This is a userspace read of an original synthetic payload. G3.3 and M5 remain gated. The experiment leaves kernel binding, production device access, vendor payloads, firmware startup, and real hardware behavior outside its scope.

## BAR5 reset regression

**Hypothesis.** A QEMU machine reset invalidates both synthetic index latches. Before reset, programming both indices should expose the discovery signature. After reset, programming only one should return all ones, and adding the other should restore the signature. A second reset checks the opposite order.

The [reset harness](../../tools/robin_pci_reset.py) uses local QTest and QMP sockets with q35/TCG and stopped virtual CPUs. It verifies the PCI ID, reassigns BAR5 and checks the readiness value after each reset so an unmapped BAR cannot satisfy the refusal check. Each reset requires the QMP acknowledgment and host reset event. The runner checks for stopped CPUs before and after resets. The QTest read records the value returned to the bus client. It does not expose the device's internal transaction status. This tests the synthetic QEMU reset callback. Physical Robin reset behavior remains unverified. [Pinned QEMU test client](https://github.com/qemu/qemu/blob/005c61c0ef6f6ae615283440b4bb7be51b2c6ddd/tests/qtest/libqtest.c#L223-L233)

Two local runs against the existing pinned QEMU binary produced byte-identical reports. Both one-latch reads returned `0xffffffff`, and both two-latch reads returned `0x28211407`. There was no guest OS, firmware execution, networking, or passthrough. The runner terminates QEMU and removes its private sockets at exit. [Archived result](robin-pci/index-reset.json)

```sh
python3 tools/robin_pci_reset.py --qemu /path/to/pinned/qemu-system-x86_64
python3 -m unittest discover -s tests -p test_robin_pci_reset.py -v
```

Archive replay requires a QEMU executable with the exact SHA-256 in the archived result. The source build instructions pin the source revision and model. A fresh build may produce a different executable digest, especially on another host, and the harness will stop before launch. The Python regression tests exercise latch sequencing and QMP responses with simulated inputs and can run without the archived executable.

See the [ten follow-up goals](ROBIN-NEXT-GOALS.md) for the evidence required at each step.
