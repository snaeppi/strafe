#!/bin/sh
# Downloads everything run.sh needs into a folder (default reference/server, git-ignored, about 2.5 GB):
# the CS:S dedicated server through SteamCMD's anonymous login, Metamod:Source and SourceMod.
# Then builds the test map and the 32-bit container image. Needs macOS, Python 3 and a running Docker.
#
# SteamCMD runs in a sandbox that cannot read or write the user's own Steam folder.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
server=${1:-$here/../server}
mkdir -p "$server/steamcmd" "$server/home" "$server/addons"
server=$(cd "$server" && pwd)

curl -fsSL https://steamcdn-a.akamaihd.net/client/installer/steamcmd_osx.tar.gz | tar xz -C "$server/steamcmd"
cat > "$server/steamcmd.sb" <<EOF
(version 1)
(allow default)
(deny file* (subpath "$HOME/Library/Application Support/Steam"))
(deny file-write* (subpath "$HOME"))
(allow file-write* (subpath "$server"))
EOF
# A fresh SteamCMD often fails its first install with "Missing configuration" and succeeds on the next.
install() {
    cd "$server/steamcmd" && HOME="$server/home" CFFIXED_USER_HOME="$server/home" sandbox-exec -f "$server/steamcmd.sb" \
        ./steamcmd.sh +@sSteamCmdForcePlatformType linux +force_install_dir "$server/css" +login anonymous \
        +app_update 232330 validate +quit
}
(install) || (install) || (install)

curl -fsSL https://mms.alliedmods.net/mmsdrop/1.12/mmsource-1.12.0-git1231-linux.tar.gz | tar xz -C "$server/addons"
curl -fsSL https://sm.alliedmods.net/smdrop/1.12/sourcemod-1.12.0-git7268-linux.tar.gz | tar xz -C "$server/addons"
cp -R "$server/addons/addons" "$server/addons/cfg" "$server/css/cstrike/"
# The 32-bit Steam client library crashes under QEMU. Without it the server starts offline, as wanted.
rm -f "$server/css/bin/steamclient.so"

python3 "$here/make_bsp.py" "$here/../geometry.txt" "$server/css/cstrike/maps/test_hardware.bsp" \
    "$server/css/cstrike/maps/bhop_probe.bsp"

docker build --platform linux/386 -t bhop-ref-srcds32 - <<EOF
FROM i386/debian:12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libstdc++6 zlib1g libbz2-1.0 \
    libncurses5 libtinfo5 libcurl4 && rm -rf /var/lib/apt/lists/*
EOF
