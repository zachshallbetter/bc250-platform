# BC-250 subsystem research

November 21, 2026 · [Machine-readable registry](registry.json) · [Acquisition and validation checklist](ACQUISITION.md)

The P3.00 pair contains inspectable host firmware and board configuration. The separate Nuvoton EC image is the largest unfilled executable acquisition gap. The power stages, memory packages and PCIe mux have different evidence requirements. Main contains source-derived board topology and synthetic behavior. PR #91 (since merged) added an interface model for setup menus and storage. Training, boot execution, power control and codec output remain unverified.

The [P3.00 consumer trace](P3-CONSUMER-TRACE.md) adds code references for the APCB directory readers, AMD CBS field serialization and Nuvoton host initialization. It also records the bounded search for the separate EC program. The [memory consumer trace](P3-MEMORY-CONSUMERS.md) identifies two x86 record readers and four ARM MEMG lookup paths.

See [Robin PSP boot and GDDR6 initialization evidence](ROBIN-BOOT-EVIDENCE.md) for public emulator, SPI and measured POST sources and the follow-up tickets.

## Merged evidence since this pass

This research was first written against `main` at `2173ff9` and has been rebased onto `main` at `50a238a`. Work merged in between closes or narrows several gaps below, and the registry cites each record as a source:

- **PSP and boot:** [CAP-017 PSP/BHD directory inventory](PSP-DIRECTORY-P3.00.md) and [CAP-021 PSP boot-chain model](PSP-BOOT-CHAIN.md); [VIRT-004 boot feasibility](../virt/BOOT-FEASIBILITY.md).
- **Setup consumers:** [CAP-018 setting dependencies](SETTING-DEPENDENCIES.md), which confirms the CBS IDS NV ids this trace reports and adds the AMI Setup SVM/IOMMU/Memory Clock readers.
- **SMU:** [CAP-020 SMU model](SMU-MODEL.md).
- **Community toolkits:** [source audit of five BC-250 toolkits](COMMUNITY-TOOLKITS-2026-12-04.md), with the SMU image and `AmdSetup` UMA offsets checked against the board's SPI backup.
- **Windows driver:** [source audit of the Nagi amdgpu-wddm driver and installer](NAGI-WINDOWS-DRIVER-2026-12-06.md): default GPU voltage above this board's measured stock, Smart App Control turned off permanently, the author's certificate trusted machine-wide; no SPI or firmware writes shipped.
- **APCB and memory:** [CAP-022 APCB memory model](APCB-MEMORY-P3.00.md), which decodes the token records, including the MEMG `0x31`/`0x50` layouts.
- **Nuvoton host side:** [CAP-019 NCT6686D BIOS initialization](NCT6686D-BIOS-INIT.md), plus [VIRT-011](VIRT-011-NCT6686D-EXEC.md) and [VIRT-012](VIRT-012-FANTUNING-EXEC.md) sandboxed PEIM runs. The EC program is still missing.
- **Virtual platform:** [VIRT-001](../virt/QEMU-BASELINE.md), [VIRT-002](../virt/ROBIN-DEVICE-CONTRACT.md), [VIRT-003](../virt/PCI-SPIKE.md), [VIRT-005](../virt/BUS-TRACE-REPLAY.md), [VIRT-006](../virt/GFX1013-FEASIBILITY.md), [VIRT-007](../virt/AMDGPU-PROBE-BOUNDARY.md), [VIRT-008](../virt/PERIPHERAL-MAP.md), [VIRT-010](../virt/FIDELITY-GATES.md) and [VIRT-013](../virt/parity/PAIRED-COMPARISON.md).

## Local evidence and repository boundary

- Audited private `main` at `2173ff900842adef3b9cf6ea34b29f6eccc69bbc`. It contains GenCAD extraction/tests, a Python-first synthetic workbench, a Rust scaffold, source dossiers and the canonical backlog. The ignored full CAD, BIOS dumps and private profiles are external inputs. [Repository tree](https://github.com/zachshallbetter/bc250-platform/tree/2173ff900842adef3b9cf6ea34b29f6eccc69bbc)
- At the time of this audit, the BIOS agent's two commits were in open PR #91 at `0477793eae2611c202d0e464c11cecff0a920b06`, which has since merged. Reused its extractor v0.1 and private profile format. Each profile inventories 254 modules. The comparison reports no modules added or removed, with AMITSE and Setup changed. Current-NVRAM comparisons show 1,133 AMD CBS and 141 Setup matches. A further one and three questions respectively had no comparable default. Module names are investigation anchors. [BIOS PR](https://github.com/zachshallbetter/bc250-platform/pull/91)
- Independently downloaded the upstream CAD and matched its SHA-256 to the archived complete upload, `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8`, 1,923,019 bytes. The project parser returned 2,163 components, 1,446 nets and 9,617 nodes with zero integrity errors. The source filename says r1.00, while the file header revision is NA. [CAD source and prior archive](../board/sources.json) · [Physical variants](../chips/VARIANTS.md)
- Independently hashed both local 16 MiB ROMs. Stock P3.00 is `07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c`. Modded P3.00 is `48fbe5d366e6a56e2fdffdca848426216ba1f083610dab63db89d2f4e6c940b5`. These match published community digests. P2.00 and P5.00 hashes are source-reported. Reference ROM provenance does not establish the contents of a particular board. [Pinned checksum table](https://github.com/elektricM/amd-bc250-docs/blob/954b706f0f2a426385229507c1acba00cc812f66/docs/bios/flashing.md)

## P3.00 AMD and APCB findings

The EFS is at `0x820000`. The exporter identifies a 19-entry `$PSP` at `0x8e0000` and a four-entry `$BHD` at `0xab0000`. Every positive-size entry with a resolved in-image offset compared byte-identical between the two profiles' source images. The registry records SHA-256 for eight selected raw ranges. Raw hashes include wrappers and padding, and directory type names are decoded from upstream format references. Runtime trust, active slot selection and execution ordering remain open. [Coreboot PSP integration guide](https://doc.coreboot.org/soc/amd/psp_integration.html)

| Source region | Observed |
|---|---|
| PSP `0x01`, `0x02` | Bootloader and secure OS type IDs. Host-facing PEI/DXE modules are separate anchors. |
| PSP `0x08`, `0x12` | Two 262,656-byte SMU-family regions. The second has only 343 nonzero bytes. This agrees with community notes about one substantial firmware region. CPU/GPU responsibilities and exact runtime firmware remain unresolved. |
| PSP `0x44` | xHCI-labeled directory slot, 26,128 directory bytes. Three packed files fill the slot (528, 12,800, 12,800 bytes). PSPTool reports the first file. Runtime selection is unresolved. See [CAP-017’s directory findings](PSP-DIRECTORY-P3.00.md). |
| BIOS `0x60` | 8,192-byte primary slot, APCB header `0x20` bytes, observed format field `0x0020`, declared APCB length 2,916 bytes. |
| BIOS `0x61` | Directory entry with zero size and no resolved ROM offset. |
| BIOS `0x62` | BIOS reset image type. Bounded raw range hashed. |
| BIOS `0x63` | All 8,192 bytes are `FF` in both images. Coreboot's PSP guide and PSPTool name type `0x63` the APOB NV copy; the APCB backup is type `0x68`, which these images lack. This registry first labelled it an APCB backup slot. CAP-017 and CAP-022 follow coreboot, and the artifact keeps its `apcb-backup` id because merged records cite it. |

| APCB group | ID | Relative offset | Bytes |
|---|---|---:|---:|
| UNKN | `0x0b07` | `0x020` | 124 |
| PSPG | `0x1701` | `0x09c` | 88 |
| DFG | `0x1703` | `0x0f4` | 136 |
| MEMG | `0x1704` | `0x17c` | 616 |
| FCHG | `0x1706` | `0x3e4` | 80 |
| CBSG | `0x1707` | `0x434` | 1,840 |

The group walk starts at the declared header end, accepts 16-byte group headers with in-range lengths, and ends exactly at `0xb64`. The table is a section inventory. [CAP-022](APCB-MEMORY-P3.00.md) has since decoded the token records into a source-qualified memory model. Priorities, the groups selected on a board and the readers of each record still need a Robin-specific trace. The Oxide/APCB and coreboot format references describe other generations as well. [Oxide APCB design](https://github.com/oxidecomputer/amd-apcb/blob/1ec66d607de2437813cdd9ffa91719a4b163b3cf/DESIGN.md) · [BC-250 SMU research](https://github.com/bc250-collective/amd_smu_reverse_engineering/blob/3f47768eace8ad8ad86c480a55637d14467cffcd/README.md)

An independent, read-only PSPTool pass returned identical metadata for both P3.00 images. It reported 18 of the 19 PSP entries and all four BIOS entries. It omitted type `0x01` after an out-of-bounds header warning. It reported trusted OS version `0.1C.0.2` and both SMU wrapper versions as `0.58.6.0` in its displayed notation. It reported those three wrapper signatures verified using key relationships recognized within the images. Factory trust, selected payloads and execution require separate evidence. [Pinned PSPTool](https://github.com/PSPReverse/PSPTool/tree/bf7f6bde711f51d1c2d4716bb6de10ad83bc865f)

## Subsystems and model readiness

Fidelity levels used here denote L0 synthetic or unimplemented, L1 source-structured, L2 interface-modeled, L3 calibrated on real hardware and L4 independently validated against withheld measurements. Levels describe simulator behavior separately from evidence confidence and hardware-operation risk. No hardware subtree reaches L3 in this pass.

| Subsystem | Available evidence and defensible model | Required before hardware behavior is claimed |
|---|---|---|
| BIOS setup | L2 setup storage, constraints and defaults (PR #91, merged). [CAP-018](SETTING-DEPENDENCIES.md) traces stored values to first readers | Observe the effect of each traced setting |
| PSP boot | L1 directory and UEFI module inventory, including `AmdPspPeiV2` and `AmdPspDxeV2`. [CAP-017](PSP-DIRECTORY-P3.00.md) inventories every entry, and [CAP-021](PSP-BOOT-CHAIN.md) models the stage graph | Signed payload identity, on-die dependencies and execution trace |
| SMU | L1 raw regions and Linux interface/metrics map, plus Xtensa dispatch research. [CAP-020](SMU-MODEL.md) grades the message and metrics model | Select active image and version, then match metric semantics to stock observations |
| AGESA/APCB and GDDR6 | L1 section and part topology. `AmdMemAm4Pei`, `PlatformMemoryConfigurationPei` and CBS are usable anchors. Eight Micron 16 Gb packages imply nominal 16 GiB. [CAP-022](APCB-MEMORY-P3.00.md) decodes the APCB memory tokens | Verify reader paths, memory topology, active clocks and training evidence. UMA/VRAM allocation and total populated density are separate. Vendor DRAM timing alone cannot supply board training behavior |
| Nuvoton SIO | L1 vendor hardware interface. CAD ties `UIO1` and the two `SIO1_R` footprint entries through ORN3 under different local SPI net names. Nuvoton documents an 8051-class EC. Host-side init is recovered in [CAP-019](NCT6686D-BIOS-INIT.md) and exercised in [VIRT-011](VIRT-011-NCT6686D-EXEC.md)/[VIRT-012](VIRT-012-FANTUNING-EXEC.md) | Identify populated flash and authorized image, then correlate EC version and fan/sensor/watchdog data. Linux `nct6683` driver matching includes a customer ID |
| Renesas VRM | L1 topology. `PUA1` reaches PUA11–12 via CORE PWM and PUA21–24 via GFX PWM. Linux maps ISL69247 to a two-rail PMBus driver family. Six ISL99360 stages need PWM/feedback modeling | OEM C51 configuration, actual phase population, PUIO1 rail ownership, telemetry mapping and safe observations |
| GPU/display | L1 PCI/IP and loader metadata. Upstream flags `1002:13fe` as Cyan Skillfish2 with discovery path. Eight matching GC/SDMA paths are indexed. Optional `cyan_skillfish_gpu_info.bin` is a data table request if discovery is absent | Exact installed package and boot loader trace, followed by render output on a stock configuration. A BC-250 GOP or discrete VBIOS/ATOM image remains unidentified |
| VCN | L1 upstream non-registration for version 2.0.3. `navi10_vcn.bin` is a published candidate from a different path | Exact licensed firmware, source and board match, verified codec output. Registration, firmware acceptance, ready state, ring progress and decoded or encoded output are distinct milestones |
| ACPI/SMBIOS | L1 static module anchors and standards. Community reports IVRS after enabling SVM/IOMMU and separately supplies an injected SSDT-PST. [VIRT-008](../virt/PERIPHERAL-MAP.md) maps the generating modules and QEMU substitutes | Capture native tables, schema/version, current policy and stock enumeration. Validate IOMMU behavior independently of advertised feature flags |
| Bolton-D2H FCH/PCIe | L1 `SU1`/SPI topology and `FchPei`, `FchDxe`, `FchSmmInit` and `FchImcControl` anchors. AMD family databook verifies FCH class features | Target PCI tree, link negotiation, reset and sleep behavior. No separately identified IMC binary |
| RTL8111H | L1 CAD, host UEFI drivers and pinned `r8169` path. `rtl8168h-2.fw` is selected for matching detected MAC versions. The upstream `-1` blob is also published | Actual PCI/subsystem and MAC revision, PHY patch load and any board provisioning |
| Mux and M.2 | L1 selector topology and NXP truth table. The switch itself needs an input-selection model. The NVMe/AHCI UEFI modules and mixed nets provide possible routes | M-key population, active route/selector, endpoint protocol, link width/speed and endpoint firmware |
| USB and audio | L1 FCH SuperSpeed RX pairs share nets with USB_3_4. HDA is a controller candidate. U25 DP AUX and J4002 provide display-path anchors | Connector-to-controller USB mapping, audio sink/ELD and PCM. Analog codec presence remains unverified |

## Driver and firmware distinctions that affect acquisition

- **GPU info and VCN.** The Cyan Skillfish2 flag changes how IP versions are obtained. The code's hard-coded UVD version belongs to the other Cyan Skillfish branch. Separately, the current upstream VCN switch leaves discovered 2.0.3 unregistered. The exact optional GPU info filename is in Linux source and absent from the pinned upstream firmware tree. Community/distro availability reports need their own package provenance. `navi10_vcn.bin` remains a comparison candidate. Community reports differ on firmware-command and power prerequisites. None was reproduced here. [Linux discovery](https://github.com/torvalds/linux/blob/4843f6873f7c4835e62f2c73ba0fd538e57a2f22/drivers/gpu/drm/amd/amdgpu/amdgpu_discovery.c) · [Community VCN notes](https://github.com/thelamer/bc250-vcn/tree/e53aa40d8a51c11a1a0fa939928164938924c4b0) · [Alternate investigation](https://github.com/Shalasere/bc250-vcn-research/tree/4a91ceb86275fbceeaf1fb3062f2f086e7f780c5)
- **Binary availability.** Linux-firmware paths and Git blob SHA-1 IDs are verified at the pinned commit. They identify publication bytes via Git. Those bytes were not acquired or SHA-256 hashed here. AMD and Realtek firmware follow their distinct upstream notices. These do not grant rights to vendor BIOS, community-modified images, regulator profiles or EC dumps. [Upstream WHENCE](https://kernel.googlesource.com/pub/scm/linux/kernel/git/firmware/linux-firmware/+/a1ebb5ad7eae3caca60b8b3db5792cf43339ba58/WHENCE) · [Project licensing](../../docs/LICENSING.md)

## Community P3.00 CPU-topology report

The Reddit lead points to an author-published P3.00 derivative with an image SHA-256 and a source-visible PEIM. Its main value to this research is the reported dependency among a CCX firmware policy consumer, the readiness of a PEI SMU service and the reset boundary before Linux enumerates the altered topology. The author reports that an earlier implementation froze before display due to initialization order and that the final derivative booted as 8C/16T after one warm reset on the author's board. The local stock profile independently contains the named `AmdCcxVhAriPei` module. The report does not establish the same consumer behavior on our images. The author's base SHA-256 prefix `2854b3863b447e71` differs from both local P3.00 references. The derivative was not acquired. MIT covers original tooling and code, and the license explicitly excludes the ROM. [Pinned author report](https://github.com/coderredlab/bc250-8core-unlock/blob/6ac2510ef770a1beccf21ef6994b7897fe17c929/README.md) · [License and ROM exception](https://github.com/coderredlab/bc250-8core-unlock/blob/6ac2510ef770a1beccf21ef6994b7897fe17c929/LICENSE)

The older RescueMei DXE lineage is marked superseded by its maintainer. The separately published volatile method has its own source and evidence. It is audited offline in [FW-005 volatile core unlock](FW-005-VOLATILE-CORE-UNLOCK.md). Keep these lineages distinct, and preserve the report as a hypothesis about dispatch order and fallback for CAP-003, FW-005 and FW-011. CPU enumeration alone provides no independent correctness or cross-board evidence. [Superseded DXE lineage](https://github.com/RescueMei/BC250-DXE-SMU-Core-Unlock/blob/0a070e34d8464bfbb5ff866d2c80e0572071b515/README.md) · [Earlier volatile lineage](https://github.com/rw-r-r-0644/bc250-core-unlock/blob/569785a36bd19008f8d83eb91c0b3ee80596c430/README.md)

## Reproducing the offline observations

1. Obtain the private firmware inputs by their recorded digests and use the extractor pinned in `sources.bios-profile`. Follow its existing read-only profile generation documentation. Compare counts and selected GUIDs with `local_observations`. Run pinned PSPTool with `-E -j` on each private ROM to compare directory offsets, entry counts, sizes, versions and warnings. Keep full parser output private.
2. Run `python3 tools/gencad.py /path/to/authorized.cad --strict --graph --output /path/to/private-graph.json`. Compare SHA-256 and counts. Confirm the dependency graph's PWM pairs and SIO resistor-array graph against the actual node lists.
3. For each `embedded_range_hashed` record, take its parent image with the matching digest and hash `image[offset:offset+bytes]`. Check positive size and bounds first. Compare P3.00 images over each addressable directory entry separately. For APCB, read little-endian header length/version at offsets 4/6 and length at 8. Read each group as tag (4 bytes), ID, header size, a 32-bit uninterpreted field and 32-bit size. Check header, length and end bounds before advancing. Compare only group metadata. The BHD `0x63` range (APOB NV copy) is a whole-range erased-fill check.
4. Run the repository tests with the development requirements installed. Registry validation covers cross-links, canonical issue IDs, hashes, artifact scope and unknown physical status. Original ROMs, private profiles, raw CAD and community firmware are excluded from the tests and commit.

The [peripheral path trace](../board/PERIPHERAL-PATHS.md) records the M.2 switch branches and the USB and Ethernet connector paths from GenCAD.

The machine-readable dependency edges name source and target, evidence, revision scope and the missing link. They are research records and do not drive the live workbench.
