# Patch Stack

Run from the repository root with VALVALIA_COMPILER set to the valvalia executable.

    nice -n 19 ionice -c 3 python3 -B examples/programs/patchstack/check.py interpreter --through 1
    nice -n 19 ionice -c 3 python3 -B examples/programs/patchstack/check.py native --through 1

Give each invocation separate read-only source and private writable store
directory grants and input and out. Send one LF-terminated request on stdin.
Use init once, then list 0, show 0 a or export 0.
The archive starts with tree COUNT and has sorted PATH SIZE lines,
each followed immediately by SIZE raw bytes. List omits those bytes.
