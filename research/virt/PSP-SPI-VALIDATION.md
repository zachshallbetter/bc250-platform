# Robin reset-to-loader SPI comparison

The private 250 MHz and 100 MHz DSLogic sessions produced identical sequences for their first 12,000 in-range standard reads. Read numbers below count complete `0x03` transactions with at least one whole data byte.

| Flash range first touched | Read in both sessions |
| --- | ---: |
| Embedded Firmware Structure signature | 5 |
| PSP directory | 10,392 |
| Off-chip loader slot | 10,648 |

Both exports were decoded from the first observed chip-select assertion using the sessions' saved SPI mode 0 and MSB-first settings. The input archive SHA-256 is `0d7a89a37ce6c49df939e02ad1bf7fd043678ed4f30586b4743a1c468f656dd8`. The export contains the 24-bit flash offset and the length derived from clocks after the 32-bit command and address. The two JSONL exports share SHA-256 `5322b5656cbe4b6c949c7e051569691a957117bde57c5c9bc0f6f2c2dc7c1ee2`. The session files and exports are stored privately. These captures anchor transaction order from first chip select. They lack a verified reset edge and contain no on-die register observations.

## Compare an emulator trace

Export one JSON object per complete `0x03` flash transaction in acquisition order. Use byte offsets within the 16 MiB flash and the payload byte count. For example, a synthetic four-byte read at byte offset 16 is `{"offset":16,"length":4}`. A CPU-side load or an aperture access must first be attributed to a flash transaction before it can be compared at this level.

```sh
python3 tools/compare_spi_reads.py /private/board-250mhz.jsonl /private/emulator.jsonl
```

The tool reports the matching read count and the expected and observed values at the first mismatch. `matched_prefix` means the emulator trace ended while it still matched the reference. `reference_exhausted` means the emulator trace continued beyond the supplied board window. `match` means the supplied sequences have identical length and contents. An empty emulator trace reports `no_reads`. Mismatches and empty emulator traces exit with status 1. Input errors exit with status 2.

The two board exports match through all 12,000 reads. Emulator-to-board comparison becomes possible when a bring-up run exports its first complete flash read. [VIRT-014 reset-to-loader milestone](https://github.com/zachshallbetter/bc250-platform/issues/176)
