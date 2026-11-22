# BC-250 peripheral paths from GenCAD

Offline evidence for [PLAT-001](https://github.com/zachshallbetter/bc250-platform/issues/8) and [VIRT-008](https://github.com/zachshallbetter/bc250-platform/issues/105). [Machine-readable traces](peripheral-paths.json) name the endpoints of each net segment and intermediate components. The source is the [hash-verified complete GenCAD](CONNECTIVITY-REPORT.md). Its revision match, component population, and actual link negotiation remain unverified.

## M.2 switch

The pin map for the CBTL04083**B** package gives four differential channels on `M2U2`. All four common A channels reach the M-key connector `M2_1`. The C pins reach two transmit/receive lane pairs on the `SU1` FCH. On the B side, channels 2 and 3 reach the SATA/GPP-labelled lane-3 nets. B-side channels 0 and 1 are marked NC in GenCAD. The table below describes the CAD routes with the corresponding vendor selector semantics. [NXP datasheet, Tables 3–4](https://www.nxp.com/docs/en/data-sheet/CBTL04083A_CBTL04083B.pdf)

| Selector input | Switch route | CAD endpoint |
|---|---|---|
| High | A to C | Two FCH GPP lane paths, numbered 0 and 1 in the net names |
| Low | A to B | One SATA/GPP-labelled transmit/receive path on channels 2 and 3. Channels 0 and 1 have no B-side route. |

Both shutdown inputs are on the CAD ground net. Selector pin 30 shares `M2_1_CFG` with connector pad 69, the `M2SR21` pull-up, ground-side `M2SR16` footprint and `XC183`. The actual selector level and policy remain unknown. The JSON preserves the exact CAD P/N spellings, including where they differ from the vendor pin names. The virtual topology can represent two selectable routes and an unknown selector. Maximum negotiated speed, supported endpoint protocols, and the board’s power-on default require target evidence.

## USB and Ethernet

- **USB SuperSpeed.** Both RX pairs share `SU1` and `USB_3_4` nets. Both TX pairs reach the same connector through four individual coupling capacitors, `U3C7`, `U3C9`, `U3C10` and `U3C11`. The USB 2.0 nets `P±10` and `P±11` are shared between the `USB2` and `USB_3_4` footprints. They also have two sets of series positions leading to different FCH nets. The CAD does not establish which combination is populated or how many independent ports enumerate. [AMD Bolton-D2H databook](https://www.amd.com/content/dam/amd/en/documents/archived-tech-docs/datasheets/Bolton_D2-D2H-D3-D4_Databook.pdf)
- **Ethernet.** The four lane-2 GPP lines run between `SU1` and the Realtek `U30` through `GC22–GC25`. All four MDI pairs reach `LAN1`. This is a distinct CAD route from the M.2 lane-0/1 path. Installed MAC revision, PHY firmware actually requested, PCIe link speed and wake behavior remain target observations. [Realtek part reference](../chips/realtek-rtl8111h.md)
- **USB firmware.** The P3.00 xHCI slot contains three consecutive signed-header files, occupying 528, 12,800 and 12,800 bytes. This explains the apparent size discrepancy with PSPTool’s first-file view. Header flags are metadata. Which file the installed FCH uses and under what conditions remain open. [CAP-017 directory findings](../firmware/PSP-DIRECTORY-P3.00.md)

## Verify the paths and limits

Run the repository GenCAD parser against a local copy whose hash matches `board_source_sha256` in the evidence JSON. Use `--strict --graph` and keep the full output private. Each JSON endpoint must belong to its stated net. A series part must appear once on each segment, with distinct pads. Mux paths must match the vendor's B-package pin map. NC pads are isolated placeholders.

After the commissioning gates in PLAT-001, a useful stock capture describes the installed M.2 endpoint, its parent PCI bridge, and negotiated width and speed. Include the USB tree mapped to physical connectors and the NIC PCI/subsystem IDs, driver, and PHY patch status. That capture can test route predictions without forcing selector changes or writing hardware registers. No board access or runtime tests were performed for this trace.
