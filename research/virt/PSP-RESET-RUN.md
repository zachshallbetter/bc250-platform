# Robin PSP reset run (VIRT-014)

[Reset-to-loader milestone #176](https://github.com/zachshallbetter/bc250-platform/issues/176) · [Input intake PR #179](https://github.com/zachshallbetter/bc250-platform/pull/179) · Linux x86-64 · 2026-11-24

## Result

The headless PSPEmu harness executed the supplied BC-250 Boot ROM from reset with the researcher's SPI image. Two isolated runs produced the same checkpoint record. The universal Zen 2 PSP profile is the profile under test. Hardware agreement remains unverified.

| Observation | Result in both runs |
|---|---|
| PSP core setup | succeeded |
| First instruction hook | `0xffff0000` |
| Single steps completed before the stop | 27 |
| Instruction hooks reached | 28 |
| Last instruction hook | `0xffff0098` |
| Stop | First unassigned MMIO access, a 4-byte write at `0x03210000` |
| Stock off-chip loader instruction | unobserved |

The instruction hook is invoked before the instruction is completed. The final instruction triggered an unassigned I/O event, so it is counted as reached and excluded from completed steps. The harness stops before requesting another step. It reports the I/O location and width only. The experiment made no claim about bytes transferred on the SPI bus or the result of firmware authentication. The next model question is what hardware region services the observed write.

The synthetic control used an original one-instruction ARM loop and an all-zero flash fixture of the same input sizes. It completed exactly 4,096 steps at the reset address, establishing the instruction budget and validating that the hook records execution. Each run also had a ten-second host timeout. Both firmware inputs were mounted read-only, with no network namespace access, proxy connection, debugger port, or physical device passthrough.

## Flash-image control and register map

The updated observer counted completed reads through PSPEmu's modeled SMN flash aperture without retaining the read data. Two runs each with the researcher SPI image and the pinned stock P3.00 SPI image produced identical checkpoint records. All four stopped at the same unassigned write and reported zero reads through the modeled aperture before the stop. The stock image SHA-256 was `07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c`. The updated executable SHA-256 was `f4746733dee8d9f5b3489ed2780d9dcca4c213c43f8c05e61259dc5b7ad8f1c0`. The synthetic loop still completed its 4,096 steps with zero modeled flash reads.

The run establishes that changing these two SPI inputs does not move the first blocker in the current model. It leaves physical flash behavior and firmware authentication unverified. The pinned Zen 2 profile defines separate status, version and flash locations. A source search of the pinned PSPEmu model, Recon atlas and project research found no assignment for `0x03210000`. Keep the stop at that address until a Robin-specific source establishes the region and the effect of this write. [Pinned PSP profile](https://github.com/cachenetics/PSPEmu/blob/02ec67b95cec401104cec513e569e36da7bb2d48/profiles/amd-psp-zen-2.h) · [Pinned flash model](https://github.com/cachenetics/PSPEmu/blob/02ec67b95cec401104cec513e569e36da7bb2d48/psp-dev-flash.c) · [Recon atlas](https://github.com/cachenetics/recon/tree/803cde4a3f2ffa7e1471822e6a1321fc0d30549c/data/atlas/bc250)

A private, read-only check with the pinned Capstone revision classified the instruction at the stop as a 32-bit ARM store. The early ARM region contains one PC-relative load of the exact `0x03210000` literal into the store's address register. A 4-byte-aligned little-endian literal scan found one occurrence in the Boot ROM and none in either supplied IPL. This supports a deliberate early Boot ROM access. A literal scan can miss computed addresses, and it establishes neither the device identity nor the write's effect. Firmware bytes and disassembly remain private.

## Immediate successors of the first write

A bounded static pass followed the first block after the store and both immediate successors of its first conditional branch. It resolved direct, PC-relative address loads with pinned Capstone and dropped register constants when an instruction overwrote them. The first block reads and then writes a second register within the same 4 KiB page as the stopped write. It performs an OR between those two accesses. Before reaching the first conditional branch it also issues four stores and one load on other MMIO pages. In the two immediate successor blocks, the resolved accesses stay on other MMIO pages. No direct readback of the originally written address was found in the examined blocks.

These are static observations. In the executed baseline, the probe still stops at the original write. The evidence points to a peripheral block with both read and write behavior. The initial write's effect and the meaning of the adjacent register remain unresolved. No register response was injected.

## Inputs and build

| Item | Pin |
|---|---|
| PSPEmu | `02ec67b95cec401104cec513e569e36da7bb2d48` |
| Core and disassembler | Unicorn `a92f86fa7a46c6f8e2c9c0ae254a425557ad1f6b`, Capstone `aed212b618bedbbd2b02ca7773a89e50e039ab0a`, PSP headers `6fce7ed412fe8678d1f7bea7ee3ae079bde056a7` |
| Linked proxy library, unused in the run | `999c25377d2f04f6de790a1c016fed4688a29436`, shared object SHA-256 `f3f9e05c1ffa4d253df536f4d7a9c7fdd6d45e89585ab35082ccc635891a15b9` |
| Runtime | GCC 14.2.0, CMake 4.4.5, bubblewrap 0.12.0, `zen2-standard` |
| First observed executable SHA-256 | `45c325e4b1a3badf9bd1d026e8c4740d1b8807ec248f07e949975730b775c75a` |
| Boot ROM SHA-256 | `3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf` |
| Researcher SPI image SHA-256 | `25081aa6427de5e596286abbba794d8a3792b6360a93fde8255b8a6432bff237` |

The fork's pinned GDB stub was unavailable from its upstream remote. A reachable revision did not match the fork's debugger API. This build excludes the debugger source and library and uses the [reset harness](../../tools/psp_reset_probe.c) in place of the normal CLI entry point. The C core, profile, and virtual device implementations run from the pinned source. The I/O observer records the first access the existing model classifies as unassigned. No firmware or loader bytes are checked into the repository.

## Reproduce the checkpoint

Build in a disposable directory on a Linux x86-64 host with a C compiler, CMake, make, Python, OpenSSL and zlib development files, Git, and bubblewrap. The examples use a POSIX shell for the build and Bash for the run.

```sh
set -eu
project=$PWD
work=$(mktemp -d)
git clone https://github.com/cachenetics/PSPEmu.git "$work/PSPEmu"
git -C "$work/PSPEmu" checkout --detach 02ec67b95cec401104cec513e569e36da7bb2d48
git -C "$work/PSPEmu" submodule update --init capstone unicorn psp-includes
git clone https://github.com/PSPReverse/libpspproxy.git "$work/proxy"
git -C "$work/proxy" checkout --detach 999c25377d2f04f6de790a1c016fed4688a29436
git -C "$work/proxy" submodule update --init
cmake -S "$work/proxy" -B "$work/proxy-build" -DCMAKE_INSTALL_PREFIX="$work/deps" \
    -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_POLICY_VERSION_MINIMUM=3.5
cmake --build "$work/proxy-build" -j4
cmake --install "$work/proxy-build"
make -C "$work/PSPEmu/capstone" -j4
(cd "$work/PSPEmu/unicorn" && UNICORN_ARCHS=arm MAKE_JOBS=4 CFLAGS=-fcommon sh make.sh)
cp "$project/tools/psp_reset_probe.c" "$work/PSPEmu/bc250-reset-probe.c"

python3 - "$work/PSPEmu" <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])
cmake = root / "CMakeLists.txt"
build = cmake.read_text().replace("psp-emu.c", "bc250-reset-probe.c")
cmake.write_text("\n".join(
    line for line in build.splitlines() if all(x not in line for x in ("psp-dbg.c", "/libgdbstub"))
) + "\n")
iom = root / "psp-iom.c"
source = iom.read_text()
anchor = "static void pspEmuIomTraceRegionRead("
assert source.count(anchor) == 1
source = source.replace(anchor, "extern void bc250_note_unassigned(unsigned, bool, uint64_t, size_t);\n\n" + anchor)
marker = '        pszRegId = "<UNASSIGNED>";'
before, between, after = source.split(marker)
iom.write_text(
    before + marker + "\n        bc250_note_unassigned(enmEvtOrigin, false, u64Addr, cbRead);"
    + between + marker + "\n        bc250_note_unassigned(enmEvtOrigin, true, u64Addr, cbWrite);" + after
)
PY

PKG_CONFIG_PATH="$work/deps/share/pkgconfig" cmake -S "$work/PSPEmu" -B "$work/build" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5
cmake --build "$work/build" -j4
```

Use verified, private copies for `rom` and `spi`. The following mounts only the runtime, two files, and required system libraries. It retains checkpoint lines from the observer.

```bash
set -o pipefail
rom=/private/path/rom250.bin
spi=/private/path/bc250_clean.bin
timeout 10 bwrap --unshare-all --die-with-parent --new-session --clearenv \
    --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --proc /proc --dev /dev \
    --ro-bind "$work/build/PSPEmu" /pspemu --ro-bind "$work/deps/lib" /libraries \
    --setenv LD_LIBRARY_PATH /libraries \
    --ro-bind "$rom" /rom.bin --ro-bind "$spi" /spi.bin \
    -- /pspemu /rom.bin /spi.bin 2>/dev/null | grep -E '^BC250 (configuration_status|core_setup_status|stop|first_pc|next_pc|modeled_flash_reads|io_origin)='
```

The startup record should report core status 0, then `stop=unassigned_io`, `completed_steps=27`, `instructions_reached=28`, and `modeled_flash_reads=0`. The process exit code reflects whether the harness completed its measurement. The `stop` field is the firmware checkpoint result. Remove the disposable build afterwards.
