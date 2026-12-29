# Defect Scan

From the repository root set VALVALIA_COMPILER to the absolute path of valvalia
with its library alongside. Put rustc and Python 3 on PATH.

```sh
V=$VALVALIA_COMPILER
"$V" run examples/programs/defectscan/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < examples/programs/defectscan/fixtures/bad.in
for engine in interpreter native; do
    python3 -B examples/programs/defectscan/check.py "$engine" --through 1
done
```

Send decimal width 1..4096 and up to a billion rows of dots and hashes.
Terminate each line with LF. Send `end` after the last row of each roll.
A runs reply gives the zero-based row and half-open column intervals.
Errors terminate the stream with the zero-based row, column and reason.
The 80-byte header has its own column numbers at row zero.
