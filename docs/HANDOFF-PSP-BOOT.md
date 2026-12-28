# Handoff: Robin PSP boot emulation

**State on 2026-12-28: paused, no work in flight.** Read this before picking up any ticket below. It covers this workstream only. For other work, use the [backlog](../backlog/issues.json).

## Where it stopped

The mask ROM runs in the offline Unicorn harness until it polls SMN `0x0145e000` bit 0 at PC `0xffff0708`. It never leaves that loop, because the harness returns `0`. Two identical runs are recorded in [`runs/2026-11-25-virt-176/`](../experiments/psp-local-axi-probe/runs/2026-11-25-virt-176/).

The stricter PSPEmu observer stops earlier, at the first unassigned write after 27 instructions ([reset run](../research/virt/PSP-RESET-RUN.md)).

Not reached: any guest flash read, the off-chip loader, or an authentication outcome.

## Next step

Find evidence for one of these, with its source recorded:

- `0x03200054` bit 0, which skips the wait when set; or
- `0x0145e000` bit 0, which ends the wait when set.

A register definition or related firmware would do. So would a board observation, which goes through the board workstream and [SAFETY.md](SAFETY.md). If no evidence turns up, record what was searched on #183 and stop there.

A run that forces either bit can map later accesses, provided the forced value is named as an assumption in the result.

## Already tried

| Attempt | Result |
|---|---|
| Force `0x03200054` or `0x0145e000` to learn which path the hardware takes | Cannot work. Either value advances the ROM by construction (#244) |
| Force every polled bit to the same value | Fails at `0xffff4f38`, which waits for a bit to clear while earlier polls wait for one to set |
| Look up the `0x0145xxxx` registers in recon's `smn-registers.json` at `803cde4` | None are listed |
| Use PSPEmu's `psp-dev-flash.c` at `02ec67b` as a model for the `0x03220000` aperture | It registers flash directly and has no aperture translation. Other PSPEmu files were not searched for one |
| Use PSPEmu's off-chip mode for a reset-time flash trace | It copies the loader into SRAM and records no flash reads |
| Find the address map at commit `e40e7aa` | Not on GitHub or in the maintainer's main clone (#246) |

The models in [`robin_bringup_devices.py`](../research/virt/robin_bringup_devices.py) are synthetic. None is wired into the harness, and passing unit tests say nothing about the hardware.

## Tickets

| Ticket | Backlog | Holds |
|---|---|---|
| [#170](https://github.com/zachshallbetter/bc250-platform/issues/170) | VIRT-014 | Parent |
| [#183](https://github.com/zachshallbetter/bc250-platform/issues/183) | VIRT-017 | Register evidence. **Start here** |
| [#176](https://github.com/zachshallbetter/bc250-platform/issues/176) | VIRT-018 | Reset-to-loader runs. Blocked on #183 |
| [#184](https://github.com/zachshallbetter/bc250-platform/issues/184) | VIRT-019 | What `0x03210000` does in hardware |
| [#175](https://github.com/zachshallbetter/bc250-platform/issues/175) | VIRT-016 | ROM provenance and board captures |
| [#186](https://github.com/zachshallbetter/bc250-platform/issues/186) | VIRT-020 | First flash trace and SPI comparison |
| [#187](https://github.com/zachshallbetter/bc250-platform/issues/187) | VIRT-021 | Boot beyond the first flash read. Blocked on #186 |

## Inputs and commands

The register evidence search needs no firmware. A ROM run needs `rom250.bin`, 65,536 bytes, SHA-256 `3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf`.

It is kept in the maintainer's git-ignored `firmware-dumps/` and a private backup, so a cloud session will not have it. Ask the maintainer to run the command on the machine that holds it. Never commit it.

```sh
python3 -m pip install -r requirements-dev.txt
python3 -I experiments/psp-local-axi-probe/emulate_bringup.py <rom250.bin>
python3 -m unittest discover -s tests
```

GitHub CI is started by hand only. The local test run is the check of record.

## Reference

- [Register specification](../research/virt/ROBIN-BRINGUP-REGISTERS.md)
- [`0x03210000` finding](../research/firmware/PSP-LOCAL-AXI-0x03210000.md)
- [SPI comparison](../research/virt/PSP-SPI-VALIDATION.md)

Update or remove this page when the work resumes.
