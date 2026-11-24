# Robin PSP ROM intake

[Issue #175](https://github.com/zachshallbetter/bc250-platform/issues/175) · [Reset-to-loader milestone #176](https://github.com/zachshallbetter/bc250-platform/issues/176)

## Private attachment inventory

The sender identified the following attachments in the BC-250 ROM correspondence. The lengths below are Gmail attachment metadata. Local SHA-256 values and byte lengths are pending.

| File | Reported role | Attachment size |
|---|---|---:|
| `rom250.bin` | BC-250 on-die PSP Boot ROM | 65,536 bytes |
| `ipl_250.bin` | BC-250 off-chip loader dump | 65,536 bytes |
| `IPL_C05.bin` | AMD 4700S C05 off-chip loader dump | 65,536 bytes |
| `IPL_C05.bin.i64` | Third-party partial analysis of the 4700S loader | 3,859,667 bytes |

The sender describes a cross-platform Boot ROM match. This set contains one file identified as the on-die ROM, so an independent match still needs another digest or sample. The BC-250 loader's BIOS revision, the ROM's capture scope, and the silicon revisions still need confirmation. The 4700S loader and its analysis are comparison evidence. Keep the files in private storage.

## Verify a local copy

```sh
python3 tools/rom_intake.py /private/path/rom250.bin \
  --kind boot-rom --source "private researcher correspondence" \
  --expected-byte-length 65536
```

The command records the observed SHA-256 and length without printing file bytes or the local path. Supply `--expected-sha256` when an independent digest is available. A `null` match means there was no reference value for that check. A length or digest mismatch exits with status 1. Add the board and silicon revisions, BIOS version for the loader, raw or normalized capture scope, and reuse terms as they are confirmed. Use the raw file for the initial fingerprint and record a separate digest for any normalized derivative. Firmware execution and a board-matched trace comparison are tracked separately in #176.
