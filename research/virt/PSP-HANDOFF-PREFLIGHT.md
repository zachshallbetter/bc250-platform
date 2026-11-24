# Robin PSP handoff preflight (VIRT-014)

[Issue #170](https://github.com/zachshallbetter/bc250-platform/issues/170) · Linux x86-64 · 2026-11-24

The experiment reached PSPEmu configuration and file loading with synthetic inputs. Stock Robin firmware execution remains unverified. The first missing authentic cold-boot input is the on-chip ROM. The off-chip start accepts a flash path at configuration time, but P3.00 bootloader execution and a matching service-page handoff are unverified.

## Scope and source pins

**Hypothesis.** The fork rejects on-chip mode without a ROM and trusted-OS mode without a separate binary. The public traces can corroborate some P3.00 address ranges but cannot establish a complete cold-boot read sequence.

- [PSPEmu fork](https://github.com/cachenetics/PSPEmu/tree/02ec67b95cec401104cec513e569e36da7bb2d48), configuration probe built from unmodified `psp-cfg.c`, `psp-profile.c` and `os/file.c` with the pinned `psp-includes` gitlink `6fce7ed412fe8678d1f7bea7ee3ae079bde056a7`. The probe explicitly selected `zen2-standard`, a generic upstream PSP profile. The fork's built-in profile list does not define a Robin preset.
- [Stock P3.00 metadata](../../apps/bc250-cloud/python/profiles/stock-p3.00.json), export SHA-256 `60a315081961e03152bf2f35be3f84033e50fe118936aee2e6beabdff8fca172`; recorded source image SHA-256 `07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c`. The trace comparison reads only this JSON export and the public CSV logs.
- [Recon Robin 1.00/R14 profile](https://github.com/cachenetics/recon/blob/803cde4a3f2ffa7e1471822e6a1321fc0d30549c/profiles/bc250-r14.json), distinct from stock P3.00. The source names a private flash image, trusted-OS body and two x86 handoff files. Their presence and digests were unverified in this experiment.

## Public on-chip ROM search

See the [ROM intake record](PSP-ROM-INTAKE.md) for the later private attachment inventory and verification procedure. The public search results below describe what the public sources establish.

The public search located a firsthand report of a Robin PSP mask-ROM recovery. A downloadable image with a verified digest and silicon revision remains unavailable. A separate lead is the community guide's attribution to duggasco and mrfrakes. The entry supplies neither a primary capture nor a link to an artifact. I checked the public default-branch trees and release listings of both duggasco BC-250 projects and the PSPEmu, Recon, and Project Ariel repositories. The published trees and listings yielded no separately identified on-chip ROM. The public GitHub account with the mrfrakes handle lists an unrelated U-Boot project. Its connection to the guide's contributor is unverified. [Pinned guide entry](https://github.com/katzzero/bc250-unofficial-community-guide/blob/de8b7e53f04a03ed8f00c05dc53b9ee6d7a1d09c/02-bios-and-firmware.md#L693) · [Core unlock](https://github.com/duggasco/bc250-core-unlock/tree/908734b6f78735360382efb8f416dd3f7e1c5e84) · [CU unlock](https://github.com/duggasco/bc250-40cu-unlock/tree/ae7c30c78e253a5e2c6af0e9c090f807b825191c) · [Project Ariel](https://github.com/cachenetics/project-ariel/tree/97b8692f16a00c0d2e25c813639cec38479078b0)

The earliest public copy located in the guide's history is the May 22, 2026 commit for the May 20–22 Discord export cycle. The July 9 revision identifies an active CPU core-unlock discussion in the BC250 Community Discord `project-forums` channel. This establishes a discussion to check and the date by which the claim was public. The guide revisions give no original message permalink, dump attachment, hash, or silicon revision. The public BC-250 Hub wiki repeats the guide's attribution. [May 22 guide](https://github.com/katzzero/bc250-unofficial-community-guide/blob/b4731175364523575efe5f4dbbd906c295c87246/02-bios-and-firmware.md#L319) · [July 9 forum reference](https://github.com/katzzero/bc250-unofficial-community-guide/blob/3fb80344194e5bf90cc8d6c95de61b136f63fc01/02-bios-and-firmware.md#L399) · [Hub wiki](https://bc-250.com/wiki?article=bios%2F02-bios-and-firmware)

The deeper pass inspected historical path names across the public branches and tags of seven relevant repositories, including the non-default PSPEmu branches. Across 686 commits, the only matching firmware filenames were labeled ABL or SMU in `lorek123/bc250-notes`. The GitHub release listings for these seven repositories were empty. The Internet Archive metadata query for Cyan Skillfish firmware or ROM returned zero entries. These are filename and metadata checks. They cannot establish the contents of a private attachment or an artifact published under an unrelated name. [PSPEmu branches](https://github.com/cachenetics/PSPEmu/branches) · [BC-250 research notes](https://github.com/lorek123/bc250-notes) · [BC-250 PSP driver](https://github.com/Keshas-dev/AMD-BC-250-PSP-Driver)

The BIOS catalog identifies the files called Robin3.00 and Robin5.00 as 16 MiB off-chip SPI images. Recon's Robin 1.00/R14 profile separately identifies its flash image and trusted-OS body. Neither source establishes the on-chip ROM required by the fork. [BC-250 BIOS catalog](https://elektricm.github.io/amd-bc250-docs/bios/flashing/) · [Recon input profile](https://github.com/cachenetics/recon/blob/803cde4a3f2ffa7e1471822e6a1321fc0d30549c/profiles/bc250-r14.json)

The outstanding provenance evidence is a primary reference identifying which boot stage was examined. For a ROM candidate, record the board and silicon revisions, exact byte length, SHA-256, an acquisition provenance reference, and permission for offline reuse. Keep any firmware bytes outside the repository.

### Independent sources

- **Positive Labs, January 22, 2026.** Researcher `15432` reports first recovering the BC-250's off-chip IPL and later recovering the on-chip mask ROM. The closing comparison describes a complete match with a previously obtained AMD 4700S Boot ROM. This is firsthand evidence for the tested samples and predates the May guide. The publication includes a comparison screenshot but provides no downloadable ROM, full-image digest, silicon stepping, or reuse terms. Treat the 4700S as a second provenance lead pending a digest and revision check. [Positive Labs report](https://habr.com/ru/companies/pt/articles/979470/#:~:text=Сравнил%20с%20бутромом) · [Author index](https://habr.com/en/users/15432/articles/)
- **AMD 4700S lead.** The Positive Labs report cites tihmstar’s December 2025 39C3 presentation for prior 4700S research. It does not name the supplier of the exact 4700S image used in its final comparison. The checked conference listings, tihmstar public repository and gist indexes, and links on the Positive Labs article yielded no verified mask-ROM download or digest. AMD's 4700S support page lists BIOS C0A and drivers. A desktop-kit BIOS archive belongs to the off-chip firmware category. The provenance to request is the full-image SHA-256 and byte length for both samples, their silicon revisions, and any documented conditions for authorized research access. [39C3 speaker listing](https://fahrplan.events.ccc.de/congress/2025/fahrplan/speaker/speaker_468f9f63-fce4-5681-a397-1626c64d3177) · [tihmstar public projects](https://github.com/tihmstar) · [AMD 4700S downloads](https://www.amd.com/en/support/downloads/drivers.html/processors/desktop-kits/amd-4700s.html)
- **Linux AMD Secure Processor support.** Mattia Tadini's BC-250 patch submission records the host-facing PSP interface on physical hardware. It provides an independent reference for Linux-side behavior on an already booted board. [Linux kernel mailing list](https://lkml.iu.edu/2609.2/10354.html)
- **Vendor provenance.** AMD's hardware validated boot diagram distinguishes the on-chip Boot ROM from the off-chip loader. The diagram describes AMD's general architecture. ASRock Rack's technical support form is a vendor route for requesting documentation, a firmware fingerprint, or permitted research access for a specific board revision. [AMD architecture reference](https://uefi.org/sites/default/files/resources/UEFI_PlugFest_AMD_Security_and_Server_innovation_AMD_March_2013.pdf) · [ASRock Rack support](https://event.asrockrack.com/tsd.asp)

## Configuration results

Each row uses the same 21-byte text fixture as the flash file (SHA-256 `ccc2946303b770e0f9fb13280beddf3c15f01ea13df6efbbf73f46af3adfa970`). In the last two rows the same file is supplied as a placeholder for the extra argument. The probe exits after configuration parsing and file loading. It links no instruction engine or proxy runtime.

| Mode | Extra argument | Status | Result |
|---|---|---:|---|
| `on-chip-bl` | omitted | 1 | Requires a separate on-chip bootloader binary. A verified Robin ROM image and its reuse terms are still missing. |
| `sys` | omitted | 0 | Opens the flash file. Further initialization would need to resolve the off-chip loader from the flash directory. The existing P3.00 profile records that entry's header as unknown. |
| `trusted-os` | omitted | 1 | Requires an explicit binary input. The config path does not select the trusted OS from flash. |
| `on-chip-bl` | synthetic file | 0 | Reads a file at the ROM input path. |
| `trusted-os` | synthetic file | 0 | Reads a file at the binary input path. |

The generated Boot ROM Service Page is a fourth, separate artifact. The fork constructs it from profile and flash-directory information during CCD initialization for off-chip and later starts, with an option to supply a page. The probe stops before CCD initialization. A captured Robin page and evidence of its compatibility with the P3.00 loader remain missing. [CCD initialization](https://github.com/cachenetics/PSPEmu/blob/02ec67b95cec401104cec513e569e36da7bb2d48/psp-ccd.c#L630-L710) · [Service-page generator](https://github.com/cachenetics/PSPEmu/blob/02ec67b95cec401104cec513e569e36da7bb2d48/psp-brsp.c#L44-L97) · [P3.00 directory audit](../firmware/PSP-DIRECTORY-P3.00.md)

## Public SPI capture comparison

An overlap means a nonempty opcode `0x03` read inside the 16 MiB image intersects the P3.00 range. Indices are one-based among those filtered rows in capture order. The three conventional captures share the order shown for the trusted-OS range, PSP directory, BIOS directory and final APCB read. Both cold runs also show a smaller APCB read before the first trusted-OS overlap. The warm run has one APCB read.

| Capture | Reads | First tOS / PSP dir / BIOS dir overlap | Reads starting at APCB `0xab1000` (bytes) | Final PIO overflow |
|---|---:|---|---|---:|
| boot7 cold | 314 | 209 / 276 / 279 | 484, 8033 | 383613 |
| boot8 warm | 172 | 83 / 142 / 144 | 8026 | 385680 |
| boot9 cold | 197 | 104 / 169 / 170 | 488, 8030 | 348013 |
| boot11 cold dry run | 124 | 23 / 85 / 86 | 411, 8042 | unavailable |

None of the filtered reads overlaps the four-byte Embedded Firmware Structure signature or the stock P3.00 off-chip bootloader slot. The conventional traces report zero transaction drops in their final counters but also substantial PIO overflows. The dry run has command errors and only initial counters, so it is excluded from the conventional comparison. The recorded addresses corroborate some flash layout details. The traces contain no payload bytes, their board image hash is unverified, and omissions cannot establish that a stage was skipped. [Pinned public captures](https://github.com/cachenetics/recon/tree/803cde4a3f2ffa7e1471822e6a1321fc0d30549c/recon/data/spi-traces/2026-05-25)

## Reproduce locally

Run from the repository root with Git, cc, curl and Python 3. The temporary directory holds only open source, trace metadata and synthetic bytes. No firmware is needed. The script prints the temporary directory so you can remove it after comparing the results.

```sh
(
set -eu
work=$(mktemp -d)
printf 'Preflight files: %s\n' "$work"
git clone -q https://github.com/cachenetics/PSPEmu.git "$work/PSPEmu"
git -C "$work/PSPEmu" checkout -q --detach 02ec67b95cec401104cec513e569e36da7bb2d48
git -C "$work/PSPEmu" submodule update --init --depth 1 psp-includes
mkdir "$work/traces"
trace_url=https://raw.githubusercontent.com/cachenetics/recon/803cde4a3f2ffa7e1471822e6a1321fc0d30549c/recon/data/spi-traces/2026-05-25
for trace in boot11-cold-dryrun boot7-cold boot8-warm boot9-cold; do
    curl -fsSL "$trace_url/$trace.csv" -o "$work/traces/$trace.csv" || exit 1
done
cat > "$work/probe.c" <<'C'
#include <stdlib.h>
#include <psp-cfg.h>
#include <psp-dbg-hlp.h>
#include <psp-trace.h>

/* Fail if an unrelated trace or debugger path is reached. */
int PSPEmuTraceSeverityStringQueryEnum(const char *name, PPSPTRACEEVTSEVERITY severity) { abort(); }
int PSPEmuTraceOriginStringQueryEnum(const char *name, PPSPTRACEEVTORIGIN origin) { abort(); }
uint32_t PSPEmuDbgHlpRelease(PSPDBGHLP debugger) { abort(); }

int main(int argc, const char **argv)
{
    PSPEMUCFG config = {0};
    int result = PSPCfgParse(&config, argc, argv);
    if (result == 0)
        PSPCfgFree(&config);
    return result == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
C
(
    cd "$work/PSPEmu" || exit 1
    cc -DIN_PSP_EMULATOR -Iinclude -Ipsp-includes ../probe.c \
        psp-cfg.c psp-profile.c os/file.c -o ../probe
) || exit 1
printf 'synthetic file input\n' > "$work/fixture.bin"
python3 - "$work" <<'PY'
import subprocess
import sys
from pathlib import Path

work = Path(sys.argv[1])
fixture = str(work / "fixture.bin")
for mode, extra, expected in [
    ("on-chip-bl", [], 1),
    ("sys", [], 0),
    ("trusted-os", [], 1),
    ("on-chip-bl", ["--on-chip-bl", fixture], 0),
    ("trusted-os", ["--bin-load", fixture], 0),
]:
    result = subprocess.run(
        [work / "probe", "--psp-profile", "zen2-standard", "--flash-rom", fixture,
         "--emulation-mode", mode, *extra],
        capture_output=True, text=True,
    )
    print(mode, extra[:1], result.returncode, result.stderr.strip())
    assert result.returncode == expected
PY

python3 - apps/bc250-cloud/python/profiles/stock-p3.00.json "$work/traces" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

profile_raw = Path(sys.argv[1]).read_bytes()
expected_profile = "60a315081961e03152bf2f35be3f84033e50fe118936aee2e6beabdff8fca172"
if hashlib.sha256(profile_raw).hexdigest() != expected_profile:
    raise SystemExit("P3.00 profile SHA-256 differs from the pinned export")
profile = json.loads(profile_raw)
layout = profile["amd_layout"]
directories = {item["signature"]: item for item in layout["directories"]}
psp = {item["type"]: item for item in directories["$PSP"]["entries"]}
bios = {item["type"]: item for item in directories["$BHD"]["entries"]}
entries = [("EFS", layout["efs_offset"], 4)]
for name, directory in directories.items():
    entries.append((name, directory["offset"], 16 + (24 if name == "$BHD" else 16) * directory["entry_count"]))
for name, item in (("BL", psp[1]), ("tOS", psp[2]), ("APCB", bios[0x60])):
    entries.append((name, item["offset"], item["size"]))

trace_digests = {
    "boot11-cold-dryrun.csv": "4021a7f9a1a8f23cb4af2bf7f54258555953b745e1b390cc7239b4b4680145bc",
    "boot7-cold.csv": "db5473431d6cc58296354a001b61e13b74d3fcf0a9134698a348b87938dd369b",
    "boot8-warm.csv": "856a378052f86e8fc20eb7a77873b8fb1371b5a2a250131e5f23fd752beec0e2",
    "boot9-cold.csv": "0ce97f00114303f1bf973fc70eff1e498ed52f251edfb03a60ba0e259a6c58ad",
}

for name, expected_digest in trace_digests.items():
    path = Path(sys.argv[2]) / name
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_digest:
        raise SystemExit(f"{name}: SHA-256 differs from the pinned trace")
    lines = raw.decode().splitlines()
    reads = []
    for line in lines:
        if line and not line.startswith("#"):
            ts, opcode, address, size = (int(field, 0) for field in line.split(","))
            if opcode == 3 and size and address + size <= profile["source"]["size"]:
                reads.append((ts, address, size))
    print(path.name, digest, len(reads))
    for name, start, size in entries:
        hits = [(index, address, length) for index, (_, address, length) in
                enumerate(reads, start=1) if address < start + size and start < address + length]
        if hits:
            index, address, length = hits[0]
            print(f"  {name:<4} #{index:<3} {address:#08x} +{length}, {len(hits)} hits")
        else:
            print(f"  {name:<4} no overlap")
    apcb = bios[0x60]["offset"]
    print("  APCB reads at entry start:", [length for _, address, length in reads if address == apcb])
    stats = [line for line in lines if line.startswith("# stats:")]
    print(" ", stats[-1] if stats else "(no counters)")
PY
)
```
