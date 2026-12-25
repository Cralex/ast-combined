#!/bin/bash
# verify.sh [BUILD] : full regression of a merged build: week 4 lockstep, then room and exit
# sweeps of weeks 3, 1 and 2, each against the original week.
#   BUILD    the merged image without extension (default build/ast-combined), built with --sweep. Week 3 is
#            swept on BUILD.sfc, weeks 1, 2 and 4 on BUILD_bootN.sfc; each image's own
#            .sweep sidecar (written by build_merged.py) gives its hook addresses.
# Inputs, from the environment:
#   ORIGS    folder with the original weeks prepared for the sweeps:
#            zt_o1k_f.smc zt_o2k_f.smc zt_o3k_f.smc zt_orig4k_f.smc
#   SAVES    folder with the sweep saves user1.srm user2.srm user3.srm
#   WORK     scratch folder for copies and results
# A week whose preflight or early check fails prints "ABORTED: ..." and the run goes on with
# the next week; the exit status is 1 if any week failed.
T=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$T/../.." && pwd)
B=${1:-$ROOT/build/ast-combined}
: "${ORIGS:?set ORIGS}" "${SAVES:?set SAVES}" "${WORK:?set WORK}"
M="/Applications/Mesen.app/Contents/MacOS/Mesen"; SV="$HOME/Library/Application Support/Mesen2/Saves"
for f in "$B.sfc" "$B.sfc.sweep" "${B}_boot1.sfc" "${B}_boot2.sfc" "${B}_boot4.sfc"; do
  [ -f "$f" ] || { echo "missing $f"; exit 1; }
done
mkdir -p "$WORK"; RC=0
week() {  # TAG ORIGINAL IMAGE WEEK SAVE
  bash "$T/verifyweek.sh" "$1" "$2" "$3" "$3.sweep" "$4" "$5" "$WORK" 2>&1 | tail -14
  [ "${PIPESTATUS[0]}" = 0 ] || RC=1
}
echo "==== week 2"; week w2 "$ORIGS/zt_o2k_f.smc" "${B}_boot2.sfc" 2 "$SAVES/user2.srm"
J=$WORK/lock; rm -rf "$J"; mkdir -p "$J"
cp "$ORIGS/zt_orig4k_f.smc" "$J/zt_lk_o.smc"; cp "${B}_boot4.sfc" "$J/zt_lk_m.sfc"
for R in "$J/zt_lk_o.smc" "$J/zt_lk_m.sfc"; do "$M" --testRunner --timeout=580 "$T/lockstep.lua" "$R" >/dev/null 2>&1 & done; wait
cp "$SV/zt_lk_o.srm" "$J/lock_o.srm"; cp "$SV/zt_lk_m.srm" "$J/lock_m.srm"; rm -f "$SV/zt_lk_o.srm" "$SV/zt_lk_m.srm" "$J"/zt_lk_*
echo "==== week 4 lockstep"; python3 "$T/compare.py" "$J/lock_o.srm" "$J/lock_m.srm"
echo "==== week 3"; week w3 "$ORIGS/zt_o3k_f.smc" "$B.sfc" 3 "$SAVES/user3.srm"
echo "==== week 1"; week w1 "$ORIGS/zt_o1k_f.smc" "${B}_boot1.sfc" 1 "$SAVES/user1.srm"
exit $RC
