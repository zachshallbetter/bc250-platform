#!/bin/bash
# Install or remove the BC-250 board services (Ubuntu/Debian, run as root on the board).
#
#   sudo ./install.sh fan            fan curve: nct6687 driver (DKMS, pinned) + bc250-fancurve
#   sudo ./install.sh gpu            GPU clock and voltage setting: bc250-gpu-cap
#   sudo ./install.sh --uninstall fan|gpu
#
# Every file it installs is root-owned, and nothing is fetched except the pinned driver
# commit below. --uninstall stops the service, removes what install added and hands fan
# control back to the firmware's own driver (nct6683).
set -euo pipefail

NCT_REPO=https://github.com/Fred78290/nct6687d
NCT_COMMIT=3e4861052c5d7931e66b6cb6a6484e733ff8a419   # 2026-11-15, merge of PR #236
NCT_SRC=/usr/src/nct6687d-1
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

die() { echo "install.sh: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run as root (sudo ./install.sh ...)"
command -v systemctl >/dev/null || die "systemd is required"

board_check() {
  local name
  name=$(cat /sys/class/dmi/id/board_name 2>/dev/null || true)
  grep -qs '0x13fe' /sys/class/drm/card*/device/device ||
    die "no AMD 1002:13fe GPU found; this is not a BC-250 (board_name: ${name:-unknown})"
}

install_fan() {
  apt-get install -y dkms build-essential git "linux-headers-$(uname -r)"
  local tmp
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' RETURN
  git -C "$tmp" init -q
  git -C "$tmp" fetch -q --depth 1 "$NCT_REPO" "$NCT_COMMIT"
  git -C "$tmp" checkout -q FETCH_HEAD
  [ "$(git -C "$tmp" rev-parse HEAD)" = "$NCT_COMMIT" ] || die "nct6687d checkout is not $NCT_COMMIT"

  if dkms status nct6687d/1 2>/dev/null | grep -q .; then dkms remove nct6687d/1 --all; fi
  rm -rf "$NCT_SRC"
  install -d -o root -g root -m 0755 "$NCT_SRC"
  install -o root -g root -m 0644 "$tmp"/{dkms.conf,Kbuild,Makefile,nct6687.c,LICENSE} "$NCT_SRC"/
  dkms add nct6687d/1
  dkms install nct6687d/1   # builds now and again for each new kernel (AUTOINSTALL=yes)

  install -o root -g root -m 0755 "$HERE/bc250-fancurve" /usr/local/sbin/bc250-fancurve
  install -o root -g root -m 0644 "$HERE/bc250-fancurve.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable --now bc250-fancurve.service
  sleep 5
  systemctl --no-pager --lines 5 status bc250-fancurve.service || true
}

uninstall_fan() {
  systemctl disable --now bc250-fancurve.service 2>/dev/null || true   # its exit trap restores firmware control
  rm -f /usr/local/sbin/bc250-fancurve /etc/systemd/system/bc250-fancurve.service
  systemctl daemon-reload
  if grep -q '^nct6687 ' /proc/modules; then rmmod nct6687 || true; fi
  if dkms status nct6687d/1 2>/dev/null | grep -q .; then dkms remove nct6687d/1 --all; fi
  rm -rf "$NCT_SRC"
  modprobe nct6683 || true
  echo "fan curve removed; firmware controls the fan"
}

install_gpu() {
  install -o root -g root -m 0755 "$HERE/bc250-gpu-cap" /usr/local/sbin/bc250-gpu-cap
  [ -e /etc/default/bc250-gpu-cap ] ||
    install -o root -g root -m 0644 "$HERE/bc250-gpu-cap.default" /etc/default/bc250-gpu-cap
  install -o root -g root -m 0644 "$HERE/bc250-gpu-cap.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable bc250-gpu-cap.service
  if ! grep -qs . /sys/class/drm/card*/device/pp_od_clk_voltage; then
    echo "Installed, but overdrive is off in this boot. Add the amdgpu.ppfeaturemask"
    echo "setting from docs/OWNER-SETUP.md, reboot, then check: bc250-gpu-cap status"
    return 0
  fi
  systemctl restart bc250-gpu-cap.service
  /usr/local/sbin/bc250-gpu-cap status
}

uninstall_gpu() {
  systemctl disable --now bc250-gpu-cap.service 2>/dev/null || true   # ExecStop restores defaults
  rm -f /usr/local/sbin/bc250-gpu-cap /etc/systemd/system/bc250-gpu-cap.service /etc/default/bc250-gpu-cap
  systemctl daemon-reload
  echo "GPU setting removed. The amdgpu.ppfeaturemask boot setting, if you added it, stays until you remove it."
}

mode=install
if [ "${1:-}" = "--uninstall" ]; then mode=uninstall; shift; fi
case "${1:-}" in
  fan|gpu) ;;
  *) echo "usage: sudo $0 [--uninstall] fan|gpu" >&2; exit 2 ;;
esac
[ "$mode" = install ] && board_check
"${mode}_$1"
