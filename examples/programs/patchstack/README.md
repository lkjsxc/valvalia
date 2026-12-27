# Patch Stack

Run from the repository root with VALVALIA_COMPILER set to the valvalia executable.

    nice -n 19 ionice -c 3 python3 -B examples/programs/patchstack/check.py interpreter --through 2
    nice -n 19 ionice -c 3 python3 -B examples/programs/patchstack/check.py native --through 2

Give each invocation separate read-only source and private writable store
directory grants and input and out. Send one LF-terminated request on stdin.
Use init once, then list 0, show 0 a or export 0.
The archive starts with tree COUNT and has sorted PATH SIZE lines,
each followed immediately by SIZE raw bytes. List omits those bytes.

Commit with a header like "commit main 0 example" followed by LF and one
or more edits. Each edit header ends with LF. The following fields give
decimal lengths of the raw payloads in order.

    create PATH NEW
    remove PATH OLD
    rename PATH DEST OLD
    splice PATH OFFSET OLD NEW

Use tip main to read the current revision. Offsets refer to the original
tree. A remove or rename claims the complete original file. A splice
claims the exact old range. Names may participate in one operation or a
series of disjoint splices at distinct offsets.
