# Set up a BC-250 for everyday Linux use

A step-by-step setup for an ASRock BC-250 running Ubuntu: more usable RAM, a quieter fan, a cooler GPU and Steam. Every step says how to undo it, and every number comes from the board described in the [first-boot record](../research/board/FIRST-BOOT-2026-11-30.md) (stock BIOS P3.00, Ubuntu 26.04, kernel 7.0.0-44).

Do the steps in order. Each one stands on its own, so you can stop after any of them.

| Step | What you get | Risk | Undo |
| --- | --- | --- | --- |
| [0. Back up and add a fallback boot entry](#0-before-you-change-anything) | A way back from every later step | None | Not needed |
| [1. Memory](#1-memory) | 7.0 GiB of system RAM becomes 11.4 GiB | Low (CMOS setting, cleared by a CMOS reset) | One command and a reboot |
| [2. Fan curve](#2-a-quiet-fan-curve) | Fan held near 1230–1300 RPM instead of the firmware's PWM 127 | Low (watchdog hands control back to the firmware) | `install.sh --uninstall fan` |
| [3. GPU clock and voltage](#3-lower-gpu-clock-and-voltage) | GPU set to 1200 MHz at 825 mV | Medium (boot setting) | `install.sh --uninstall gpu`, remove one boot parameter |
| [4. Steam and MangoHud](#4-steam-and-mangohud) | Games, with an on-screen performance overlay | None | `apt remove` |
| [5. CPU idle states (advanced)](#5-cpu-idle-states-advanced) | Fixes the BIOS's broken C-state table | Medium (ACPI override at boot) | Remove one file, rebuild the initramfs |

Read [Safety](SAFETY.md) first, and check the PSU wiring and that air actually moves across the heatsink before powering the board on.

## 0. Before you change anything

**Back up the BIOS.** Steps 1, 3 and 5 don't touch the flash chip, but a backup costs one evening and is the only real recovery if anything ever does. The [BIOS backup record](../research/firmware/BIOS-BACKUP-2026-12-03.md) shows how to read the SPI flash with a Tigard and a SOIC-8 clip and check the dump.

**Make the boot menu visible.** Stock Ubuntu on this board boots straight through with a hidden menu, so a bad boot setting leaves nothing to pick. Show the menu for five seconds:

```sh
sudo cp /etc/default/grub /etc/default/grub.bak
sudo sed -i -e 's/^GRUB_TIMEOUT_STYLE=.*/GRUB_TIMEOUT_STYLE=menu/' \
            -e 's/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=5/' /etc/default/grub
sudo update-grub
```

Boot parameters in this guide go in `GRUB_CMDLINE_LINUX_DEFAULT`. Ubuntu's **Advanced options → (recovery mode)** entry leaves that line out, so it boots without them and is your fallback.

**Get the scripts** (on the board):

```sh
git clone https://github.com/zachshallbetter/bc250-platform
cd bc250-platform/tools/board-setup
```

## 1. Memory

The 16 GB of GDDR6 is one pool. The BIOS gives 8 GB of it to the GPU, which uses a fraction of that, and leaves the CPU short. The full analysis is in the [memory split record](../research/board/MEMORY-SPLIT-2026-11-30.md).

**Compressed swap and the kdump reservation** (no firmware involved):

```sh
sudo apt install -y systemd-zram-generator
printf '[zram0]\nzram-size = 8192\ncompression-algorithm = zstd\n' | sudo tee /etc/systemd/zram-generator.conf
sudo apt purge -y kdump-tools && sudo update-grub   # frees the ~512 MB crashkernel reservation
```

**Smaller GPU carve-out.** The BIOS menu doesn't offer this setting. [`fanoush/bc250_memcfg`](https://github.com/fanoush/bc250_memcfg) writes it to battery-backed CMOS, not the flash chip. From a checkout of that tool:

```sh
sudo ./bc250memcfg UMA_SIZE 4096   # then reboot
```

Measured after reboot: VRAM carve-out 8 → 4 GiB, system RAM 7.5 → 11.4 GiB. 4096 is the setting to start from. 3072 gives 12.4 GiB but can fill under heavy games; 2048 is reported not to boot. **Undo:** `bc250memcfg UMA_SIZE 8192`, or clear CMOS.

Leave `amdgpu.sg_display` alone. Turning it on brings back a full-system freeze on this chip ([drm/amd#3356](https://gitlab.freedesktop.org/drm/amd/-/issues/3356)).

## 2. A quiet fan curve

The stock `nct6683` driver can read the board's NCT6686D fan controller but not drive it. The installer builds the out-of-tree [`nct6687d`](https://github.com/Fred78290/nct6687d) driver through DKMS from a pinned commit, so it rebuilds itself for new kernels, then starts [`bc250-fancurve`](../tools/board-setup/bc250-fancurve):

```sh
sudo ./install.sh fan
```

The curve follows the hotter of the CPU (Tctl) and GPU (edge) sensors:

| Temperature | PWM | Fan |
| --- | --- | --- |
| up to 85 °C | 84 | about 1230 RPM |
| 88–95 °C | 91 | about 1300 RPM |
| 97 °C | 180 | |
| 99 °C and above | 255 | full speed |

On the measured board games hold the CPU at 57–62 °C and builds peak near 64 °C, so the fan stays at the bottom of the curve. Only sustained all-core stress reaches 93–94 °C.

The firmware takes the fan back if the script stops, crashes or is killed, if the driver's 10-second watchdog isn't refreshed, or if the module unloads. A failed sensor read or a stalled fan sets full speed. If the driver can't load, the script puts `nct6683` back and leaves the firmware in charge.

The RPM figures are for the fan on the measured board; a different fan gives different speeds at the same PWM. To log temperatures and fan speed, uncomment the `BC250_FANCURVE_LOG` line in `/etc/systemd/system/bc250-fancurve.service` and restart it. **Undo:** `sudo ./install.sh --uninstall fan`.

## 3. Lower GPU clock and voltage

A lower fixed GPU clock with a matching voltage cuts heat and fan noise, at some cost in performance. The measured board read 831 mV at 1500 MHz before the change, and ran 1200 MHz with VDDGFX reading 824 mV after it. The size of the performance cost hasn't been measured.

Linux only exposes this control (`pp_od_clk_voltage`) when the overdrive bit is set in `amdgpu.ppfeaturemask`. The kernel default is `0xfff7bfff`; adding the overdrive bit (`0x4000`) gives `0xfff7ffff`. With the boot menu from step 0 in place:

```sh
sudo sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT="/&amdgpu.ppfeaturemask=0xfff7ffff /' /etc/default/grub
sudo update-grub
sudo ./install.sh gpu
sudo reboot
```

After the reboot, `bc250-gpu-cap status` shows the live clock and voltage. Change them in `/etc/default/bc250-gpu-cap` and run `sudo systemctl restart bc250-gpu-cap`. The script accepts the kernel's range for clocks (1000–2000 MHz) and refuses voltages above 900 mV: it's for turning things down. Too little voltage for the clock shows up as GPU hangs, so raise the voltage or lower the clock if that happens.

On this chip a commit requests a fixed GFX clock and forces the GFX voltage (see `cyan_skillfish_ppt.c` in the kernel). Whether the setting survives suspend and resume hasn't been checked.

**Undo:** `sudo ./install.sh --uninstall gpu` returns the defaults at once. Then delete `amdgpu.ppfeaturemask=0xfff7ffff ` from `/etc/default/grub` and run `sudo update-grub`. If the board won't boot, choose the recovery mode entry.

## 4. Steam and MangoHud

```sh
sudo dpkg --add-architecture i386
sudo apt update
sudo apt install -y steam-installer mesa-vulkan-drivers:i386 mangohud
```

Mesa's RADV driver runs the GPU (`gfx1013`) for Vulkan games and Proton. To see frame rate, temperatures and clocks in a game, set its Steam launch options to `mangohud %command%`.

## 5. CPU idle states (advanced)

The BIOS ships a C-state table that names processors the DSDT doesn't declare. Linux logs ACPI errors at boot and runs the CPU with no idle driver, so it never enters its deeper sleep states. [ACPI-CSTATES](../research/board/ACPI-CSTATES.md) walks through repairing the firmware's own table with [`tools/acpi_fix_ssdt.py`](../tools/acpi_fix_ssdt.py), testing it at runtime first, then loading it from the initramfs. Only the runtime test has been done on the measured board; the boot-time load is untested there. Keep the recovery entry from step 0.

## What to be careful with

The [community toolkit audit](../research/firmware/COMMUNITY-TOOLKITS-2026-12-04.md) covers five popular BC-250 scripts: what each changes, what it downloads and runs as root, and what it leaves behind. Read it before running any of them alongside this guide. In particular, two fan controllers fighting over the same PWM channel won't end well, so remove one before installing another.

## Evidence and limits

- All of this comes from one board (BIOS P3.00, Ubuntu 26.04, kernel 7.0.0-44), 2026-11-30 to 2026-12-06. The memory changes were verified after reboots. The fan curve ran as a service. The 1200 MHz / 824 mV setting was applied and read back at runtime; applying it automatically at boot has not been confirmed. Steam and MangoHud were installed; no games were benchmarked.
- The scripts in `tools/board-setup` package what ran on that board. The fan curve logic is unchanged. The GPU script, installer and DKMS packaging are new in this form and have only been tested offline ([tests/test_board_setup.py](../tests/test_board_setup.py)); they have not yet been run on a board.
- No frame-rate or power figures are published yet.
- Other BIOS versions (P2.00, P5.00) and other distributions have not been tried. See [BIOS versions](../research/firmware/BIOS-VERSIONS.md) for how they differ.
