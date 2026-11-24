#!/bin/sh
# Decode the fixed one-die, one-record IPDS v2 fixture after the guest probe
# validates the outer record and IPDS envelope. Offsets are buffer-relative.
set -efu
export LC_ALL=C
buffer=$1
if [ "$1" = --read-bar ]; then
    buffer=/tmp/robin-discovery.bin
    /mnt/probe/robinprobe "$2" > "$buffer" || exit "$?"
fi

read_bytes() {
    od -An -v -tu1 -j "$1" -N "$2" "$buffer"
}

size=$(wc -c < "$buffer")
set -- $(read_bytes 10 8)
[ "$#" -eq 8 ] || exit 49
end=$(($1 + ($2 << 8)))
table=$(($3 + ($4 << 8)))
extent=$(($7 + ($8 << 8)))
[ "$table" -ge 60 ] && [ "$extent" -ge 80 ] &&
    [ "$((table + extent))" -eq "$end" ] && [ "$end" -le "$size" ] || exit 49

# One die, entry ID zero. Bound its header and fixed-size record before reading.
set -- $(read_bytes "$((table + 12))" 6)
[ "$#" -eq 6 ] && [ "$1 $2 $3 $4" = '1 0 0 0' ] || exit 49
die=$(($5 + ($6 << 8)))
[ "$die" -ge "$((table + 80))" ] && [ "$((die + 16))" -eq "$end" ] || exit 49

# Die header, fixed IP fields, and one 32-bit base address. Report only identity
# and version. The base address has no register semantics in this fixture.
set -- $(read_bytes "$die" 16)
[ "$#" -eq 16 ] && [ "$1 $2 $3 $4" = '0 0 1 0' ] && [ "$8" -eq 1 ] || exit 49
printf 'DISCOVERY_IP_RECORD %s %s %s %s %s\n' "$(($5 + ($6 << 8)))" "$7" "$9" "${10}" "${11}"
