#!/bin/bash
# verifyweek.sh TAG ORIGINAL MERGED SWEEPFILE WEEK SAVE WORKDIR
# Room sweep (map hash) and exit sweep of one week, original vs merged, 4 emulators at a time.
# The dispatcher and room hook for WEEK come from SWEEPFILE (the builder's .sweep sidecar).
# Fails fast:
#   - preflight.py checks those addresses hold the right code before any emulator starts
#   - earlycheck.py compares each finished pair of chunks while the sweep runs, and stops
#     the run at the first clearly broken pair
# Results in WORKDIR/vN_TAG/; prints a summary, or "ABORTED: ..." and exits 1.
T=$(cd "$(dirname "$0")" && pwd)
TAG=$1; ORIG=$2; MERGED=$3; SWEEP=$4; WEEK=$5; SAVE=$6; WORK=$7
read -r DISP RH < <(awk -v w="$WEEK" '$1 == w { print $2, $3 }' "$SWEEP")
[ -n "$RH" ] || { echo "ABORTED: no week $WEEK in $SWEEP"; exit 1; }
python3 "$T/preflight.py" "$ORIG" "$MERGED" "$DISP" "$RH" || { echo "ABORTED: preflight (week $WEEK)"; exit 1; }
J=$WORK/vN_$TAG; rm -rf "$J"; mkdir -p "$J"
export T J ORIG MERGED DISP RH SAVE
job() {
  set -- $1
  if [ $2 = orig ]; then R=$J/zt_$1_o_$3.${ORIG##*.}; cp "$ORIG" "$R"; X=; else R=$J/zt_$1_m_$3.sfc; cp "$MERGED" "$R"; X="--dispatch $DISP --roomhook $RH"; fi
  case $1 in
    room) python3 "$T/sweep.py" "$R" "$SAVE" $X --map --rooms 0x12 --first $3 --last $4 --banks 1-0 > "$J/room_$2_$3.txt" 2>&1 ;;
    exit) python3 "$T/sweep.py" "$R" "$SAVE" $X --exit --wait 150 --first $3 --last $4 --banks 01-00 | grep -v "^#" > "$J/exit_$2_$3.txt" ;;
  esac
  rm -f "$R"
}
export -f job
# rooms first, original and merged of each chunk next to each other, so a pair finishes early
{
  for st in 0 0x48; do en=$([ $st = 0 ] && echo 0x47 || echo 0x8F); for w in orig merged; do echo "room $w $st $en"; done; done
  for st in 1 9 17 25 33 41 49 57 65 73 81 89; do en=$((st+7)); [ $en -gt 92 ] && en=92; for w in orig merged; do echo "exit $w $st $en"; done; done
} | xargs -P 4 -I{} bash -c 'job "{}"' &
XP=$!; disown $XP  # polled below; no job report when it is stopped
FAIL=
while kill -0 $XP 2>/dev/null; do
  sleep 15
  if ! MSG=$(python3 "$T/earlycheck.py" "$J" 2>&1); then FAIL=$MSG; break; fi
done
if [ -n "$FAIL" ]; then
  kill $XP 2>/dev/null
  pkill -f "$J/zt_" 2>/dev/null
  for i in $(seq 20); do pgrep -f "$J/zt_" >/dev/null || break; sleep 1; done
  pkill -9 -f "$J/zt_" 2>/dev/null
  rm -f "$J"/zt_*
  rm -f "$HOME/Library/Application Support/Mesen2/SaveStates/"zt_*.mss "$HOME/Library/Application Support/Mesen2/Saves/"zt_room_* "$HOME/Library/Application Support/Mesen2/Saves/"zt_exit_*
  echo "ABORTED: week $WEEK: $FAIL"
  exit 1
fi
FAIL=$(python3 "$T/earlycheck.py" "$J" 2>&1) || { echo "FAILED: week $WEEK: $FAIL"; }
cd "$J"; python3 - <<'PY'
import glob
def rows(pat):
    d={}
    for f in sorted(glob.glob(pat)):
        for l in open(f):
            p=l.split()
            if not p or l.startswith('#') or p[0] in ('R','no','usage:'): continue
            d[p[0]]=p[1:]
    return d
for kind in ('room','exit'):
    a=rows(f'{kind}_orig_*.txt'); b=rows(f'{kind}_merged_*.txt')
    same=[k for k in a if k in b and a[k]==b[k]]
    diff=[k for k in sorted(a) if k in b and a[k]!=b[k]]
    hung_o=[k for k in a if a[k] and a[k][0]=='FF']; hung_m=[k for k in b if b[k] and b[k][0]=='FF']
    print(f'{kind}: original {len(a)}, merged {len(b)}; identical {len(same)}; differ {len(diff)}; hung orig {len(hung_o)} merged {len(hung_m)}')
    for k in diff[:20]: print('   ', k, 'orig', a[k], 'merged', b[k])
PY
rm -f "$HOME/Library/Application Support/Mesen2/SaveStates/"zt_*.mss
[ -z "$FAIL" ]
