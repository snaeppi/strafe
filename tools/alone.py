#!/usr/bin/env python3
"""Runs one heavy graphics job at a time, across all checkouts of this repository.

    tools/alone.py bake    <command...>   light bakes and other long GPU work, at low priority
    tools/alone.py measure <command...>   frame times, off screen or in the game: gives the Mac up to
                                          3 minutes to calm down, then runs and says how busy it was
    tools/alone.py screen  <command...>   anything else that opens the game
    tools/alone.py look    <command...>   opens the game to see whether something works, not how fast: needs
                                          nobody at the Mac, but runs beside other programs
    tools/alone.py light   <command...>   pictures, tests and other short GPU work: runs beside bakes and
                                          other light jobs, but never beside `measure` and `screen`

Waits for its turn, however long that takes, and never gives up. Start it once, in the background.
`screen` and `look` wait until nobody has touched the Mac for 5 minutes, unless the file .git/screen-lent exists.
`screen` also waits until other programs have left the CPU and the graphics chip alone for a minute. Returns the
command's own exit code, or 124 if it was stopped after 90 minutes. The turn ends with the command, even if it is killed. Inside a job, a second
call runs its command at once.
"""
import fcntl, os, re, subprocess, sys, time

if len(sys.argv) < 3 or sys.argv[1] not in ("bake", "measure", "screen", "look", "light"): sys.exit(__doc__)
mode, command = sys.argv[1], sys.argv[2:]

if os.environ.get("ALONE_JOB"): os.execvp(command[0], command)
os.environ["ALONE_JOB"] = mode

def say(text): print(text, file=sys.stderr, flush=True)
def load(): return os.getloadavg()[0]
def untouched():
    out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True).stdout
    return int(re.search(r'"HIDIdleTime" = (\d+)', out).group(1)) / 1e9

# The same folder for every worktree of this repository.
git = subprocess.run(["git", "-C", os.path.dirname(os.path.abspath(__file__)), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                     capture_output=True, text=True, check=True).stdout.strip()
def graphics():
    """How busy the graphics chip is, in percent."""
    out = subprocess.run(["ioreg", "-r", "-d", "1", "-c", "IOAccelerator"], capture_output=True, text=True).stdout
    return max(map(int, re.findall(r'"Device Utilization %"=(\d+)', out)), default=0)

busy_at = time.time()
def in_use():
    """Why a screen job has to wait, or None."""
    global busy_at
    if mode not in ("screen", "look"): return None
    if load() >= 4 or graphics() >= 50: busy_at = time.time()
    if not os.path.exists(os.path.join(git, "screen-lent")) and untouched() < 300: return "someone is using the Mac"
    return "other programs keep the Mac busy" if mode == "screen" and time.time() - busy_at < 60 else None

def take(name, how, why):
    """Waits for a lock, which is held until this program ends or closes the file."""
    file = open(os.path.join(git, name), "a+")
    try: fcntl.flock(file, how | fcntl.LOCK_NB)
    except BlockingIOError:
        say("waiting: " + why)
        fcntl.flock(file, how)
    return file

while True:
    said = None
    while why := in_use():
        if why != said: say("waiting: " + why)
        said = why
        time.sleep(3)
    turn = take("alone.lock", fcntl.LOCK_EX, "another job has the graphics chip") if mode != "light" else None
    if not in_use(): break  # it may have changed during the wait
    turn.close()
if mode != "bake":
    quiet = take("quiet.lock", fcntl.LOCK_SH if mode == "light" else fcntl.LOCK_EX,
                 "frame times are being measured" if mode == "light" else "light jobs have to end first")
if mode == "measure":
    calm = time.time() + 180
    while load() >= 4 and time.time() < calm: time.sleep(3)
    say("one-minute load %.1f%s" % (load(), ", so these times are provisional" if load() >= 4 else ""))
try: sys.exit(subprocess.run(["nice", "-n", "10", *command] if mode == "bake" else command, timeout=5400).returncode)
except subprocess.TimeoutExpired: say("stopped after 90 minutes"); sys.exit(124)
