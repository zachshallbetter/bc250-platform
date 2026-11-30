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

## Result: why it fails, and why we are not pursuing it (captured 2026-11-30)

Step 1 was run (debug enabled on the loaded `cdc_ncm`, device re-enumerated via the `authorized` toggle). The verbose log gives the exact cause:

```
cdc_ncm 6-1:1.0: Setting CRC mode off
cdc_ncm 6-1:1.0: Setting NTB format to 16-bit
cdc_ncm 6-1:1.0: dwNtbInMaxSize=32764 dwNtbOutMaxSize=32764 ... flags=0xbb
cdc_ncm 6-1:1.0: failed to collect endpoints
cdc_ncm 6-1:1.0: bind() failure
```

(Same for `6-1:1.2`.) The NCM negotiation succeeds; the bind fails at **"failed to collect endpoints."** The data interface is on altsetting 0, which has **no endpoints** (`6-1:1.1 bAlternateSetting=0, bNumEndpoints=0`); the bulk endpoints are in altsetting 1, and `cdc_ncm` does not switch to it for this device. This is a driver/quirk gap for Apple's two-function "Mac" NCM layout, not a configuration error: `new_id` cannot help, because the active altsetting genuinely exposes no endpoints. (An earlier attempt that reloaded the module instead of re-enumerating showed no verbose log — unloading `cdc_ncm` clears its dynamic-debug flag, so the reloaded module came up with debug off.)

**Decision: not pursued.** The wired link `enp4s0` is up at **1000 Mbit/s** (~110 MB/s). This USB link is USB 2.0, ~40 MB/s at best, so even if the quirk were fixed it would be ~3× slower than the Ethernet already in use (the host-to-board rsync runs over SSH on the wired link). Fixing it would need a kernel NCM quirk or a newer mainline driver for `05ac:1905`; tracked as a low-priority gap, not a task. Use gigabit Ethernet for transfers.

## Bringing up the Mac link (reference runbook, L1, needs root on the board)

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
- The bind-failure cause is confirmed (above): the data interface exposes no endpoints on its active altsetting. The remaining runbook steps (sibling drivers, throughput test) were not run, because the link is not being pursued in favour of gigabit Ethernet.
- `new_id` forcing a sibling driver can make an interface appear without it working correctly; it would not help here, since the endpoints are absent on the active altsetting.
