# NCT6686D initialization in the BC-250 BIOS P3.00

**Status:** reproduced offline from two image files with [`tools/sio_init.py`](../../tools/sio_init.py) (extractor 0.1). This is static analysis only. No firmware was executed or emulated, and nothing was read from or written to a board, a Super I/O, SMBus or LPC. Every value below is **source-derived and unverified**. None of it is a safe operating limit. Ticket: [CAP-019](https://github.com/zachshallbetter/bc250-platform/issues/95). Chip dossier: [Nuvoton NCT6686D](../chips/nuvoton-nct6686d.md). Image findings: [BIOS P3.00](BIOS-P3.00.md). Emulated cross-check of section 1: [VIRT-011](VIRT-011-NCT6686D-EXEC.md).

**Scope.** This note covers what the **BIOS** programs into the Super I/O (designator `UIO1`). The Super I/O's own microcontroller program lives in a separate SPI flash (`SIO1_R`), which is not part of these images. That program remains **UNKNOWN** (FW-001). The BIOS writes below are inputs to that program; how the program interprets them is not established here.

## Firmware registry cross-reference

The subsystem firmware registry in draft [PR #96](https://github.com/zachshallbetter/bc250-platform/pull/96) (at `8e0513e`, not yet on main) keeps the same split. It records the BIOS-side init under subsystem `sio` and lists the Super I/O program separately as an acquisition target. This note supplies the BIOS-side half only:

| Registry id ([`registry.json`](https://github.com/zachshallbetter/bc250-platform/blob/8e0513e0a13abe39518016a9d373dd7f6fcabf7d/research/firmware/registry.json)) | Kind | What this note adds | What stays open |
|---|---|---|---|
| `sio` | subsystem | Init table, EC window base 0x0A20, EC pages written, five Setup-selected fan channels and their presets (sections 1–3) | Fan map to J4003, watchdog policy, EC version |
| `sio-fans` | dependency edge (UIO1 → J4003 / Linux hwmon) | Channel count and order, the curve each Setup value selects, and the EC pages the BIOS writes | Physical fan labels, channel-to-header mapping, EC behavior |
| `sio-flash` | dependency edge (SIO1_R / SIO1_R_1 → ORN3 / UIO1) | Nothing. No BIOS module touches the Super I/O's SPI flash path | Populated part and image |
| `sio-oem-image` | artifact (separate EC executable, `not_found`) | Nothing. These BIOS images do not contain the program | The image itself |
| `sio-image` | acquisition gap (CAP-015, FW-002) | Nothing to acquire from the BIOS side | OEM image or approved read-only acquisition ([ACQUISITION.md](https://github.com/zachshallbetter/bc250-platform/blob/8e0513e0a13abe39518016a9d373dd7f6fcabf7d/research/firmware/ACQUISITION.md)) |

PR #96's [P3.00 consumer trace](https://github.com/zachshallbetter/bc250-platform/blob/8e0513e0a13abe39518016a9d373dd7f6fcabf7d/research/firmware/P3-CONSUMER-TRACE.md#what-the-host-bios-does) separately reports the same structures, by manual static reading: the 45-entry and three-entry tables in `NCT6686DPeiInit`, the read-modify-write routine in `SioDxeInit`, and `FanTuningPei`'s use of Setup offsets `0x13` and `0x105` with custom-curve arrays at `0x15–0x1D`. The two traces agree on every point they share. Both come from the same image files, so their agreement is not board evidence.

## Sources and method

| Image | SHA-256 |
|---|---|
| `BC250_3.00.ROM` (stock) | `07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c` |
| `BC250_3.00_CHIPSETMENU.ROM` (modified) | `48fbe5d366e6a56e2fdffdca848426216ba1f083610dab63db89d2f4e6c940b5` |

Provenance is as in [BIOS P3.00](BIOS-P3.00.md#sources): community files whose upstream revision is not pinned. Both images give the same 198 records. The modules analyzed are byte-identical between them; only the Setup menu linkage differs.

- **Disassembler.** The repository ships no x86 disassembler, so `sio_init.py` carries a standard-library one: an IA-32/x64 instruction-length decoder plus constant tracking for the instructions that build port numbers and values. For all seven modules, its instruction boundaries were checked against Apple LLVM `objdump` 21.0.0 and agreed. `objdump` was used only for that check and for manual reading.
- **Tracking rules.** Values are tracked along straight-line code. Tracking resets at every branch target, after `ret`/`jmp`, and for caller-saved registers after each call. A value the code computes at runtime (from a loop counter, a table pointer or the Setup variable) is recorded as `unresolved`, never guessed.
- **Evidence grades.** `code_found`: every field comes from an instruction immediate, or from a table the code is seen to walk. `inferred`: the record depends on an interpretation. That can be a helper's argument order, initialized data, or a table layout read from the code.
- **Outputs.** The complete records stay in the git-ignored `firmware-dumps/sio-init/` (`stock-p3.00.json`, `chipset-menu-p3.00.json`), per the [storage policy](../../docs/CLOUD-WORKBENCH.md#storage-policy). This note summarizes register addresses and values only. It contains no code bytes or disassembly listings.

## Modules

| Module | Code | Stored | Payload offset in image | Port I/O sites | Records |
|---|---|---|---|---|---|
| `NCT6686DPeiInit` | IA-32 TE | uncompressed | `0xEDF194` | 2 (table walker) | 24 |
| `FanTuningPei` | IA-32 TE | uncompressed | `0xED0A1C` | 53 | 76 |
| `FanTuningDxe` | x64 PE32+ | LZMA (DXE volume) | n/a | 53 | 84 |
| `SioDxeInit` | x64 PE32+ | LZMA | n/a | 14 | 7 |
| `SmmGenericSio` | x64 PE32+ | LZMA | n/a | 25 | 7 |
| `GenericSio` | x64 PE32+ | LZMA | n/a | 41 | 0 |
| `SioDynamicSetup` | x64 PE32+ | LZMA | n/a | 0 | 0 |

Records from compressed modules give the virtual address and offset inside the decompressed PE. They have no flash offset. All target modules were found; none is missing.

## 1. `NCT6686DPeiInit`: Super I/O init table (code_found)

One AMI-style table of 45 `{u16 port, u8 and-mask, u8 or-mask}` entries sits at image offset `0xEDF6D4`. The PEIM's entry walks it with a counted loop: write the or-mask if the and-mask is 0, otherwise read-modify-write. Config ports are **0x2E (index) / 0x2F (data)**. Replayed through the index/data protocol, the table:

| Step | Register (LDN) | Write |
|---|---|---|
| Enter extended-function mode | key `0x87`, `0x87` to 0x2E | |
| Global | `0x10` | `0x00` |
| Global | `0x11` | and `0x7C`, or `0x00` |
| Global | `0x1D` | and `0xF7`, or `0x08` |
| Global | `0x13`, `0x14` | `0x00`, `0x00` |
| Global | `0x1B` | and `0xF7` (twice) |
| Global | `0x24` | and `0xF9`, and `0x9F`, and `0xF9` |
| Select LDN `0x0B` | `0x07` ← `0x0B` | |
| LDN `0x0B` base | `0x61` ← `0x20`, `0x60` ← `0x0A` | base **0x0A20** |
| LDN `0x0B` activate | `0x30` ← `0x01` | |
| Select LDN `0x05` | `0x07` ← `0x05` | |
| LDN `0x05` bases | `0x60/0x61` ← `0x0060`, `0x62/0x63` ← `0x0064` | |
| LDN `0x05` IRQ, activate | `0x70` ← `0x01`, `0x30` ← `0x01` | |
| Exit | key `0xAA` to 0x2E | |

For masked entries, the final value depends on the register's current contents, so only the mask is recorded. **Interpretation (inferred, from public sources whose revisions are not pinned here).** The Linux `nct6683` driver names LDN `0x0B` as the hardware monitor / EC. LDN `0x05` at 0x60/0x64 with IRQ 1 is the conventional keyboard-controller layout. The global registers (0x10–0x2F) are multi-function pin and strap controls in Nuvoton parts. Their bit meanings for this board are not established.

Also found in manual reading but not emitted as records: the same PEIM programs the FCH LPC bridge decode registers through PCI MMIO at `0xE00A3044`/`0xE00A3048` (bus 0, device 0x14, function 3). It enables the 0x2E/0x2F config window, 0x60/0x64, and one wide I/O range based at `0x0A00` (which covers 0x0A20). These are chipset writes, not Super I/O writes.

## 2. The EC window at 0x0A20 (code_found protocol, inferred meaning)

`FanTuningPei` and `FanTuningDxe` each contain two helpers (EC read and EC write). Every call does the following:

1. Re-run the Super I/O setup through 0x2E/0x2F: key `0x87 0x87`, LDN `0x0B`, `0x30` ← `0x01`, `0x60` ← `0x0A`, `0x61` ← `0x20`, exit `0xAA`. Each register write is in its own enter/exit pair. The same base and activation as the PEI init table are therefore asserted before every access.
2. Write `0xFF` to 0x0A20, then the page to 0x0A20, the index to 0x0A21, and read or write data at 0x0A22. Finish by writing `0xFF` to 0x0A20 again.

This is the page/index/data sequence the Linux `nct6683` driver uses for the NCT6683-family EC space (16-bit register = page << 8 | index). The match is to an unpinned public source, so the register meanings below are **inferred**.

**Writes recovered with resolved page and index** (helper calls with immediate arguments; values marked "runtime" are computed by the code):

| EC page:index | Access | Value | Seen in |
|---|---|---|---|
| `0x0A:0x01` | read, then write | runtime (read value with bit 7 set; elsewhere bit 6 set) | PEI, DXE |
| `0x0C:0xF8` | read (polled) | bits 0x40 / 0x08 / 0x10 tested in delay loops | PEI, DXE |
| `0x0A:0x00` | read, then write | runtime (per-fan bit cleared or set) | PEI, DXE |
| `0x0C:0xFC` | read, then write | runtime (per-fan bit set) | PEI, DXE |
| `0x09:fan-indexed` | write | `0x01`, `0x03`, runtime | PEI, DXE |
| `0x0B:fan×0x18 + 0..0x17` | write | runtime curve bytes, `0x00`, and `0xFF` at +0x10/+0x12/+0x14 | PEI |

In manual reading, the delay helper times itself with the ACPI PM timer at I/O `0x408`. The "fan-indexed" registers depend on the channel number, so the decoder records them as unresolved. **Manual reading of the PEI curve writer (inferred):** it writes a 24-byte block per channel on page `0x0B`. Five temperature points go to +0..+4 (point 5 repeated at +5, +6). Four duty points go to +8, +0xA, +0xC, +0xE, each converted from percent by `× 255 / 100` in code. `0xFF` goes to +0x10, +0x12, +0x14, and zero to the odd offsets. The units of the temperature points are not established.

## 3. Fan curves and Setup selection (inferred)

`FanTuningPei` reads the `Setup` variable (GUID `ec87d643-…0da9`, 467 bytes; in manual reading, both are immediates in the code). It passes a 5-entry, 33-byte-stride channel table (image offset `0xED17CC`) to the curve loop. Channels appear in the order 1, 0, 2, 3, 4: five channels, matching the five "Fan N Speed" items on the Hardware Monitor form. Every entry points at the same two preset tables and the same two Setup offsets:

- **Selector: Setup offset 19 (`0x13`)**, question 10100 "Fan Setting" on form "Hardware Monitor" (`0x2856`): Customize = 0, Standard Mode = 2, Full Speed = 4. In code, selector 1–4 picks preset 0–3, and any other value (Customize) uses the custom curve stored in the Setup variable. The custom curve is 5 temperature bytes at offsets 21–25 and 4 duty bytes at 26–29. Those offsets are the Customize questions on the same form.
- **Mode: Setup offset 261 (`0x105`).** Value 0 or 2 picks preset table A, 1 picks table B, and anything else leaves the channel unprogrammed. **No Setup question in either image stores at offset 261.** The stored NVRAM byte is 2 (table A).

| Preset | Table A temperatures / duty % | Table B temperatures / duty % |
|---|---|---|
| 0 (selector 1) | 40 70 75 75 100 / 20 70 100 100 | 40 75 75 75 100 / 60 100 100 100 |
| 1 (selector 2, "Standard Mode") | 60 70 80 80 85 / 50 80 90 90 | 40 70 70 70 100 / 60 100 100 100 |
| 2 (selector 3) | 60 70 80 80 85 / 70 80 90 90 | 40 60 60 60 100 / 60 100 100 100 |
| 3 (selector 4, "Full Speed") | 0 0 0 0 0 / 100 100 100 100 | 0 0 0 0 0 / 100 100 100 100 |

Each 11-byte preset has two trailing bytes the PEI writer does not use (mostly `40 0`). With the image's stored Setup (selector 2, mode 2), every channel's selected curve is table A preset 1: **60/70/80/80/85 at 50/80/90/90 %**. The stored custom curve (60 70 80 80 85 / 70 80 90 90) is not used unless "Customize" is chosen. These numbers are what the BIOS would program. They are not validated thermal behavior, they do not show what the Super I/O program does with them, and they are **not safe operating limits**.

`FanTuningDxe` holds its own copy of the channel table, with 8-byte pointers (stride 0x31). Its code stores the count (5) and the table address into adjacent globals before using them. The tool decodes it from those stores. It gives the same five channels, the same order, the same Setup offsets (19 and 261), and preset values identical to the PEI table's. Its writes target the same EC pages.

**IMC Fan Control** (form `0x28DA`, Setup offsets 429–451) is not referenced by a memory displacement in any of the seven modules. "IMC" names the AMD FCH's integrated micro-controller, not the Super I/O. Its consumer is out of scope here ([CAP-018](https://github.com/zachshallbetter/bc250-platform/issues/94)).

## 4. Generic Super I/O drivers

- **`SioDxeInit` and `SmmGenericSio`** each contain one constant sequence: enter `0x87 0x87`, select a runtime LDN, write `0x60` ← 0, `0x61` ← 0, `0x70` ← 0, exit. It clears a device's base and IRQ (the usual AMI device-disable path). Which LDNs it is applied to depends on runtime device tables and Setup.
- `SioDxeInit`'s initialized data also holds 4-byte entries that look like index/mask records. They contain LDN selects 0x07, 0x0A, 0x07, 0x09, 0x08, 0x0C, 0x0D, 0x0E, 0x0F, 0x0B and the writes `0x60` ← 0x0A and `0x61` ← 0x00. The code was seen reading one entry directly (the LDN 0x0A select). The structure and its walker are not resolved, so these entries are not emitted as records.
- **`GenericSio`** has 41 port I/O sites. All take their port from runtime device structures, so no write is resolved. **`SioDynamicSetup`** has no port I/O.

## Watchdog

**Not found.** No recovered write selects a watchdog logical device, and no constant timeout or watchdog-control value appears in these modules. That is a negative result over these seven modules with this decoder. It does not show the board has no watchdog, and it says nothing about the Super I/O program or other modules.

## What a later simulator integration would need

The workbench fan/watchdog state machine is synthetic and stays unchanged in this ticket. Wiring this in later would need:

1. **A data contract.** The simulator would load the records' channel list (5 channels), the selected curve for a given `Setup` buffer (selector at 19, mode at 261, custom curve at 21–29), and the EC page/index layout. Each element should keep its evidence grade, source image hash and record id.
2. **Setup coupling.** Reuse the workbench's ephemeral Setup copy, so that changing "Fan Setting" or the Customize values re-selects the curve exactly as the code does. That includes the unprogrammed case for mode bytes other than 0–2.
3. **A labelled gap.** The curve-to-PWM behavior happens inside the Super I/O program (UNKNOWN, FW-001). Any simulated response to temperature must be marked synthetic, not "BIOS-derived behavior". So must the meaning of the temperature points (sensor, units, hysteresis).
4. **No watchdog from this source.** A watchdog model needs its own evidence.
5. **Hardware validation (separately approved, read-only, L1+).** Before any of this is promoted beyond `unverified`: read back the LDN 0x0B base, the activation and the EC page values on a real board, and compare fan duty against the selected curve.

## Limits

- Derived from image files; not evidence that either image is installed on a board.
- Linear-sweep constant tracking misses values built across branches or loops (each of the 72 EC writes leaves its index, its value or both unresolved; the table-driven fan curves are decoded separately in section 3). Absence of a record is not absence of a write.
- Register and page meanings rest on public Linux driver and Nuvoton documentation, at revisions not pinned here. They are not confirmed for the BC-250's Super I/O program.
- No fan curve, threshold or timing here is a safe operating limit. Real fan and thermal safety belongs to the PWR workstream.
