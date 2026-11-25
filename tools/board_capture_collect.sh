#!/bin/sh
# Read-only capture for the VIRT-013 Robin enumeration scenario (VIRT-022).
#
# Runs as an unprivileged user in the reference guest on a commissioned board:
#
#     sh board_capture_collect.sh OUTDIR
#
# It reads only attribute files the kernel already exports: for each PCI function its
# vendor and device, and for each 1002:13fe function also subsystem, revision, class,
# resource and the driver link; then /proc/cmdline, the kernel release, whether
# /sys/module/amdgpu exists and the /dev/dri node names. It never opens config space,
# resourceN, debugfs, DMI or any device node, and writes only inside OUTDIR, which must
# not exist. MANIFEST.sha256 lists every file it wrote. BC250_CAPTURE_ROOT prefixes every
# path read; tests point it at a synthetic tree.
set -eu
COLLECTOR_VERSION=1
ROOT="${BC250_CAPTURE_ROOT:-}"
[ $# -eq 1 ] || { echo "usage: $0 OUTDIR" >&2; exit 2; }
OUT=$1
[ ! -e "$OUT" ] || { echo "$OUT exists; captures are never overwritten" >&2; exit 2; }
umask 022
mkdir -p "$OUT"

# copy /path/in/root -> OUT/path; an unreadable or absent file is left out, never invented.
copy() {
    [ -f "$ROOT$1" ] && [ -r "$ROOT$1" ] || return 0
    mkdir -p "$OUT$(dirname "$1")"
    cat "$ROOT$1" > "$OUT$1"
}

printf 'bc250-board-capture %s\nscenario robin-pci-enumeration-driver-gated\n' "$COLLECTOR_VERSION" > "$OUT/collector.txt"
copy /proc/cmdline
copy /proc/sys/kernel/osrelease

mkdir -p "$OUT/state"
: > "$OUT/state/pci_functions"
for dev in "$ROOT"/sys/bus/pci/devices/*; do
    [ -d "$dev" ] || continue
    bdf=${dev##*/}
    vendor=$(cat "$dev/vendor" 2>/dev/null || echo unknown)
    device=$(cat "$dev/device" 2>/dev/null || echo unknown)
    printf '%s %s %s\n' "$bdf" "$vendor" "$device" >> "$OUT/state/pci_functions"
    [ "$vendor" = 0x1002 ] && [ "$device" = 0x13fe ] || continue
    for attr in vendor device subsystem_vendor subsystem_device revision class resource; do
        copy "/sys/bus/pci/devices/$bdf/$attr"
    done
    mkdir -p "$OUT/sys/bus/pci/devices/$bdf"
    if [ -L "$dev/driver" ]; then
        link=$(readlink "$dev/driver")
        printf '%s\n' "${link##*/}" > "$OUT/sys/bus/pci/devices/$bdf/driver.name"
    else
        printf 'none\n' > "$OUT/sys/bus/pci/devices/$bdf/driver.name"
    fi
done

if [ -d "$ROOT/sys/module/amdgpu" ]; then echo present; else echo absent; fi > "$OUT/state/amdgpu_module"
: > "$OUT/state/dri_nodes"
if [ -d "$ROOT/dev/dri" ]; then
    for node in "$ROOT"/dev/dri/*; do
        name=${node##*/}
        case $name in card[0-9]*|renderD[0-9]*) printf '%s\n' "$name" >> "$OUT/state/dri_nodes" ;; esac
    done
fi

if command -v sha256sum >/dev/null 2>&1; then digest() { sha256sum "$@"; }; else digest() { shasum -a 256 "$@"; }; fi
(cd "$OUT" && find . -type f ! -name MANIFEST.sha256 | LC_ALL=C sort | while read -r f; do digest "$f"; done > MANIFEST.sha256)
echo "captured $(wc -l < "$OUT/MANIFEST.sha256" | tr -d ' ') files into $OUT"
