# Driver inventory and the Mac USB link (2026-11-30)

[PLAT-001](https://github.com/zachshallbetter/bc250-platform/issues/8) · **Measured on one project board** · read-only collection over SSH · companion to the [first-boot inventory](FIRST-BOOT-2026-11-30.md)

What binds a driver and what does not, on the installed Ubuntu 26.04.1 (kernel `7.0.0-44-generic`). The finding: no driver is missing from the system. The open items are one device whose driver is present but not loaded, and one external link whose driver is present but fails to bind.

## PCI functions with no driver bound

| Function | Device | Needs a driver? |
|---|---|---|
| `00:00.0` | Ariel Root Complex `1022:13e0` | No. Host bridge; Linux binds none |
| `00:01.0`, `00:08.0` | Ariel PCIe dummy host bridges `1022:13e2` | No |
| `00:14.3` | FCH LPC bridge `1022:780e` | No. The LPC path to the Super I/O is used without a PCI driver |
| `00:14.4` | FCH PCI bridge `1022:780f` | No |
| `00:18.0`–`00:18.7` | Zen data-fabric functions (Ariel device 24) `1022:13f0`–`13f7` | No. The data fabric has no Linux driver; `k10temp` reads CPU temperature by CPU family, not through these |
| `01:00.2` | **AMD PSP/CCP crypto co-processor `1022:143e`** | **Yes, and it is unbound** (see below) |

Everything except `01:00.2` is a normal unbound platform function. The GPU (`amdgpu`), NVMe (`nvme`), Ethernet (`r8169`), SATA, USB host controllers and HD-audio all bind correctly (see the first-boot record).

### CCP crypto co-processor (`1022:143e`, unbound)

The `ccp` driver is present (`/lib/modules/.../crypto/ccp/ccp.ko.zst`) but not loaded and not bound, so the PSP's crypto/RNG offload is unused. `sudo modprobe ccp` would attempt it, but it may not attach if this Cyan Skillfish PSP is not in the driver's PCI ID table. Low priority: it affects crypto acceleration, not platform function. Not yet attempted on this board.

## Wi-Fi

`rfkill list` returns nothing: no wireless radio is visible to Linux. The BC-250 has no onboard Wi-Fi. Any Wi-Fi would be a USB adapter, which is not attached in this capture.

## The Mac USB networking link (no driver bound)

An Apple "Mac" USB device (`05ac:1905`) is attached to the USB-2 (480 Mbit/s) port — the host-to-host transfer link. The relevant USB networking drivers are all present and loaded (`cdc_ncm`, `cdc_ether`, `cdc_mbim`, `usbnet`), but the kernel logged, at enumeration:

```
cdc_ncm 6-1:1.0: bind() failure
cdc_ncm 6-1:1.2: bind() failure
```

So this is a **bind failure, not a missing driver**. No `usb0`/`ncm*` network interface was created; the board's only interfaces are `enp4s0` (wired), `lo` and `tailscale0`.

What the Mac presents (from its descriptors, serial omitted):
- **Two** separate CDC-NCM network functions, each a Communications interface (class 2, subclass `0x0d` NCM) paired with a CDC Data interface (class 0x0a).
- Each data interface has the standard two alternate settings: altsetting 0 with no endpoints, altsetting 1 with the data endpoints.
- `bmNetworkCapabilities 0xbb`, `wMaxSegmentSize 16014` — ordinary NCM values.

The likely causes, in order: the unusual two-NCM-function layout confuses `cdc_ncm`'s matching; or the Mac side has not brought its end of the link up, so the data interface stays on the endpoint-less altsetting. The exact rejection reason is not in the default log and has to be read with dynamic debug (below). This is separate from Wi-Fi and from the CCP.

## Bringing up the Mac link (proposed, L1, needs root on the board — not yet run)

Read-mostly USB debugging. It loads no firmware and touches no MMIO, registers, clocks or power. The one write-ish action (`new_id`) only asks an already-present driver to try an extra USB ID and is undone by unplugging. The agent can run the read-only captures over SSH; the `sudo` steps are the operator's.

1. **Get the real failure reason.** Turn on the driver's debug output, replug the cable, and read why bind failed:
   ```sh
   echo 'module cdc_ncm +p' | sudo tee /sys/kernel/debug/dynamic_debug/control
   sudo dmesg -C                      # clear, then replug the USB cable
   dmesg | grep -iE 'cdc_ncm|ncm|usb 6-1'
   ```
   The dynamic-debug lines name the exact check `cdc_ncm_bind` failed (for example a missing data altsetting, or no usable NCM function). That decides which of the next steps applies.
2. **Confirm the Mac end is up.** On the Mac, the matching interface must be active: System Settings → Network should show the USB/"Mac" link, and bringing it up (a manual IP, or Internet Sharing over it) makes macOS select the data altsetting. An NCM data interface left on altsetting 0 has no endpoints to bind.
3. **If `cdc_ncm` still refuses, try the sibling drivers by hand.** Each is reversible (unplug to undo):
   ```sh
   echo 05ac 1905 | sudo tee /sys/bus/usb/drivers/cdc_ether/new_id
   # or, for the MBIM path:
   echo 05ac 1905 | sudo tee /sys/bus/usb/drivers/cdc_mbim/new_id
   ```
   Then check for a new interface: `ls /sys/class/net` and `dmesg | tail`.
4. **If an interface appears** (`usb0`/`ncm0`/`enx…`), give both ends static addresses on a private `/30` and test throughput:
   ```sh
   sudo ip addr add 10.55.0.2/30 dev <iface>; sudo ip link set <iface> up   # BC-250
   # Mac: 10.55.0.1/30 on its USB link, then: iperf3 -s (one end), iperf3 -c <peer> (other)
   ```
   Expect roughly 35–40 MB/s on this USB-2 link regardless of tuning.
5. **If nothing binds**, capture the full `lsusb -v` for the device and the dynamic-debug log, and treat it as a kernel NCM-quirk gap for this Apple device rather than a configuration error. A targeted quirk or a newer mainline kernel would be the path, tracked separately.

Turn the debug output back off afterwards: `echo 'module cdc_ncm -p' | sudo tee /sys/kernel/debug/dynamic_debug/control`.

## Limitations

- One board, one capture, read-only. The Mac's serial number is deliberately not recorded.
- The bind-failure cause is not yet confirmed; step 1 is what establishes it.
- The debug steps are a plan and have not been run on this board. `new_id` forcing a sibling driver can make an interface appear without it working correctly; verify with an actual throughput test before trusting it.
