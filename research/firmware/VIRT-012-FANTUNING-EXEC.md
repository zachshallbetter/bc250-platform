# VIRT-012: `FanTuningPei` executed against a virtual Super I/O with a Setup fixture

> **Host firmware executed against a virtual SIO interface.** The BC-250 BIOS's own `FanTuningPei` PEIM ran in the VIRT-011 sandboxed emulator. A stubbed PEI variable service answered from a versioned Setup fixture, and a software model answered every port access. This is not hardware evidence. The fan curves and thresholds below are source-derived and unverified, and **they are not safe operating limits.**

**Status:** reproduced offline on 2026-11-21 with [`tools/sio_exec.py`](../../tools/sio_exec.py) 0.1 and [`tools/sio_exec_worker.py`](../../tools/sio_exec_worker.py) 0.3. Worker 0.3 replaces 0.2's unidentified "marker" PPI with the SMBus2 PPI that SmBusPei installs (see below). Ticket: [VIRT-012](https://github.com/zachshallbetter/bc250-platform/issues/116), the follow-up to [VIRT-011](VIRT-011-NCT6686D-EXEC.md). Static reference: [CAP-019](NCT6686D-BIOS-INIT.md), sections 2 and 3. Setup source: the reviewed CAP-016 workbench export [`apps/bc250-cloud/python/profiles/stock-p3.00.json`](../../apps/bc250-cloud/python/profiles/stock-p3.00.json).

**The EC's own program stays blocked.** The values written here go to the EC register window. What the Super I/O's microcontroller program (`SIO1_R`, not acquired, FW-001) does with them is UNKNOWN. These traces cannot show fan speeds, PWM output or thermal behavior.

## Inputs

| Item | Value |
|---|---|
| Images | `BC250_3.00.ROM` `07595ca3…045c`, `BC250_3.00_CHIPSETMENU.ROM` `48fbe5d3…40b5`, checked against the private `SHA256SUMS` |
| Module | `FanTuningPei`, GUID `57354f58-c310-4884-ab1c-d770510ba7d6`, same bytes in both images |
| Payload | IA-32 TE, 5608 bytes, SHA-256 `7b4c4ccd8b47c1de849a700e2a0dee27df175f3368f793fc1d62f9f3fc772db3` (pinned) |
| Placement | Linked image base `0x09ED0884`, run at its linked address without relocation |
| Setup fixture | `setup-ifr-defaults-0.1`: the export's `Setup` buffer (467 bytes, provenance `reconstructed_from_ifr_defaults`), SHA-256 `732220cbb10f508ad928d8cd84f6e70541635fedf26edd29341f2eb9550b69ee`. The fixture builder rejects any other provenance. Attributes `0x7` (NV, BS, RT) are a fixture assumption |

In the IFR-default fixture, Fan Setting (offset 19) is 2, "Standard Mode". The custom curve (offsets 21–29) is 60 70 80 80 85 / 70 80 90 90. The mode byte (261) is 0, because no question writes it and the reconstruction leaves it 0. IMC Fan Control (429) is 0, "By Jumper". The stored NVRAM byte at 261 is 2 (CAP-019). Both 0 and 2 select table A, so the defaults agree with the stored image on every channel.

Traces, comparisons and payloads stay in git-ignored `firmware-dumps/virt-012/`. This note lists only addresses and values.

## Environment changes since VIRT-011

The isolation is unchanged: the same macOS `sandbox-exec` profile (network, sockets, file writes, fork, exec and IOKit denied), the same rlimits and parent-enforced kills, an unprivileged worker, and no unsandboxed fallback. Versions recorded in every trace: PEI services `0.3`, EC model `nct6686d-ec-window-0.1`, PM timer model `acpi-pm-timer-0x408-0.1`. The SIO, ECAM and CPU models are unchanged. Under worker 0.3, NCT6686DPeiInit still gives VIRT-011's trace hash `19af9956…3f48`.

| Added | Behavior | Stops the run when |
|---|---|---|
| `NotifyPpi` | Records the notify descriptors. After the entry returns, each notify whose PPI is installed is called in order, as a PEI core would | A descriptor isn't a notify type, or the list has no terminator within 16 entries |
| `LocatePpi` | Answers only for installed PPIs | The PPI isn't installed (`unsupported_ppi`) |
| `ReadOnlyVariable2.GetVariable` | Installed only with a fixture. Returns `EFI_BUFFER_TOO_SMALL` with the size, or copies the data; output may go only to stack or module data | The variable isn't in the fixture (`missing_variable`) or the output address isn't writable |
| `EFI_PEI_SMBUS2_PPI` (`--install-ppi Smbus2`) | Installed as SmBusPei installs it, so notifies on it are dispatched. Its interface has the EDK2 layout (Execute, ArpDevice, GetArpMap, Notify, then a 16-byte Identifier, left zero); every function is a trap | Any function is called (`unsupported_service`): there is no SMBus model and no SMBus access |
| EC window | Page/index/data at the LDN 0x0B base (Linux `nct6683` protocol). It decodes only while LDN 0x0B is active with its base registers written. Unwritten registers read `ec_read_default` (a model assumption) | Any access while LDN 0x0B is inactive |
| ACPI PM timer, I/O 0x408 | 24-bit counter in virtual time: +358 ticks (about 100 µs) per read, so delay loops end deterministically | Any write, or a read that isn't 32 bits |

`NextVariableName` and every other service still stop the run.

**The notify PPI is the SMBus2 PPI, installed by SmBusPei.** `FanTuningPei`'s entry point does one thing: it registers a notify callback on PPI `9ca93627-b65b-4324-a202-c0b461764543`. The callback does the fan work. Static reading of the P3.00 modules that reference those GUID bytes, with `tools/bios_profile.py` and `tools/sio_init.py`:

| Module | Use of the GUID | Grade |
|---|---|---|
| `SmBusPei` | **Installs it.** Code fills an allocated structure with four function pointers at +0x0..+0xC, an identifier GUID copied to +0x10, and a PPI descriptor at +0x4C: flags `0x80000010` (PPI, end of list), the GUID's address, and the structure's own address as the interface. It passes structure+0x4C to `[PeiServices+0x18]` (InstallPpi). That happens on four code paths, each after a NotifyPpi on a second descriptor at +0x40 (EndOfPei, `605ea650-…`) | `code_found` |
| `FanTuningPei`, `AmdCpmOemInitPeim` | Static notify descriptor (flags `0x80000020`) passed to `[PeiServices+0x24]` (NotifyPpi) | `code_found` (consumers) |
| `AmiAgesaPei`, `AmdCpmInitPeim`, `PlatformCustomizePei` | GUID pushed for `[PeiServices+0x20]` (LocatePpi) | `code_found` (consumers) |

**What it signals:** `9ca93627-b65b-4324-a202-c0b461764543` is `gEfiPeiSmbus2PpiGuid` in EDK2 `MdePkg/MdePkg.dec` (tag `edk2-stable202405`, commit `3e722403`). SmBusPei's interface matches that header's `EFI_PEI_SMBUS2_PPI` layout: four functions, then a controller Identifier GUID. The installer is `code_found`. The PPI's name is `inferred`, from the public GUID value plus the matching layout. So `FanTuningPei` programs the fans once the SMBus controller interface is installed. Its callback never calls that interface: every run reached its end, and any call into the trapped SMBus2 functions would have stopped it. The dependency is therefore ordering only. Running SmBusPei itself is out of scope, and so is any SMBus access.

## Result

With the IFR-default fixture:
- the entry point returned `0` and called NotifyPpi once;
- the notify callback ran, located ReadOnlyVariable2, read `Setup` (467 bytes) and returned `0`;
- 19,365 instructions in total, 5,569 events: 4,080 Super I/O configuration writes, 1,020 EC window accesses and 465 PM timer reads;
- no unexpected access, and no notify left pending.

Every EC data write goes through a fresh Super I/O setup (`0x87 0x87`, LDN `0x0B`, `0x30` ← 1, base `0x0A20`, `0xAA`), as CAP-019 section 2 reads the helpers.

**Per channel, in table order 1, 0, 2, 3, 4** (as CAP-019 found):
- `09:fan` ← `0x80` and `09:(0x13 + 4·fan)` ← `0x01`, then `0A:00` read-modify-write;
- `09:(0xD0 + fan)` ← `0x03`;
- two `0A` configuration registers per channel, and `0A:(0x08 + fan)` ← `0x00`;
- the 24-byte curve block on page `0x0B` at `fan × 0x18`;
- `0C:FC` with the channel's bit set (cumulative `0x02, 0x03, 0x07, 0x0F, 0x1F`).

Before the channels, `0A:01` is read and written with bit 7 set; after them, with bit 6 set. `0C:F8` is polled 15 times. Values the code reads back come from the model's `ec_read_default`.

### Determinism

| Variant | Runs per image | `trace_sha256` | `ec_write_trace_sha256` |
|---|---|---|---|
| `ifr-defaults` | 3 + 3 | `49ab3442d680acdd009e035cc9d8c280ed8da3e36aeda695c97ce821635a57cc` | `e8efcb89c21ed099fbdde505b81d79763897d5931a273316fc34022e605f767d` |
| `fan-full-speed` | 3 + 3 | `e6f55bdbc713b825…` | `0e0f9ac586f6b2bf…` |
| `fan-customize` | 3 + 3 | `610d61f453e5cbdd…` | `046f33754d1cba9b…` |
| `fan-customize-edited` | 3 + 3 | `8e87208c93468750…` | `28a6c2a849b6dd96…` |
| `imc-fan-enabled` | 3 + 3 | `4badddbb698cbf26…` | `e8efcb89c21ed099…` (same as defaults) |
| `imc-fan-edited` | 3 + 3 | `7fee2191cf7c04d6…` | `e8efcb89c21ed099…` (same as defaults) |
| `mode-table-b-no-question` | 3 + 3 | `233668d0445f476e…` | `438cdeb821b1e369…` |
| `mode-unprogrammed-no-question` | 3 + 3 | `6a0dbac4a85c2c16…` | `8f541850af702cf4…` |

Every variant gave one `trace_sha256` across its 3 runs on each image, and the same hash on both images. These are the worker 0.3 hashes. Against the 0.2 marker runs, only the notify-dispatch event changed (it now names `Smbus2`): the EC write hashes, Super I/O port hashes, instruction counts and comparison results are identical. `trace_sha256` covers every event, including the fixture's `data_sha256` in the GetVariable event, so it differs for every fixture. `ec_write_trace_sha256` covers only the ordered `[page, index, value]` EC data writes. The Super I/O port trace (`9234e65e…`) is identical for every variant except `mode-unprogrammed-no-question`.

**Read-default sensitivity.** With `read_default` 0xFF instead of 0x00 (IFR defaults), the run makes the same 162 EC writes to the same registers in the same order, and every page-0x0B curve byte is identical. Only the 27 values the code derives from reads change (`0A:01`, `0A:00`, `0C:FC`, `09:fan`, the `0A` configuration bytes). The polling loops end sooner: 301 PM timer reads instead of 465, 17,449 instructions. The curve blocks therefore do not depend on the model's read assumptions; the read-modify-write values do.

## Comparison with CAP-019

`tools/sio_exec.py fan-compare` decodes the channel table and the preset tables with CAP-019's own code (`tools/sio_init.py` 0.1: 5 channels, selector offset 19, mode offset 261). For each fixture it predicts each channel's curve:
- Fan Setting 1–4 selects a preset;
- other selector values select the custom curve at offsets 21–29;
- mode 0 or 2 selects table A, mode 1 table B, any other mode leaves the channel unprogrammed.

It builds the 24-byte page-0x0B block from CAP-019's manual reading: temperatures at +0..+4, the last repeated at +5/+6, duty × 255 / 100 at +8/+A/+C/+E, `0xFF` at +0x10/+0x12/+0x14, zero elsewhere. Then it checks two things:
- each channel's emulated block against that prediction;
- the set of EC registers whose final value differs from the IFR-default run against the set the prediction says should differ.

**7 of 8 variants agree exactly.** All 5 channels match their predicted blocks, there are no unexpected page-0x0B writes, and the change from the defaults is exactly the predicted change:

| Variant | Setup change (form, question) | Predicted curve per channel | Registers changed vs defaults |
|---|---|---|---|
| `ifr-defaults` | none | table A preset 1: 60 70 80 80 85 / 50 80 90 90 % | 0 |
| `fan-full-speed` | 19: 2 → 4 (0x2856 Hardware Monitor, Fan Setting = Full Speed) | table A preset 3: 0 0 0 0 0 / 100 100 100 100 % | 55 = 5 channels × 11 curve bytes |
| `fan-customize` | 19: 2 → 0 (Fan Setting = Customize) | custom: 60 70 80 80 85 / 70 80 90 90 % | 5 = first duty byte (+8) on each channel |
| `fan-customize-edited` | 19 → 0, 21–29 → 45 55 65 75 90 / 30 50 70 100 (the Temperature 1–4, Critical Temperature and Fan Speed questions) | custom: 45 55 65 75 90 / 30 50 70 100 % | 55 |
| `imc-fan-enabled` | 429: 0 → 1 (0x28DA IMC Fan Control = Enabled) | unchanged | **0**: EC write trace identical to defaults |
| `imc-fan-edited` | 429 → 1, 430 → 0x40, 433 → 50, 435 → 90 (IMC Fan Control, CPU Thermal Zone 1, PWM Stepping %, _AC0) | unchanged | **0** |
| `mode-table-b-no-question` | 261: 0 → 1 (no Setup question) | table B preset 1: 40 70 70 70 100 / 60 100 100 100 % | 50 |

The IMC rows confirm, by execution, CAP-019's static finding: `FanTuningPei` does not consume the IMC Fan Control questions. The Super I/O port trace, and the EC write trace, are byte-identical to the defaults.

**One disagreement, explained: `mode-unprogrammed-no-question` (261: 0 → 3, no Setup question).** The prediction holds for every curve block: no channel gets a page-0x0B block, and there are no unexpected page-0x0B writes. But 142 registers changed where the comparison predicted 120 (the five curve blocks). The other 22 are each channel's remaining setup:
- `09:(0xD0 + fan)`, `0A:00` (read-modify-write), `0A:(0x08 + fan)` and `0C:FC`;
- each channel's two `0A` configuration registers.

All of these are also skipped. Still written for every channel: `09:fan` ← `0x80`, `09:(0x13 + 4·fan)` ← `0x01`, and the `0A:01` writes before and after. The run takes 6,281 instructions and 1,319 events. CAP-019 says such a channel is "left unprogrammed" but never assigns those other registers to a channel. The emulation therefore refines the static finding: an unprogrammed channel skips its whole per-channel sequence after the `09` writes, not only the curve block. The comparison tool reports this variant as not agreeing, and does not widen its prediction to absorb it. This byte has no Setup question, so a board reaches this path only if NVRAM holds a value outside 0–2.

Agreement means CAP-019's static reading and the emulator see the same code the same way. It does not show what the EC program does with these registers.

## Reproduce (private inputs)

The venv is the one VIRT-011 uses (`firmware-dumps/emu-venv`, `unicorn==2.1.3`). For each variant listed by `python tools/sio_exec.py run --help`:

```bash
firmware-dumps/emu-venv/bin/python tools/sio_exec.py run --module FanTuningPei --rom firmware-dumps/roms/BC250_3.00.ROM --sha256sums firmware-dumps/roms/SHA256SUMS --payload-sha256 7b4c4ccd8b47c1de849a700e2a0dee27df175f3368f793fc1d62f9f3fc772db3 --variant ifr-defaults --install-ppi Smbus2 --repeat 3 --output firmware-dumps/virt-012/stock/ifr-defaults.json
```

Then pass each trace to `fan-compare` as `--trace VARIANT=PATH` (with `--module FanTuningPei` and the same `--rom`, `--sha256sums` and `--payload-sha256`). `ifr-defaults` is required. `fan-compare` refuses a trace whose fixture variant or payload doesn't match.

## Tests

[`tests/test_sio_exec.py`](../../tests/test_sio_exec.py) adds two groups, both on original synthetic code ([`tests/sio_exec_fixture.py`](../../tests/sio_exec_fixture.py)).

**Synthetic notify/variable PEIM.** It registers a notify on the SMBus2 PPI; its callback reads `Setup` and writes byte 19 to EC `0B:05`. A second synthetic PEIM calls the SMBus2 PPI's Execute from its callback, and the run stops there. The tests show:
- the fixture value drives that write deterministically, with the Super I/O trace unchanged;
- a missing variable stops the run (`missing_variable`);
- a variable PPI without a fixture stops it (`unsupported_ppi`);
- an uninstalled notify PPI stays pending, and no fan work runs;
- a small buffer gets `EFI_BUFFER_TOO_SMALL` and the size;
- the EC window doesn't decode before LDN 0x0B is programmed;
- the PM timer advances in virtual time;
- calling an SMBus2 function stops the run (`unsupported_service`), and asking to install an unknown PPI is refused at load;
- the sandboxed run matches the in-process run.

**Setup fixture and prediction:**
- the fixture's hash and key bytes are checked against the committed export;
- variants name the form and question they change, and a byte with no question is labelled as such;
- a non-IFR-default buffer is refused;
- the curve and block predictions follow CAP-019.

The VIRT-011 tests are unchanged except that the missing-service test now calls a service that is still unstubbed (AllocatePool), since LocatePpi is stubbed.

## Limits

- The SMBus2 PPI is modeled as installed, not as SmBusPei's behavior. The run shows when FanTuningPei's work would start (after SMBus2 is installed), not whether SmBusPei succeeds on a board.
- Values the code reads back, from the EC window and from unwritten Super I/O registers, are model assumptions. The read-modify-write values and the poll counts depend on them; the curve blocks do not.
- The PM timer runs in virtual time, so delay lengths are not measured.
- The LPC decode for the EC window is assumed, as in NCT6686DPeiInit's trace. This run does not check it.
- Temperature-point units, the meaning of the `09`, `0A` and `0C` registers, and fan-to-header mapping remain open (CAP-019 limits). Nothing here is a safe operating limit.

## Next

- `FanTuningDxe` (x64, DXE) would need a DXE environment, which is out of scope for this runner.
- Executing the EC's own program stays blocked on an authorized `SIO1_R` image (FW-001).
