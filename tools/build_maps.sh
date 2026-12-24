#!/bin/bash
# Builds maps into build/maps/<name>/. Without names, all of them.
#
#   tools/build_maps.sh [map ...] [--draft] [--reference [camera ...]] [--force]
#
# --draft      quarter-resolution, noisier light, for trying things out
# --reference  also path-traces the map's cameras into build/reference/<name>/
# --force      builds even if nothing changed
#
# maps/<name>/route.replay, the bot's run, and info.json, the text for the menu, are copied next to the
# map if there are any.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
blender=${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}
names=() options=() force=
in_reference=
for argument in "$@"; do
    case $argument in
        --force) force=1 in_reference= ;;
        --reference) options+=("$argument") in_reference=1 ;;
        --draft) options+=("$argument") in_reference= ;;
        --*) echo "unknown option $argument" >&2; exit 1 ;;
        *) if [[ $in_reference ]]; then options+=("$argument"); else names+=("$argument"); fi ;;
    esac
done
if [[ ${#names[@]} -eq 0 ]]; then
    for folder in "$root"/maps/*/; do names+=("$(basename "$folder")"); done
fi

copy_extras() {
    for extra in route.replay info.json; do
        if [[ -f $source/$extra ]]; then cp "$source/$extra" "$out/"; else rm -f "$out/$extra"; fi
    done
}

for name in "${names[@]}"; do
    source=$root/maps/$name out=$root/build/maps/$name
    if [[ ! -d $source ]]; then echo "no map $source" >&2; exit 1; fi
    # Everything that can change the result.
    state=$( (cat "$root"/tools/mapkit/*.py "$root/tools/mapkit/assets.json"
              find "$source" -type f -not -name '*.pyc' -not -name route.replay -not -name info.json -print0 | sort -z | xargs -0 cat
              echo "${options[*]-}") | shasum -a 256 | cut -c1-32)
    if [[ -z $force && -f $out/map.bmap && $(cat "$out/build.json" 2>/dev/null) == "\"$state\"" ]]; then
        copy_extras
        echo "$name is up to date"
        continue
    fi
    if [[ -f $source/map.py ]]; then
        "$blender" -b --factory-startup --python-exit-code 2 --python "$root/tools/mapkit/build.py" \
            -- "$name" ${options[@]+"${options[@]}"} \
            | grep --line-buffered -v -E '^(Info: Baking|Blender |[0-9:.]+ +(render|bake) |Fra:|$)'
    else
        python3 "$source/make.py" "$out"
    fi
    copy_extras
    echo "\"$state\"" > "$out/build.json"
done
