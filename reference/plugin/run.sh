#!/bin/sh
# Usage: [SERVER=folder] run.sh <map> <jobs file> <output folder>
# Runs the CS:S server without any network in a container and collects the probe's CSVs.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
server=$(cd "${SERVER:-$here/../server}" && pwd)
map=$1 jobs=$2 out=$3
probe=$server/css/cstrike/addons/sourcemod/data/probe
rm -rf "$probe"; mkdir -p "$probe/out" "$out"
cp "$here/probe.cfg" "$server/css/cstrike/cfg/server.cfg"
cp "$here/probe.sp" "$server/css/cstrike/addons/sourcemod/scripting/probe.sp"
cp "$here/probe.games.txt" "$server/css/cstrike/addons/sourcemod/gamedata/probe.games.txt"
run_server() {
    docker rm -f bhop-srcds >/dev/null 2>&1 || true
    docker run -t --rm --name bhop-srcds --network none --platform linux/386 -e HOME=/tmp -e CPU_MHZ=2500 \
      -v "$server":/srv -w /srv/css bhop-ref-srcds32 sh -c '
        s=cstrike/addons/sourcemod
        chmod +x $s/scripting/spcomp
        $s/scripting/spcomp $s/scripting/probe.sp -i$s/scripting/include -o$s/plugins/probe.smx || exit 1
        export LD_LIBRARY_PATH=bin:.
        ./srcds_linux -game cstrike -console -norestart -insecure -nohltv -nobreakpad \
          -maxplayers 8 +sv_lan 1 +map '"$map"' </dev/null' > "$out/server.log" 2>&1 || echo "server exit $?"
}
# On a map without a bot navigation mesh the server builds one and restarts the map, which would disturb
# the jobs. Let that happen in a run without jobs.
if [ ! -f "$server/css/cstrike/maps/$map.nav" ]; then
    : > "$probe/jobs.txt"
    run_server
fi
cp "$jobs" "$probe/jobs.txt"
run_server
cp "$probe"/out/*.csv "$probe"/cvars.txt "$out/" 2>/dev/null || true
if grep -a -m3 "Exception reported" "$out/server.log"; then exit 1; fi
grep -a PROBE "$out/server.log" || tail -30 "$out/server.log"
