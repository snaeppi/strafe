#!/bin/bash
# Final measurements with the finished app, full screen on the real display.
#
#     app/tools/measure.sh fps              every finished map once, frame times and missed frames
#     app/tools/measure.sh soak [minutes]   plays all maps and visits the menus, default 60 minutes
#
# Takes build/release/app/Strafe.app, or the app in $APP, and the maps inside it, or those in $MAPS.
# Results go to build/measure/<time>/. Do not touch the Mac meanwhile: losing the focus ends the run.
#
# In a dim room macOS adjusts the brightness of the display up to five times a second. Every step costs
# any full-screen app one refresh, so the steps during a run are counted beside its missed frames.
set -u
root=$(cd "$(dirname "$0")/../.." && pwd)
app=${APP:-$root/build/release/app/Strafe.app}
maps=${MAPS:-$app/Contents/Resources/maps}
out=$root/build/measure/$(date +%Y%m%d-%H%M%S)

conditions() {
    sysctl -n vm.loadavg | awk '{printf "one-minute load %s", $2}'
    local heavy
    heavy=$(ps -Ao %cpu,comm -r | awk 'NR > 1 && $1 > 25 {n = split($2, p, "/"); printf " %s(%d%%)", p[n], $1}')
    echo ", busy programs:${heavy:- none}"
}
brightness_steps() {
    /usr/bin/log show --start "$1" --info --style compact \
        --predicate 'process == "WindowServer" AND eventMessage CONTAINS "commitBrightness"' 2> /dev/null | grep -c commitBrightness
}
play() {
    rm -f "$out/log.txt" "$out/errors.txt"
    open -n -W "$app" --stdout "$out/log.txt" --stderr "$out/errors.txt" --args --maps "$maps" --data "$out/data" "$@"
}

case ${1:-} in fps | soak) ;; *) sed -n '2,11s/^# \{0,1\}//p' "$0"; exit 2 ;; esac
[ -d "$app" ] || { echo "There is no app at $app. Build it first."; exit 1; }
mkdir -p "$out"
echo "Before: $(conditions)" | tee "$out/conditions.txt"

case ${1:-} in
fps)
    for replay in "$maps"/*/route.replay; do
        [ -f "$replay" ] || { echo "No map in $maps has a route.replay."; exit 1; }
        map=$(basename "$(dirname "$replay")")
        since=$(date "+%Y-%m-%d %H:%M:%S")
        play --benchmark "$replay" --map "$map" --out "$out/$map.json"
        echo "$map: $(cat "$out/log.txt" "$out/errors.txt")  brightness steps $(brightness_steps "$since"), $(conditions)" | tee -a "$out/summary.txt"
    done ;;
soak)
    since=$(date "+%Y-%m-%d %H:%M:%S")
    play --soak "${2:-60}" --out "$out/soak.json"
    cat "$out/log.txt" "$out/errors.txt"
    echo "Brightness steps: $(brightness_steps "$since")" | tee -a "$out/conditions.txt" ;;
esac

echo "After: $(conditions)" | tee -a "$out/conditions.txt"
echo "Details: $out"
