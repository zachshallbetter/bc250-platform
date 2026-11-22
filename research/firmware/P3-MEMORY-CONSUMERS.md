# BC-250 P3.00 memory consumers

November 21, 2026 · Offline L0 evidence for [CAP-018](https://github.com/zachshallbetter/bc250-platform/issues/94) and [CAP-006](https://github.com/zachshallbetter/bc250-platform/issues/41) · [Machine-readable evidence](p3-memory-consumer-evidence.json)

## The x86 `$INV` path

Two modules have code that reads the `$INV` format produced by the [AMD CBS serializer](P3-CONSUMER-TRACE.md#setup-settings-and-exact-code-boundary). Both ask for an `NVTB`-tagged buffer, compare the `$INV` signature, then scan records from byte `0x20`. They use a 16-bit ID and the low two bits of the record's size field to select 1-, 2-, 4-, or 8-byte values. A record ID of `0xffff` terminates the search. Both have a separate fallback buffer path. These are static format and caller matches. The exact producer-to-`NVTB` placement for a particular boot remains untraced.

| Module | Lookup / signature-check RVAs | Direct callers verified |
|---|---|---|
| `AmdFabricAriPei` | `0x1d3c` / `0x1dfc` | `0x1ebd` asks for `0x10ff`, and `0x1f94` asks for `0x1104`. The callers use the returned values in fabric branches. |
| `AmdCcxVhAriDxe` | `0x5ac4` / `0x5bbe` | `0x5ca5` asks for `0x1000`, and `0x5cf1` asks for `0x1001`. The returned values enter CPU policy branches. |

The bounded literal scan found eight modules containing `$INV` across 251 parsed stock PE32, TE and raw sections. In the eight matches, the static instruction checks distinguish the two readers above from serializer sites. `AmdFabricAriPei` has both forms. I found no verified caller of the readers requesting **UMA mode `0x113d`, UMA size `0x113e`, or memory clock `0x11ed`**. The scan cannot rule out a computed ID, an indirect consumer, omitted content or a different handoff.

## The ARM APCB path

The five compressed AMD bootloader entries `ABL0–4` decoded offline from both private P3.00 images. Their packed and decoded SHA-256 hashes match across the pair. The payloads contain ARM entry veneers and Thumb code. None of the five decoded bodies contains the literal `$INV` marker. That result bounds the scan, while leaving any cross-processor configuration translation open. [Pinned directory interpretation and hashes](https://github.com/zachshallbetter/bc250-platform/blob/4bf4be6be26afecdc2d9c9da675bc072b3937b08/research/firmware/PSP-DIRECTORY-P3.00.md)

`ABL0` sets the primary APCB type `0x60` at body offset `0x36`, calls a boot service at `0x4e` with the destination `0x7a000`, and branches to an APCB load error if the status or returned size fails its checks. `ABL2`'s lookup routine at `0x22d0` references that same destination via its literal at `0x23a0`. The routine uses the declared APCB length, compares the group ID, type ID and selector, and returns a pointer past the 16-byte record header. The service implementation and actual boot-time buffer contents remain outside the trace.

### Which MEMG records are read

All six IDs below are present in primary APCB group `0x1704`. Offsets in this table are relative to the decoded ABL2 body.

| MEMG type | ABL2 evidence | What is verified |
|---|---|---|
| `0x0052` | `0x3308 → 0x1be4 → 0x1c34` | The routine preparing Phase 2 calls a wrapper whose APCB lookup passes group `0x1704`, type `0x52`, selector zero. The code reads selected fields from the returned 108-byte record body into a configuration block. |
| `0x0053` | `0x3314 → 0x1c7c → 0x1ccc` | A second wrapper in the same Phase 2 sequence requests type `0x53`, selector zero, and reads fields from the returned 32-byte body. The sequence calls the routine labeled Phase 2 DRAM Training at `0x3362`. |
| `0x0007`, `0x0008` | Switch cases at `0x1f44`, MEMG branch at `0x1fb4`, lookup at `0x2090` | The shared APCB parameter-initialization branch starts at type 7 and iterates twice. It processes configuration data after a successful lookup. Which invocations take this branch on the reference board remains open. |
| `0x0031`, `0x0050` | Record headers present | No verified caller or body consumer in this pass. Presence alone does not establish use. |

ABL1 and ABL3 also contain explicit `0x52` and `0x53` lookups in their copies of the helper. ABL4 contains the shared parameter-lookup branch. Those are code references. The stronger Phase 2 evidence above includes caller and returned-body use.

### UMA and target memory clock

- **UMA.** ABL1 reads and logs the mode and size fields in its boot-configuration structure at `0x1760` and `0x176e–0x1772`. It also has a separate indexed input associated with the UMA frame-buffer-size diagnostic at `0x7ba6–0x7bbc`. ABL3 has a conditionally gated, range-checked UMA-size override at `0x5fb8–0x5ff6`. These are actual ARM reads and uses. Their input lineage back to `AmdSetup` or a particular MEMG record is still open.
- **Memory clock.** ABL1 calls the GDDR6 target-speed routine at `0x7c5c`. The routine reads a boot-configuration field at `0xac38` on one branch, then writes a selected target into channel state at `0xac72`. This identifies the training-side code path. The trace does not map x86 record `0x11ed` to that field, decode its encoding, or establish the physical clock.

## Reproduction and limits

1. Use the two private images and SHA-256 digests in the evidence file. Reuse the [pinned BIOS extractor](https://github.com/zachshallbetter/bc250-platform/blob/a62c929829bce56b0b65f848a39c6a2c82d250af/tools/bios_profile.py) for host sections. The [previous trace](P3-CONSUMER-TRACE.md#reproduce-and-falsify-offline) documents PE32/TE address handling. Compare the two reader section hashes, then follow actual arguments into the lookup instead of relying on immediate-ID search alone.
2. Use directory offsets, lengths, and compression flags from the pinned 0.2 profile for `0x30–0x34`. Verify each packed hash and bound the size field at header offset `0x54` within the entry. Decode the zlib stream beginning at `0x100` with an output cap and require end-of-stream. Compare decoded sizes and hashes. Offline use of the compression format supplies no new signature or trust result.
3. Disassemble the decoded bytes in ARM and Thumb modes with a zero-based origin. Use aligned literal pools and actual branch targets to disambiguate code from embedded data. At the ABL2 lookup confirm the group/type/selector registers, then follow the returned pointer to the field loads. Compare record IDs and lengths against the independently bounded APCB inventory.
4. The local analysis used LLVM objdump 23.1.5 and GNU objdump 2.47.20260726. All findings concern the exact P3.00 pair. No board was accessed, no firmware code ran, and no payloads or disassembly listings are committed. No rollback is needed for this offline experiment.
