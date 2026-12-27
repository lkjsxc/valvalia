"""Selected child. Run under forkpty or on the fixture host's supplied slave."""
import fcntl
import os
import signal
import sys
import termios

if os.getsid(0) != os.getpid():
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
assert os.tcgetpgrp(0) == os.getpgrp() == os.getpid()
with open(sys.argv[1], "x") as pid:
    print(os.getpid(), file=pid)
if len(sys.argv) > 2:
    os.execv(sys.argv[2], sys.argv[2:])


initial = termios.tcgetwinsize(0)


def changed(signum, frame):
    # abduco also sends SIGWINCH explicitly after TIOCSWINSZ.
    rows, cols = termios.tcgetwinsize(0)
    if (rows, cols) != initial:
        signal.signal(signal.SIGWINCH, signal.SIG_IGN)
        os.write(1, f"resized {rows}x{cols}\n".encode())


signal.signal(signal.SIGWINCH, changed)
print("Start", flush=True)
for line in sys.stdin:
    rows, cols = termios.tcgetwinsize(0)
    print(f"{line.strip()} {rows}x{cols}", flush=True)
    if line == "continue\n":
        sys.exit(37)
sys.exit(99)
