# BC-250 BIOS SPI flash backup (2026-12-03)

**Status:** L2 · full SPI flash read taken and verified on the board 2026-12-03 · the recovery image that gates all APCB/flash work · companion to the [APCB memory decode](APCB-MEMORY-P3.00.md) and the [memory split record](../board/MEMORY-SPLIT-2026-11-30.md).

The stock BIOS was dumped in full so that any later firmware change (UMA via flash, core unlock, clock/APCB edits) is recoverable. The binary is **not** committed — it is protected firmware; this record is the provenance only.

## Method

| Item | Value |
| --- | --- |
| Device | AMD BC-250 (Cyan Skillfish APU), BIOS P3.00, AMI/Alaska (`ALASKA` / `A M I`) |
| Flash chip | Macronix **MX25L12872F** (JEDEC `C2 2018`, 16 MiB / 128 Mbit), observed marking `MXIC MX25L12872F M2I-10G` |
| Programmer | Tigard (FTDI FT2232H), flashrom v1.8.0, `ft2232_spi:type=2232H,port=B,divisor=8` |
| Power | Tigard-supplied 3.3 V (voltage switch `3V3`), board OFF/unplugged, SOIC-8 clip; MODE switch `JTAG/SPI` |
| Wiring | chip 1 CS→CS, 2 DO→CIPO, 4 GND→GND, 5 DI→COPI, 6 CLK→SCK, 8 VCC→VTGT; pins 3 (WP#) and 7 (HOLD#) left on the Tigard `NC` positions |

flashrom auto-detected the shared-ID Macronix family; the read used `-c "MX25L12835F/MX25L12873F"` (the read opcode is identical across the `C2 2018` 16 MiB family, so the exact sibling name does not affect the dump).

Pitfalls hit on the way: flashrom has no `type=tigard` (use `type=2232H`), and `port=A` is the Tigard's UART channel, so SPI needs `port=B`. A first no-detect cleared after rewiring the individual clip wires by chip pin and reseating the clip. The [day record](../board/DAY-RECORD-2026-12-03.md) collects the rest of that day's work.

## Reproduce on another board

Recorded parameters, as commands. Board unplugged first; the Tigard supplies 3.3 V through the clip.

```sh
# 1. probe: confirm the chip answers (expect a Macronix C2 2018 family match)
flashrom -p ft2232_spi:type=2232H,port=B,divisor=8
# 2. read twice, naming one family member so flashrom does not stop on the shared ID
flashrom -p ft2232_spi:type=2232H,port=B,divisor=8 -c "MX25L12835F/MX25L12873F" -r bc250-bios-1.bin
flashrom -p ft2232_spi:type=2232H,port=B,divisor=8 -c "MX25L12835F/MX25L12873F" -r bc250-bios-2.bin
# 3. accept only if the reads agree and are 16 MiB
cmp bc250-bios-1.bin bc250-bios-2.bin && stat -f %z bc250-bios-1.bin   # 16777216 (GNU: stat -c %s)
shasum -a 256 bc250-bios-1.bin bc250-bios-2.bin
chmod 444 bc250-bios-*.bin
```

`divisor=8` runs the FT2232H SPI clock at 7.5 MHz (60 MHz / 8). If the probe finds nothing, reseat the clip and check pin 1 orientation before changing anything else. Never pass `-w` or `-E` while taking a backup.

## Verification

- **Two independent full reads, byte-identical.**
- SHA-256: `b9b8c5a79d84c66be841c51f0610d50d4245a33a5778de6b227a93986051f688`
- Size: 16777216 bytes (16 MiB).
- Confirmed a real image, not a clean misread: full byte entropy, and markers `ALASKA` / `A M I`, `AMD BC-250`, `AMITSESetup`, `AmdNbioSmuEarlyInit`, AGESA PEI strings.

## Comparison with stock P3.00 (2026-12-13)

Diffed byte-for-byte against the community stock image `BC250_3.00.ROM` (sha256 `07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c`, provenance in [BIOS-P3.00.md](BIOS-P3.00.md)).

- Everything outside the first 128 KiB is **identical** to stock: PSP/BHD directories, SMU firmware, APCB, PEI/DXE volumes.
- All 28,942 differing bytes sit inside the firmware volume at `0x0`–`0x20000` (`_FVH` header, length `0x20000`), the NVRAM store: 28,830 bytes in `0x44a`–`0x9156` and 112 bytes in `0x1fe20`–`0x1fe8f`.
- The board's store holds 296 `NVAR` records against 714 in the community image, which its source describes as dumped after a settings clear.

So this board runs unmodified stock P3.00 code; only its saved settings differ. Anyone with the public stock image has the same code bytes. The NVRAM region is this board's own and may contain install-specific data (boot entries, identifiers); it has not been decoded record by record.

## Handling

- Stored at `~/bc250-bios-backups/` on the operator's machine: `bc250-bios-P3.00-2026-12-03.bin` (+ the two raw reads and a `PROVENANCE-*.txt`), all `chmod 444`.
- **Kept off git** — protected firmware; do not commit or redistribute.
- Restore path if a later flash edit goes wrong: write the backup back with flashrom over the same Tigard setup.

## Limitations

- One board, one dump. Verified by read-twice equality and content markers, and diffed against the community stock P3.00 image (above). No image is redistributed here.
- The backup secures the **flash**. The UMA change actually applied (see the [memory split record](../board/MEMORY-SPLIT-2026-11-30.md)) was done via **CMOS**, which this backup does not capture; a CMOS clear reverts UMA independently of the flash.
