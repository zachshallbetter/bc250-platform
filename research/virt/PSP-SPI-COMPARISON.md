# Compare PSP SPI captures offline

[Issue #175](https://github.com/zachshallbetter/bc250-platform/issues/175) · [Public capture source pins](PSP-HANDOFF-PREFLIGHT.md#public-spi-capture-comparison)

The comparator reads the ordered address and length of each in-range opcode `0x03` read. It ignores timestamps and consumes capture metadata only.

```sh
python3 tools/psp_spi_compare.py reference.csv reference.json candidate.csv candidate.json
```

The CSV has four columns in the order `timestamp,opcode,address,length`, as in the pinned public traces. The last stats line after the data supplies `txn_dropped` and `pio_overflow`. The metadata alongside each capture identifies the origin (`board`, `public`, `emulator`, or `synthetic`), boot (`cold` or `warm`), capture window, completion, flash size, and SPI image digest. For a physical board, include the PCB revision and the digests of two matching SPI backups:

```json
{
  "origin": "board",
  "boot": "cold",
  "window": "reset-to-loader",
  "window_complete": true,
  "flash_bytes": 16777216,
  "board_revision": "example",
  "spi_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "spi_backup_sha256": [
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  ]
}
```

Use `null` for an unknown SPI hash. Set `window_complete` only when both intended endpoints were observed. For validation, preserve a separate trace from the matching board and flash image, with its trace digest, and keep it separate from the capture used to develop the model.

The report gives the last matching read and first different or missing read, with one-based indices into the filtered sequences. `incomparable` means the metadata identifies different inputs or capture windows. `incomplete` means at least one input has unknown provenance, reported losses, missing endpoints, or excluded operations. An observed difference in an incomplete capture may reflect the capture itself. `match` applies to the selected SPI reads. Additional evidence is needed for firmware execution or a full-board equivalence claim. Exit status 0 means match, 1 means any other comparison verdict, and 2 means invalid or unreadable input.

## Pinned public comparison

The two public cold logs (`boot7-cold.csv` and `boot9-cold.csv`) were checked against their pinned trace digests before comparing. Their records used `origin: public`, `boot: cold`, `window: public-logger-window`, `window_complete: false`, a 16 MiB flash size and a null SPI hash. Two runs produced identical reports. The verdict was `incomplete`. The first recorded reads differ, and both captures show PIO overflows. The result supplies a repeatable baseline for the comparator and leaves hardware-to-emulator comparison pending.
