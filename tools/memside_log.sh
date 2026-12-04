#!/bin/sh
# Board-side memory, storage and thermal log for console runs (CONSOLE-014).
# Unprivileged. 10 s cadence, wall-clock timestamps, stops after 8 h.
# Columns: swap traffic, zram fill, available memory, swap used, VRAM/GTT used, temperatures,
# NVMe read MB/s (all reads: game files plus swap-in from the NVMe swapfile), and the game
# process's own storage reads (read_bytes from /proc/<pid>/io, which excludes page-cache hits
# and swap-in). nvme_read - game_read approximates swap-in from the NVMe tier.
# Usage: nohup sh tools/memside_log.sh [process-name] >/dev/null 2>&1 &
PROC=${1:-eboot-linux}
DISK=${MEMSIDE_DISK:-nvme0n1}
mkdir -p "$HOME/GTAVI-logs"
OUT="$HOME/GTAVI-logs/memside-$(date +%Y%m%d-%H%M%S).tsv"
printf 'time\tswapin_MBps\tswapout_MBps\tzram_orig_MB\tzram_compr_MB\tzram_ratio\tmemavail_MB\tswap_used_MB\tvram_MB\tgtt_MB\ttctl_C\tedge_C\tnvme_read_MBps\tgame_read_MBps\tgame_pid\n' > "$OUT"
vm() { awk -v k="$1" '$1==k{print $2}' /proc/vmstat; }
disk_sectors() { awk '{print $3}' "/sys/block/$DISK/stat" 2>/dev/null || echo 0; }
game_pid() { pgrep -x "$PROC" | head -n 1; }
game_bytes() { [ -n "$1" ] && awk '/^read_bytes:/{print $2}' "/proc/$1/io" 2>/dev/null || echo 0; }
pi=$(vm pswpin); po=$(vm pswpout); ds=$(disk_sectors)
gp=$(game_pid); gb=$(game_bytes "$gp")
end=$(( $(date +%s) + 28800 ))
while [ "$(date +%s)" -lt "$end" ]; do
  sleep 10
  ni=$(vm pswpin); no=$(vm pswpout)
  si=$(( (ni - pi) * 4 / 1024 / 10 )); so=$(( (no - po) * 4 / 1024 / 10 )); pi=$ni; po=$no
  # shellcheck disable=SC2046 # mm_stat fields are split on purpose
  set -- $(cat /sys/block/zram0/mm_stat 2>/dev/null)
  zo=$(( ${1:-0} / 1048576 )); zc=$(( ${2:-0} / 1048576 ))
  zr=$(awk -v o="$zo" -v c="$zc" 'BEGIN{printf "%.1f", (c > 0 ? o / c : 0)}')
  ma=$(awk '/^MemAvailable:/{print int($2 / 1024)}' /proc/meminfo)
  su=$(awk '/^SwapTotal:/{t=$2} /^SwapFree:/{f=$2} END{print int((t - f) / 1024)}' /proc/meminfo)
  v=$(( $(cat /sys/class/drm/card*/device/mem_info_vram_used | head -n 1) / 1048576 ))
  g=$(( $(cat /sys/class/drm/card*/device/mem_info_gtt_used | head -n 1) / 1048576 ))
  t=$(sensors 2>/dev/null | awk '/^Tctl:/{v=$2; gsub(/[^0-9.]/, "", v); print v; exit}')
  e=$(sensors 2>/dev/null | awk '/^edge:/{v=$2; gsub(/[^0-9.]/, "", v); print v; exit}')
  nds=$(disk_sectors); nr=$(( (nds - ds) * 512 / 1048576 / 10 )); ds=$nds
  np=$(game_pid)
  if [ -n "$np" ] && [ "$np" = "$gp" ]; then
    nb=$(game_bytes "$np"); gr=$(( (nb - gb) / 1048576 / 10 )); gb=$nb
  else
    gp=$np; gb=$(game_bytes "$np"); gr=0
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$(date +%Y-%m-%dT%H:%M:%S)" "$si" "$so" "$zo" "$zc" "$zr" "$ma" "$su" "$v" "$g" "$t" "$e" "$nr" "$gr" "${np:--}" >> "$OUT"
done
