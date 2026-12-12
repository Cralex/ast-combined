#!/bin/sh
# usage: shot.sh ROM FRAME OUT.png [INIT.srm]   (ROM's basename must not collide with a real save)
# With INIT.srm, each run starts from a copy of that save and Link stands still once in play.
# ROOM=n with WARP: load room n instead (ROOMHOOK=0x02D00A for a low-bank week).
# HALF=true samples every other pixel (one run, for builds that don't repeat exactly).
# HOLD=down with WARP: walk back out of the entrance (full overworld load).
# WARP=n in the environment enters dungeon entrance n once play starts; FRAME then counts from the warp.
ROM=$1; F=$2; OUT=$3; INIT=$4; KEEP=false; [ -n "$INIT" ] && KEEP=true; D=$(dirname "$0"); B=$(basename "$ROM"); B=${B%.*}
SAVE="$HOME/Library/Application Support/Mesen2/Saves/$B.srm"
: > "$OUT"; k=0
while :; do
  [ -n "$INIT" ] && cp "$INIT" "$SAVE"
  sed "s/__F__/$F/; s/__CHUNK__/$k/; s/__KEEP__/$KEEP/; s/__WARP__/${WARP:--1}/; s/__HALF__/${HALF:-false}/; s/__ROOM__/${ROOM:--1}/; s/__ROOMHOOK__/${ROOMHOOK:-0x82D00A}/; s/__HOLD__/${HOLD:-}/" "$D/shot.lua" > "$OUT.lua"
  /Applications/Mesen.app/Contents/MacOS/Mesen --testRunner --timeout=300 "$OUT.lua" "$ROM" > /dev/null 2>&1
  python3 - "$SAVE" "$OUT" <<'PY' || break
import sys
d = open(sys.argv[1], 'rb').read()
n = int.from_bytes(d[:4], 'little'); l = d[4] | d[5] << 8
with open(sys.argv[2], 'ab') as f: f.write(d[6:6 + l])
import os
sys.exit(0 if os.path.getsize(sys.argv[2]) < n else 1)
PY
  k=$((k+1))
done
rm -f "$OUT.lua"
# decode into a PNG (no imaging library needed)
python3 - "$OUT" <<'PY'
import sys, struct, zlib
d = open(sys.argv[1], 'rb').read()
w, h, np = d[0] | d[1] << 8, d[2] | d[3] << 8, d[4] or 256
pal = [d[5 + 3 * i:8 + 3 * i] for i in range(np)]
px, i = [], 5 + 3 * np
while i + 1 < len(d):
    px += [pal[d[i]]] * (d[i + 1] + 1); i += 2
rows = b''.join(b'\0' + b''.join(px[y * w:(y + 1) * w]) for y in range(h))
def chunk(t, b): return struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b))
png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) \
    + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b'')
open(sys.argv[1], 'wb').write(png)
PY
