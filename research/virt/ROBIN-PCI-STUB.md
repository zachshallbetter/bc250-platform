# Robin PCI enumeration in the Alpine guest

[VIRT-007](https://github.com/zachshallbetter/bc250-platform/issues/104) · L0 · [Acquisition profile](robin-acquisition-evidence.json) · [Boot report](robin-pci/report.json) · [Guest serial inventory](robin-pci/serial.txt).

The pinned Alpine 3.24.4 virt guest booted to a serial shell and shut down cleanly under QEMU q35/TCG. Linux enumerated `1002:13fe` at the guest-assigned address `0000:00:01.0`, with subsystem `1022:0000`, revision `00`, VGA class `030000`, and these four assigned regions.

| BAR | Guest-observed size | Type |
|---|---:|---|
| 0 | 256 MiB | 64-bit prefetchable memory |
| 2 | 2 MiB | 64-bit prefetchable memory |
| 4 | 256 bytes | I/O |
| 5 | 512 KiB | 32-bit non-prefetchable memory |

## Experiment

| Item | Scope |
|---|---|
| Hypothesis | Adding the unit A identity and fixed BAR layout is sufficient for an ordinary q35 Linux boot to enumerate the Robin-shaped PCI function without a driver binding. |
| Expected result | One matching function, every expected BAR size and type, no driver link, no AMDGPU module, no DRM nodes, and clean shutdown. A control boot without the stub should still boot and report no matching function. |
| QEMU | Patched upstream `v11.1.3` at `005c61c0ef6f6ae615283440b4bb7be51b2c6ddd`, x86-64 q35/TCG. Host build and stub source digests are in the report. The experiment used one ARM64 macOS host. [QEMU revision](https://github.com/qemu/qemu/tree/005c61c0ef6f6ae615283440b4bb7be51b2c6ddd) |
| Guest | Alpine image, kernel and initramfs are pinned by SHA-256. The ISO's kernel configuration marks `CONFIG_DRM_AMDGPU` unset. The launcher also passes and checks `nomodeset`, `module_blacklist=amdgpu`, and `initcall_blacklist=amdgpu_init`. |
| Stop and rollback | A 90-second deadline bounds the boot. The runner preserves the serial log on failure and refuses to pass a missing or ambiguous identity, incomplete or mismatched resources, a missed guard, or observed driver activity. The ISO is read-only. Stop QEMU or discard the local build to revert the experiment. |

The [C device](robin-pci/robin-pci-stub.c) uses basic PCI configuration space and rejects accesses to every BAR body by default. It supplies fixed current sizes as a conventional PCI function on q35. Resizable BAR capability, PCIe link behavior, interrupts, DMA, firmware and display remain outside its scope. The explicit discovery option exposes only the [synthetic BAR5 window](ROBIN-DISCOVERY-FIXTURE.md#qemu-guest-test). No PCI or GPU capability gate is promoted. [Fidelity gates](FIDELITY-GATES.md)

This establishes an OS boot with the Robin enumeration stub attached. Full BC-250 platform modeling and authentic BIOS boot are separate milestones. [Authentic boot feasibility](BOOT-FEASIBILITY.md)

Two stub boots produced the same parsed inventory and marked transcript SHA-256. The same patched binary, kernel, and options booted and shut down without the stub in the control run. The parser classified that control as `robin_identity_missing_or_ambiguous`. [Control serial inventory](robin-pci/control-serial.txt)

## Reproduce

Build the fixture in a fresh QEMU checkout with the upstream build dependencies and Meson and Ninja on `PATH`. The commands below expect to start at the BC-250 repository root. Set `ISO` to the verified Alpine virt image and use a fresh scratch directory.

```sh
repo="$PWD"
scratch="$(mktemp -d)"
git clone --depth 1 --branch v11.1.3 https://github.com/qemu/qemu.git "$scratch/qemu"
test "$(git -C "$scratch/qemu" rev-parse HEAD)" = 005c61c0ef6f6ae615283440b4bb7be51b2c6ddd || exit 1
cp "$repo/research/virt/robin-pci/robin-pci-stub.c" "$scratch/qemu/hw/misc/"
python3 tools/robin_discovery_fixture.py --qemu-header > "$scratch/qemu/hw/misc/robin-discovery-data.h"
printf "\nsystem_ss.add(when: 'CONFIG_PCI', if_true: files('robin-pci-stub.c'))\n" >> "$scratch/qemu/hw/misc/meson.build"
mkdir "$scratch/qemu/build" "$scratch/guest"
(
    cd "$scratch/qemu/build"
    ../configure --target-list=x86_64-softmmu --without-default-features --enable-system --enable-tcg --enable-pixman --enable-vvfat --disable-werror
    ninja qemu-system-x86_64
)
bsdtar -xf "$ISO" -C "$scratch/guest" boot/vmlinuz-virt boot/initramfs-virt
python3 tools/robin_pci_boot.py --qemu "$scratch/qemu/build/qemu-system-x86_64" \
    --image "$ISO" --kernel "$scratch/guest/boot/vmlinuz-virt" --initrd "$scratch/guest/boot/initramfs-virt" \
    --log "$scratch/serial.txt" --output "$scratch/report.json"
python3 -m unittest discover -s tests -p test_robin_pci_boot.py -v
```

The workbench's local QEMU lab runs the same boot as its `robin_pci_boot` experiment and shows it live ([Cloud workbench § Local QEMU lab](../../docs/CLOUD-WORKBENCH.md#local-qemu-lab-virt-009)). The launcher supplies fixed guest arguments and uses the existing serial smoke harness with networking disabled. The archived serial file contains the marked inventory excerpt. The report carries separate digests for the excerpt and the full local transcript.
