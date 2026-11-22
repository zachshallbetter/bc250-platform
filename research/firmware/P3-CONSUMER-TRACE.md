# BC-250 P3.00 EC acquisition and firmware consumers

November 21, 2026 · Offline L0 evidence for [CAP-018](https://github.com/zachshallbetter/bc250-platform/issues/94) and [CAP-019](https://github.com/zachshallbetter/bc250-platform/issues/95) · [Machine-readable evidence](p3-consumer-evidence.json)

## Separate Nuvoton program

**The EC firmware image is still missing.** The complete, hash-verified GenCAD traces UIO1 MCU SPI1 through resistor array ORN3 to the distinct `SIO1_R` and `SIO1_R_1` footprints. The corresponding Nuvoton hardware manual describes this MCU SPI interface as a code-fetch path. `SIO1_R_1` carries a generic SOIC footprint claim, so population and the exact flash part remain open. The Macronix hypotheses are still MX25V4035FM2I in the CAD and MX25L4006E in the community claim. Both have a nominal 512 KiB capacity. [CAD and variant ledger](../chips/VARIANTS.md) · [Nuvoton hardware reference](https://www.nuvoton.com/resource-files/NCT6686D_HW_Datasheet_V0_5.pdf)

The project's private firmware archive contained the two host P3.00 ROMs and their profile metadata. I found no named SIO ROM there. A bounded screen of 251 parsed stock PE32, TE and raw payloads found zero sections exactly 512 KiB. Size and name are weak negatives and leave packed, undocumented and differently sized contents open. No EC image was inferred from these tests. Record an OEM-authorized image if one becomes available. The next acquisition deliverable is the PCB and populated package identity plus either vendor provenance or a separately approved, repeatable read-only acquisition with hashes.

### What the host BIOS does

| Module | Static observation | Limit |
|---|---|---|
| `NCT6686DPeiInit` | IA32 entry at RVA `0x220` consumes two fixed tables, three eight-byte entries and 45 four-byte entries. The second loop conditionally reads a port, applies a mask and emits a host I/O write. | Host initialization. The complete register semantics, runtime reachability and physical effects remain open. |
| `SioDxeInit` | The routine at RVA `0xdc8` implements host Super I/O index/data operations, including a read/modify/write arm. | Establishes a host-side interface. EC version and board execution remain unobserved. |
| `FanTuningPei` | Calls the PEI read-only-variable PPI to read the 467-byte `Setup` variable with the correct vendor GUID. After success it passes the same buffer to the five-record routine at `0x35b`. The records use Setup offsets `0x13` (IFR Fan Setting, Q10100) and `0x105` (secondary selector, unassigned to a menu question). A manual-value arm consumes temperature and speed arrays at `0x15–0x19` and `0x1a–0x1d`. | Confirms field use in the host. Channel labels, thresholds, PWM behavior and watchdog policy remain unverified. |
| `FanTuningDxe` | A separate runtime-services `GetVariable` path reads the same `Setup` GUID, name and length at `0x3d9`. The code later indexes the returned buffer using a table. | DXE field-to-action mapping remains open. |

## APCB directory readers

Each of three modules contains an explicit BHD type `0x60` lookup and code that checks the APCB signature. The entry type lines up with the bounded, populated primary block in both private images.

| Module | Type argument → lookup call | Confirmed additional behavior |
|---|---|---|
| `AmdApcbObrDxe` | `0x15f5 → 0x15fc` | At `0x192b–0x19d0`, bounds the walk with the length at APCB header +8, starts groups at +0x20, advances groups by size, matches group/type and selector fields, and returns the record body pointer and length. |
| `AmdApcbObrSmm` | `0x23bd → 0x23c4` | Companion implementation checks the header signature at `0x22f8`. |
| `AmiApcbLibInterface` | `0xd09 → 0xd10` | Checks the APCB header signature at `0xc44`. |

The bounded offline walk reached the declared endpoint in both copies. It found 15 records across the six groups. MEMG contains type IDs `0x0007`, `0x0008`, `0x0031`, `0x0050`, `0x0052`, and `0x0053`. CBSG contains `0x000d` and `0x000f`. The evidence file records relative offsets, lengths and selector fields, with no record bodies. The presence of a record and the generic lookup routine do not establish which PEI training consumer uses a particular record, or whether the DXE/SMM copy participates in training. `PlatformMemoryConfigurationPei` is a useful negative result. Its IA32 entry at `0x1e0` returns success immediately.

## Setup settings and exact code boundary

`CbsBasePei` locates the read-only-variable PPI, passes the exact `AmdSetup` name and GUID, and retries the read after the buffer-size response if the reported size is 2,229 bytes. It dispatches the resulting or default buffer through a table. One table record targets the wrapper at `0x36c0`, which calls the routine that writes a `$INV` header and serializes the fields below. This is a code-level field-to-record mapping. The downstream consumer of these records and the active hardware effects remain open. `CbsBaseDxe` and `AmdNbioGfxARIPei` also have exact `AmdSetup` variable-read sites.

| IFR question | AmdSetup byte offset / width | CbsBasePei read RVA | Emitted record ID |
|---|---|---|---|
| UMA Mode, Q328 | `0x25e` / 1 | `0x75db` | `0x113d` |
| UMA Frame buffer Size, Q329 | `0x25f` / 4 | `0x7610` | `0x113e` |
| IOMMU, Q331 | `0x264` / 1 | `0x7674` | `0x1140` |
| Memory Clock Speed, Q527 | `0x316` / 1 | `0x9857` | `0x11ed` |

`AmiAgesaDxe` reads the 467-byte AMI `Setup` variable at `0x3e9`. Its whole-variable call alone cannot assign a reader to Setup SVM `0xb0`, Setup IOMMU `0xd2`, or Setup Memory Clock `0xd7`. Those questions use a different variable from the AMD CBS rows above. In particular, the community IVRS report is board-specific and does not resolve the byte-to-code path for the AMI IOMMU question. [Pinned community notes](https://github.com/lorek123/bc250-notes/blob/84ebdf732e7215a1d7a7c847aa12a8a7842618cc/README.md)

## Reproduce and falsify offline

- Verify both P3.00 image digests against the evidence file. With the [pinned BIOS profile extractor](https://github.com/zachshallbetter/bc250-platform/blob/a62c929829bce56b0b65f848a39c6a2c82d250af/tools/bios_profile.py), call `find_volumes`, `parse_volume`, `iter_files` and `module_payloads` against the local image. Keep extracted sections private. SHA-256 the specific TE or PE32 section, rather than hashing the enclosing module record.
- Disassemble PE32+ sections in x86-64 mode with LLVM objdump. For IA32 TE, read the TE header and map each section's raw pointer to the TE file by subtracting `StrippedSize - 40`. Disassemble the bounded `.text` slice with its section virtual address as origin. Resolve embedded TE absolute addresses relative to the TE image base. All code addresses in this report use the module RVA convention.
- Match the variable name and vendor GUID bytes at each call site, then track the returned buffer. The claim is falsified if the code uses a different name/GUID, the field load derives from a different buffer, or a matching instruction is part of a defaults writer only. Check decoded IFR offsets and widths against the loads, plus the destination record ID and format marker.
- Walk the APCB body from its declared header size. Each checked group has a 16-byte header and each record starts with group ID, type ID, length and a selector field. Keep the record within its enclosing group, align the following record to four bytes, and require the group walk to reach the declared end. Any out-of-bounds length or group-ID mismatch invalidates the inventory.
- The 12 examined module section hashes match across the two P3.00 images. No firmware execution, physical access or deployment was involved. There is no hardware rollback to perform. Physical effects and simulator behavior require separate evidence.
