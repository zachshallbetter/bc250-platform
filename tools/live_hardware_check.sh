#!/usr/bin/env bash
# First hardware check for a BC-250 booted into a live Linux session (PLAT-001).
#
# Copy this script to a second USB stick, boot the board from the Ubuntu live USB with
# "Try Ubuntu", open a terminal and run:
#
#     bash /media/$USER/<stick>/live_hardware_check.sh
#
# It writes bc250-check-<date>-<time>/ (and a .tar.gz of it) next to itself, or into the
# directory given as its only argument. Read-only: it reads kernel-exported files and runs
# inventory commands, never installs packages, loads modules, writes to disks, touches
# firmware, MMIO or SMU registers, or changes clocks, fans or power limits. It skips serial
# numbers, MAC addresses and IP addresses. `sudo -n` is used only to read the kernel log and
# full PCI capabilities, and only when the live session allows it without a password.
# Missing tools are recorded as missing, not installed. Every command has a time limit.
set -u
export LC_ALL=C

here=$(cd "$(dirname "$0")" && pwd)
base=${1:-$here}
out="$base/bc250-check-$(date +%Y%m%d-%H%M%S)"
[ ! -e "$out" ] || { echo "$out exists" >&2; exit 2; }
mkdir -p "$out" || exit 2
summary="$out/SUMMARY.txt"

# limit SECONDS CMD... : the command under a time limit (plain when `timeout` is absent).
limit() {
    local seconds=$1; shift
    if command -v timeout >/dev/null 2>&1; then timeout "$seconds" "$@"; else "$@"; fi
}

# run NAME CMD... -> NAME.txt holding the command, its output and exit status.
run() {
    local name=$1; shift
    if ! command -v "$1" >/dev/null 2>&1; then
        printf 'not available: %s\n' "$1" > "$out/$name.txt"
        return 0
    fi
    { printf '$ %s\n' "$*"; limit 30 "$@" 2>&1; printf '[exit %s]\n' "$?"; } > "$out/$name.txt"
}

# privileged NAME CMD... -> like run, through `sudo -n` when that works without a password.
privileged() {
    local name=$1; shift
    if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
        run "$name" sudo -n "$@"
    else
        run "$name" "$@"
    fi
}

# readfiles NAME FILE... -> NAME.txt with each readable file's path and contents.
readfiles() {
    local name=$1 f; shift
    for f in "$@"; do
        [ -r "$f" ] && [ -f "$f" ] || continue
        printf '== %s\n' "$f"
        limit 5 cat "$f" 2>&1
    done > "$out/$name.txt"
}

# System and firmware identity (no serial-number or UUID files).
run os cat /etc/os-release
run kernel uname -srvmo
readfiles cmdline /proc/cmdline
readfiles dmi /sys/class/dmi/id/{bios_vendor,bios_version,bios_date,bios_release,board_vendor,board_name,board_version,sys_vendor,product_name,product_version}
run cpu lscpu
readfiles memory /proc/meminfo
run storage lsblk -o NAME,MODEL,SIZE,TYPE,FSTYPE,RM,RO,MOUNTPOINTS
run usb lsusb
# Interface names and state only; addresses are left out.
if command -v ip >/dev/null 2>&1; then
    ip -br link 2>&1 | awk '{print $1, $2}' > "$out/network.txt"
else
    echo "not available: ip" > "$out/network.txt"
fi

# PCI and driver binding.
run pci lspci -nnk
privileged pci-gpu-verbose lspci -vvv -nn -d 1002:13fe
run modules lsmod

# Kernel log: the full log, then the GPU, firmware and Super I/O lines.
privileged dmesg dmesg
# The kernel log and PCI capabilities can carry USB serial numbers, PCIe device serials and MAC addresses.
for f in "$out/dmesg.txt" "$out/pci-gpu-verbose.txt"; do
    sed -E -e 's/(SerialNumber:|[Ss]erial [Nn]umber:?) .*/\1 [redacted]/' \
           -e 's/([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}/[mac redacted]/g' "$f" > "$f.tmp" && mv "$f.tmp" "$f"
done
grep -i -E 'amdgpu|drm|firmware|cyan|smu|psp|gfx|vcn|nct|it87|hwmon|thermal' "$out/dmesg.txt" \
    > "$out/dmesg-gpu-firmware.txt" 2>/dev/null || true

# GPU state exported by amdgpu (read-only sysfs).
gpu_files=()
for dev in /sys/bus/pci/devices/*; do
    [ "$(cat "$dev/vendor" 2>/dev/null)" = 0x1002 ] && [ "$(cat "$dev/device" 2>/dev/null)" = 0x13fe ] || continue
    for attr in vendor device subsystem_vendor subsystem_device revision class resource current_link_speed \
                current_link_width power_state pp_dpm_sclk pp_dpm_mclk pp_dpm_socclk pp_dpm_fclk \
                power_dpm_force_performance_level gpu_busy_percent mem_info_vram_total mem_info_vram_used \
                mem_info_gtt_total mem_info_gtt_used mem_info_vis_vram_total vbios_version; do
        gpu_files+=("$dev/$attr")
    done
    if [ -L "$dev/driver" ]; then basename "$(readlink "$dev/driver")"; else echo none; fi > "$out/gpu-driver.txt"
done
readfiles gpu-sysfs ${gpu_files[@]+"${gpu_files[@]}"}
run drm-nodes ls -l /dev/dri

# Sensors: lm-sensors if installed, and the raw hwmon files either way.
run sensors sensors
hwmon_files=()
for h in /sys/class/hwmon/hwmon*; do
    hwmon_files+=("$h/name")
    for f in "$h"/temp*_input "$h"/temp*_label "$h"/fan*_input "$h"/fan*_label "$h"/in*_input "$h"/in*_label \
             "$h"/power*_average "$h"/power*_input "$h"/freq*_input; do
        [ -e "$f" ] && hwmon_files+=("$f")
    done
done
readfiles hwmon ${hwmon_files[@]+"${hwmon_files[@]}"}

# Graphics stack: the packages installed and what the APIs report, when the tools exist.
run mesa-packages dpkg-query -W -f '${Package} ${Version}\n' 'libgl1-mesa-dri' 'mesa-vulkan-drivers' \
    'libdrm-amdgpu1' 'linux-firmware'
run vulkan-icds ls -l /usr/share/vulkan/icd.d
run firmware-files ls -l /lib/firmware/amdgpu
run vulkaninfo vulkaninfo --summary
run glxinfo glxinfo -B
run session-type printenv XDG_SESSION_TYPE

# Optional: the VIRT-022 capture bundle, when board_capture_collect.sh sits next to this script.
if [ -f "$here/board_capture_collect.sh" ]; then
    sh "$here/board_capture_collect.sh" "$out/board-capture" > "$out/board-capture.log" 2>&1
fi

# Summary of the questions the first check answers.
{
    echo "BC-250 live hardware check $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "kernel: $(uname -r)"
    echo "os: $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown}")"
    echo "bios: $(cat /sys/class/dmi/id/bios_version 2>/dev/null || echo unknown) ($(cat /sys/class/dmi/id/bios_date 2>/dev/null || echo unknown date))"
    echo "gpu: $(grep -c . <(lspci -nn -d 1002:13fe 2>/dev/null)) function(s) 1002:13fe; driver: $(cat "$out/gpu-driver.txt" 2>/dev/null || echo "no GPU function found")"
    echo "drm nodes: $(ls /dev/dri 2>/dev/null | tr '\n' ' ')"
    echo "amdgpu firmware errors: $(grep -c -i -E 'amdgpu.*(fail|error|timeout)|firmware.*(fail|not found)' "$out/dmesg.txt" 2>/dev/null)"
    echo "vram/gtt bytes: $(cat /sys/class/drm/card*/device/mem_info_vram_total 2>/dev/null | head -1) / $(cat /sys/class/drm/card*/device/mem_info_gtt_total 2>/dev/null | head -1)"
    echo "hwmon chips: $(cat /sys/class/hwmon/hwmon*/name 2>/dev/null | tr '\n' ' ')"
    echo "fan readings: $(ls /sys/class/hwmon/hwmon*/fan*_input 2>/dev/null | wc -l | tr -d ' ')"
    echo "memory: $(awk '/MemTotal/ {print $2, $3}' /proc/meminfo)"
    echo "cpu: $(awk -F': ' '/model name/ {print $2; exit}' /proc/cpuinfo) x $(grep -c ^processor /proc/cpuinfo)"
    echo "vulkan: $(grep -m1 -E 'deviceName' "$out/vulkaninfo.txt" 2>/dev/null | sed 's/^ *//' || true)"
    echo "opengl: $(grep -m1 -E 'OpenGL renderer' "$out/glxinfo.txt" 2>/dev/null || true)"
} > "$summary"

(cd "$out" && find . -type f ! -path ./MANIFEST.sha256 | sort | while read -r f; do
    if command -v sha256sum >/dev/null 2>&1; then sha256sum "$f"; else shasum -a 256 "$f"; fi
done > MANIFEST.sha256)
tar -czf "$out.tar.gz" -C "$base" "$(basename "$out")" 2>/dev/null && sync
cat "$summary"
echo
echo "saved: $out and $out.tar.gz"
