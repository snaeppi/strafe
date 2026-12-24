#!/bin/sh
# Packs the finished maps and the importer of community maps into the app, draws missing thumbnails and signs the result.
#
#     package.sh <Name.app> <built maps folder> <name> <folder for encoded textures> <tools>
#
# A finished map has a recorded run, route.replay. Until there is one, all maps are taken, so that
# the game can be tried during development.
set -eu
app=$1 source=$2 name=$3 cache=$4 tools=$5
target="$app/Contents/Resources/maps"
mkdir -p "$target"
finished=$(find "$source" -mindepth 2 -maxdepth 2 -name route.replay | head -1)

wanted() { [ -f "$source/$1/map.bmap" ] && { [ -z "$finished" ] || [ -f "$source/$1/route.replay" ]; }; }

for map in "$target"/*/; do
    map=$(basename "$map")
    [ "$map" = textures ] || wanted "$map" || rm -rf "${target:?}/$map"
done

for map in "$source"/*/; do
    map=$(basename "$map")
    wanted "$map" || continue
    # Fills maps/<map> and maps/textures. The drawn thumbnail stays unless the map brings its own.
    "$app/Contents/MacOS/$name" --pack "$source/$map" "$target/$map" "$cache"
    [ -f "$source/$map/thumbnail.png" ] || [ "$target/$map/thumbnail.png" -nt "$target/$map/map.bmap" ] ||
        "$app/Contents/MacOS/$name" --thumbnail "$target/$map/thumbnail.png" --map "$target/$map/map.bmap" || echo "No thumbnail for $map"
done

importer="$app/Contents/Resources/importer"
rm -rf "$importer"
mkdir -p "$importer/mapimport" "$importer/mapkit"
cp "$tools"/mapimport/*.py "$importer/mapimport"
rm "$importer/mapimport/test_import.py"
cp "$tools"/mapkit/*.py "$tools"/mapkit/*.json "$importer/mapkit"

licences="$app/Contents/Resources/Licences"
mkdir -p "$licences"
cp "$tools/../THIRD_PARTY.md" "$licences"
cp "$tools/../render/third_party/astcenc/LICENSE.txt" "$licences/astcenc.txt"

# Debug symbols stay outside the app. They also list the builder's folders.
if [ -d "$app/Contents/MacOS/$name.dSYM" ]; then
    rm -rf "$app.dSYM"
    mv "$app/Contents/MacOS/$name.dSYM" "$app.dSYM"
fi
strip -S "$app/Contents/MacOS/$name"
codesign --force --sign - --options runtime "$app"
touch "$app"  # or macOS keeps what it remembers of an older Info.plist
