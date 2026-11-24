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
