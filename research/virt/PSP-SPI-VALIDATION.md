# Robin reset-to-loader SPI comparison

The private 250 MHz and 100 MHz DSLogic sessions produced identical sequences for their first 12,000 in-range standard reads. Read numbers below count complete `0x03` transactions with at least one whole data byte.

| Flash range first touched | Read in both sessions |
| --- | ---: |
| Embedded Firmware Structure signature | 5 |
| PSP directory | 10,392 |
| Off-chip loader slot | 10,648 |

Both exports were decoded from the first observed chip-select assertion using the sessions' saved SPI mode 0 and MSB-first settings. The input archive SHA-256 is `0d7a89a37ce6c49df939e02ad1bf7fd043678ed4f30586b4743a1c468f656dd8`. The export contains the 24-bit flash offset and the length derived from clocks after the 32-bit command and address. The two JSONL exports share SHA-256 `5322b5656cbe4b6c949c7e051569691a957117bde57c5c9bc0f6f2c2dc7c1ee2`. The session files and exports are stored privately. These captures anchor transaction order from first chip select. They lack a verified reset edge and contain no on-die register observations.

## Export a DSView session

Extract the `.dsl` session to a private directory. With NumPy installed in your Python environment, run

```sh
python3 tools/dsview_spi_reads.py /private/board.dsl --limit 12000 > /private/board.jsonl
```

Use a DSView v3 session with a saved, active-low, mode 0, MSB-first, eight-bit SPI decoder. The exporter reads chip select, clock, and MOSI. It emits flash offsets and byte counts for complete standard reads. Read frames it cannot export are counted on stderr, and the command exits 1 because the trace is then incomplete; pass `--allow-dropped-reads` to accept that. This covers a partial `0x03` frame, a `0x03` read past 16 MiB, and fast, dual, quad and 4-byte reads. Non-read commands are ignored. It reproduced all 12,000 reference records for each session using the raw sample blocks. [Upstream DSLogic method](https://github.com/PSPReverse/PSPTrace/issues/2#issuecomment-7149778352)

## Compare an emulator trace

Export one JSON object per complete `0x03` flash transaction in acquisition order. Use byte offsets within the 16 MiB flash and the payload byte count. For example, a synthetic four-byte read at byte offset 16 is `{"offset":16,"length":4}`. A CPU-side load or an aperture access must first be attributed to a flash transaction before it can be compared at this level.

```sh
python3 tools/compare_spi_reads.py /private/board-250mhz.jsonl /private/emulator.jsonl
```

PSPEmu's `--spi-flash-trace` output can also be read directly.

```sh
python3 tools/compare_spi_reads.py /private/board-250mhz.jsonl /private/emulator.csv --candidate-format pspemu-csv
```

The CSV converter counts the data rows in each numbered packet and reports only the offset and length. Keep the original CSV private because its MISO column contains flash bytes. PSPEmu groups adjacent aperture reads into one synthetic packet. Its packet sizes can differ from the board's chip-select frames even when the same byte ranges are read. Treat the first mismatch as a place to inspect the access order and packet boundaries. [PSPEmu flash trace implementation](https://github.com/cachenetics/PSPEmu/blob/02ec67b95cec401104cec513e569e36da7bb2d48/psp-dev-flash.c#L75-L115)

The tool reports the matching read count and the expected and observed values at the first mismatch. `matched_prefix` means the emulator trace ended while it still matched the reference. `reference_exhausted` means the emulator trace continued beyond the supplied board window. `match` means the supplied sequences have identical length and contents. An empty emulator trace reports `no_reads`. Mismatches and empty emulator traces exit with status 1. Input errors exit with status 2.

If the first difference is a packet length, run the same comparison with `--ignore-packet-boundaries`. This checks the sequence of flash byte offsets, including rereads. A match can span multiple packets on either side. The output reports `matched_bytes` and, on a mismatch, both read numbers and the first differing offsets. A match in this mode establishes address order with packet boundaries ignored. Use the default comparison for packet-level agreement.

The two board exports match through all 12,000 reads. A synthetic run of pinned PSPEmu `02ec67b` read four bytes at each edge of a 16 MiB test image. Its emitted CSV matched both expected reads. A second synthetic run made three four-byte reads. PSPEmu combined the two adjacent reads in its CSV. The default comparison reported a packet-length mismatch, and the address comparison matched all 12 bytes. Splitting the 12,000 board reads at interior byte boundaries also preserved the full 47,940-byte address sequence. Emulator-to-board comparison becomes possible when a Robin bring-up run exports its first complete flash read. [VIRT-014 reset-to-loader milestone](https://github.com/zachshallbetter/bc250-platform/issues/176)
