# Star Stack

Read one observation per line from stdin. Each reply ends with a line containing
a single dot. Run from the repository root with a valvalia compiler and its
adjacent library. The comparison uses Python 3 and rustc.

```sh
V="$VALVALIA_COMPILER"
"$V" run examples/programs/starstack/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < examples/programs/starstack/fixtures/row.txt
python3 -B examples/programs/starstack/check.py interpreter --through 1
python3 -B examples/programs/starstack/check.py native --through 1
rustc --edition=2021 examples/programs/starstack/reference.rs -o target/star-reference
target/star-reference < examples/programs/starstack/fixtures/row.txt
```

Use space-separated unsigned decimals. Begin with
`mode width height radius window tolerance frames x y slots reverse fault pause`.
Append exactly three dark grids and then the exposures. Each grid has
width × height bytes in row order. Frames and coordinates start at zero.
Mode 1 echoes the grids. Errors name the zero-based word or the whole line.

Dimensions, window and exposure count are 1–64. Radius is 0–8 with a nonempty
interior. Tolerance is 0–255. The query (x,y) must be in bounds. Slots are
1–4, reverse is 0 or 1, fault is 0, and pause is 0 through the frame count.
The line limit is 1,200,000 bytes before LF. A request holds at most 67 × 4096
input samples. Search is limited to two million comparisons across all shifts,
interior pixels and nonreference frames. One score is at most 4096 × 255,
one sum over a window at most 64 × 255. Keep runtime allocation and stack
limits enabled.
