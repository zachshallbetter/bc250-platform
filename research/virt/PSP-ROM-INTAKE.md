# Robin PSP ROM intake

[Issue #175](https://github.com/zachshallbetter/bc250-platform/issues/175) · [Reset-to-loader milestone #176](https://github.com/zachshallbetter/bc250-platform/issues/176)

## Private attachment inventory

The sender identified the first four files in the BC-250 ROM correspondence. Local byte lengths match the attachment metadata. The SHA-256 values were computed on the original files. The stock SPI image independently matches the size and digest in the P3.00 profile.

| File | Reported role | Local bytes | SHA-256 |
|---|---|---:|---|
| `rom250.bin` | BC-250 on-die PSP Boot ROM | 65,536 | `3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf` |
| `ipl_250.bin` | BC-250 off-chip loader dump | 65,536 | `0fc6e10dee505543ecc750fd2c490beecd792f2e031e7c508dbc19a9bffa654f` |
| `IPL_C05.bin` | AMD 4700S C05 off-chip loader dump | 65,536 | `9e814ba83bf9a066f996181ded7d655ae5b7c213a7431dca3607c1c47222b52e` |
| `IPL_C05.bin.i64` | Third-party partial analysis of the 4700S loader | 3,859,667 | `98298122b5f9d9d2a0802fb566c489f067c6feae538a08fe4230eed055456030` |
| `BC250_3.00.ROM` | Stock P3.00 community SPI image | 16,777,216 | `07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c` |

The sender describes a cross-platform Boot ROM match. This set contains one file identified as the on-die ROM, so an independent match still needs another digest or sample. The BC-250 loader's BIOS revision, the ROM's capture scope, and the silicon revisions still need confirmation. The 4700S loader and its analysis are comparison evidence. Keep the files in private storage.

## Researcher board SPI image

The researcher later supplied `bc250_clean.7z` (2,003,228 bytes, SHA-256 `995456bdfac436dbb0a371d618f3ddf737d2173b4f1b755b74d556810b065fdc`) as the BIOS believed to be from the BC-250 used for his work. It contained one regular file, `bc250_clean.bin` (16,777,216 bytes, SHA-256 `25081aa6427de5e596286abbba794d8a3792b6360a93fde8255b8a6432bff237`).

The read-only profiler found the same 23 directory slots as the stock P3.00 profile, at the same offsets and sizes. All 19 PSP entry digests agree, including the 43,008-byte off-chip loader slot (type `0x01`, SHA-256 `9c428e418aed5b1b37937704e39efb587e7576a7b92340cdcf6ec75d3109e766`). Of the four BIOS directory entries, the primary APCB (`0x60`) and BIOS region (`0x62`) differ. The researcher image and stock P3.00 therefore share the recorded PSP directory payloads while retaining distinct whole-image hashes. This comparison leaves the relationship between the on-flash loader slot and the separately supplied 65,536-byte loader capture unverified. [Stock directory audit](../firmware/PSP-DIRECTORY-P3.00.md)

## Verify a local copy

```sh
python3 tools/rom_intake.py /private/path/rom250.bin \
  --kind boot-rom --source "private researcher correspondence" \
  --expected-byte-length 65536
```

The command records the observed SHA-256 and length without printing file bytes or the local path. Supply `--expected-sha256` when an independent digest is available. A `null` match means there was no reference value for that check. A length or digest mismatch exits with status 1. Add the board and silicon revisions, BIOS version for the loader, raw or normalized capture scope, and reuse terms as they are confirmed. Use the raw file for the initial fingerprint and record a separate digest for any normalized derivative. Firmware execution and a board-matched trace comparison are tracked separately in #176.

## Configuration result

Two runs of the pinned [configuration probe](PSP-HANDOFF-PREFLIGHT.md#reproduce-locally) opened the local `rom250.bin` and hash-verified stock `BC250_3.00.ROM` in `on-chip-bl` mode with `zen2-standard`. Both exited successfully before creating a PSP core. The probe uses a generic profile. The local digest fingerprints the supplied ROM, and provenance and compatibility with the selected stock image remain open. The P3.00 image is a source-qualified community copy. A corresponding board capture and the start conditions in #176 remain pending.

The same configuration-only probe also accepted the researcher SPI image with the supplied ROM in two runs. These runs did not establish actual PSP execution, native authentication, or transfer into the off-chip loader.
