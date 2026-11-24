# AMDGPU probe boundary (VIRT-007)

Follow-up evidence and the synthetic indexed-read experiment are in [Robin acquisition](ROBIN-ACQUISITION.md) and [Robin discovery fixture](ROBIN-DISCOVERY-FIXTURE.md). This report retains the original QEMU inventory result.

The subsequent [Robin PCI stub](ROBIN-PCI-STUB.md) enumerates the source-qualified identity and four BARs in Alpine while driver binding remains gated.

[Issue #104](https://github.com/zachshallbetter/bc250-platform/issues/104) · **L0, off-device** · project base `da677122468a39f3e6202e4801b39c42da9d0281`.

The pinned guest enumerated QEMU's `edu` PCI function at `0000:00:01.0` (`1234:11e8`, class `00ff00`). The same inventory contained neither `1002:13fe` nor the other Skillfish2 ID, `1002:143f`. Two independent boots agreed on the inventory and stop reason, `robin_pci_function_absent`. The last observed stage was **generic PCI enumeration**. The first unavailable interface was a **Robin PCI function**. No AMDGPU request was observed, so a particular register or firmware request cannot be named as a runtime failure.

The guest reported `6.18.60-0-virt`, `x86_64`, no `/sys/module/amdgpu`, and no DRM card or render device nodes. These are observations of this guest at inventory time. They do not establish how its kernel was configured or whether another guest would have the driver available. [Run record](amdgpu-probe/inventory.json) · [Guest serial inventory](amdgpu-probe/serial.txt).

## Experiment

| Item | Scope |
|---|---|
| Hypothesis | A pinned q35 guest with VIRT-003's unmodified `edu` device can enumerate PCI, but it cannot reach a Robin-specific driver match without a matching virtual PCI function. |
| Positive control | Expect QEMU `edu` as `1234:11e8`, class `00ff00`, in guest sysfs. A missing control invalidates the negative observation. |
| Stop condition | Stop on an incomplete transcript, unsuccessful boot, unexpected Skillfish2 identity, or successful inventory with Robin absent. A timeout retains the serial log and yields `guest_inventory_unavailable`. |
| Environment | [VIRT-001's pinned Alpine ISO and QEMU binary](QEMU-BASELINE.md), QEMU 11.1.3, q35/TCG, no network or passthrough. The harness adds only `-device edu`. |
| Guest operations | Read the baseline inventory, check AMDGPU module presence in sysfs, and list existing DRM character-device names. The harness does not load modules, open GPU device nodes, access MMIO directly, supply firmware, or submit graphics commands. |
| Recovery | QEMU exits after guest shutdown or is killed at 90 seconds. The ISO is read-only and host hardware is outside the experiment. No board rollback is required. |

## Source-backed probe matrix

The source column describes upstream Linux at `4843f6873f7c4835e62f2c73ba0fd538e57a2f22`, the VIRT-002 pin. The guest kernel above is a separate build. Software, hardware, and late initialization can interleave across IP blocks. The rows describe evidence boundaries, not a fixed order for every AMDGPU device.

| Stage | Source-backed requirement | VIRT-007 result |
|---|---|---|
| PCI enumeration | A PCI function with readable configuration identity and class. The VIRT-003 control deliberately uses the QEMU `edu` identity. [Control contract](PCI-SPIKE.md) | **Observed for edu.** Its resources and behavior belong to QEMU's test device. |
| Robin match and driver probe | The PCI ID table associates `1002:13fe` with `CHIP_CYAN_SKILLFISH\|AMD_IS_APU`. Probe enables the device and enters the KMS load path. The project has a community report of the board ID. [PCI ID entry](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_drv.c#L2222) · [Probe](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_drv.c#L2489-L2505) · [VIRT-002 contract](ROBIN-DEVICE-CONTRACT.md) | **Blocked at PCI match.** Neither Skillfish2 PCI ID appeared. |
| BAR and register access | Device initialization maps the PCI register aperture before early IP initialization. Linux describes how it consumes the BAR; Robin's implemented size, register behavior and reset values need independent evidence. [MMIO map](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_device.c#L3927-L3942) | **Unreached.** First prospective device contract after PCI match. |
| IP discovery | Device init sets the Skillfish2 flag and the discovery branch reads runtime IP information. The default Skillfish2 path consumes a memory-backed discovery table and validates its binary signature and checksums. The nearby hard-coded legacy Skillfish branch is different. [APU flag](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_device.c#L1548-L1553) · [Table read and checks](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_discovery.c#L756-L802) · [Skillfish2 dispatch](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_discovery.c#L3660-L3673) | **Unreached.** No BC-250 discovery table or transport verified. |
| Firmware and reset | The graphics and SDMA source names Skillfish2 firmware. Initialization can invoke an ASIC reset, and GPU posting depends on VBIOS if the ASIC requires posting. Individual firmware requests depend on the discovered blocks and driver path. [GC firmware names](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/gfx_v10_0.c#L258-L263) · [SDMA names](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/sdma_v5_0.c#L55-L56) · [Reset and posting](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_device.c#L4056-L4102) | **Unreached.** No firmware acquired or run. Names alone do not establish loading, reset, or posting behavior. |
| Memory and interrupts | Initialization checks IOMMU direct mapping. GMC uses a framebuffer aperture and GART, and the IRQ path allocates a PCI interrupt vector and registers a handler. [IOMMU check](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_device.c#L3975-L3983) · [GMC and GART](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/gmc_v10_0.c#L690-L743) · [IRQ setup](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_irq.c#L358-L399) | **Unreached.** No Robin memory translation or interrupt completion tested. |
| Rings and DRM exposure | The graphics IP initializes rings and tests their progress. PCI probe calls `drm_dev_register` after KMS load succeeds. DRM node exposure alone supplies no workload result. [Ring init](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/gfx_v10_0.c#L4650-L4716) · [Ring tests](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/gfx_v10_0.c#L7278-L7291) · [DRM registration](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_drv.c#L2497-L2505) | **Unreached.** No Robin driver bind, DRM registration, ring test, or userspace queue submission. |
| Correct outputs | Rendering, VCN, Vulkan, and ROCm each need checked outputs before functional claims. [Fidelity gates](FIDELITY-GATES.md) | **Blocked.** Neither behavior nor physical fidelity was tested. |

Re-fetched and checked the pinned `amdgpu_drv.c`, `amdgpu_device.c`, `amdgpu_discovery.c`, `gfx_v10_0.c`, and `sdma_v5_0.c` SHA-256 values against the [VIRT-002 source registry](robin-device-contract.json). The same revision's `gmc_v10_0.c` and `amdgpu_irq.c` digests are `963355a578ccbe65ce57a2cb3e5d5afeed0ec5598662985e02377ecbd317eba6` and `129946b79c3f3fe82bd80f85b5698b44a65f51893e0fef6c9a3b2f093d8acf57`.

## Reproduce

```sh
python3 tools/amdgpu_probe_boundary.py \
  --image firmware-dumps/virt/alpine-virt-3.24.4-x86_64.iso \
  --log /tmp/virt007-serial.txt --output /tmp/virt007-inventory.json
python3 -m unittest discover -s tests -p test_amdgpu_probe_boundary.py -v
```

Use fresh output paths and the exact QEMU binary from the baseline on `PATH`. The CLI refuses a binary or ISO whose SHA-256 differs. Exit zero means the expected negative boundary was observed with the control present. The archived serial file is the marked inventory excerpt; the JSON distinguishes its digest from the digest of the complete local log.

**Decision.** Keep the AMDGPU probe at no-go under M5. Before presenting a Robin-compatible ID to AMDGPU, acquire source-qualified PCI identity, BAR and initial register semantics, and the provenance and transport of the IP discovery table. A later guest run also needs a pinned AMDGPU-enabled kernel and explicit stop rules for the first unmodeled response. Reusing VIRT-006's instruction decoding supplies no device-handshake behavior.
