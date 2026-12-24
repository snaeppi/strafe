"""Downloads with the curl of macOS. Unlike the Python in Blender it knows the system's certificates and proxies."""

import re
import subprocess
import time

PROTOCOLS = "=https"
TRIES = 3


class Unreachable(Exception):
    """Says why. `status` is the server's answer, such as 404, or None if there was none."""

    def __init__(self, reason):
        super().__init__(reason)
        found = re.search(r"returned error: (\d+)", reason)
        self.status = int(found[1]) if found else None


def get(url, target=None):
    """The answer as bytes, or nothing if it goes to the file `target`."""
    # Not --retry: with it, curl 8.14.1 in macOS 26 calls a 404 a success.
    command = ["/usr/bin/curl", "--silent", "--show-error", "--fail", "--location", "--proto", PROTOCOLS, "--proto-redir", PROTOCOLS, "--connect-timeout", "20",
               "--speed-limit", "1000", "--speed-time", "30", "--user-agent", "map-import", "--output", str(target or "-"), "--", url]
    for attempt in range(1, TRIES + 1):
        done = subprocess.run(command, capture_output=True)
        if not done.returncode:
            return done.stdout
        problem = Unreachable(done.stderr.decode(errors="replace").strip().removeprefix("curl: "))
        if attempt == TRIES or (problem.status and problem.status < 500):
            raise problem
        time.sleep(attempt)
