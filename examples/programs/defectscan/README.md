# Defect Scan

From the repository root set VALVALIA_COMPILER to the absolute path of valvalia
with its library alongside. Put rustc and Python 3 on PATH.

```sh
V=$VALVALIA_COMPILER
"$V" run examples/programs/defectscan/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < examples/programs/defectscan/fixtures/bad.in
for engine in interpreter native; do
    python3 -B examples/programs/defectscan/check.py "$engine" --through 8
done
```

Send decimal width 1..4096 and up to a billion rows of dots and hashes.
Terminate each line with LF. Send `end` after the last row of each roll.
Append ` runs` to the width for runs alone. A runs reply gives the zero-based row and half-open column intervals.
Append ` 4` (default) or ` 8` for streaming components.
After the rule use `-` or one to three ascending cut columns separated by commas.
This rehearsal handles independent strips with no contact across a cut.
Eight neighbours connect corners without sharing sides.
Groups list key row and column, pixel area, top, left, exclusive bottom and right, and exposed unit sides.
After a good row, newly closed groups in key order precede `row Y COUNT`.
At end the remaining groups precede `end COUNT AREA PERIMETER` for the entire roll.
With `4 stats` or `8 stats` a peaks line before the end reply counts
two rows of runs, forest nodes and combined forest plus result summary slots.
For width W the counts are at most 2W, 2W and 4W. These exclude spare capacity.
Every current run receives a dense group number before the old links disappear.
The balance line gives runs, successful unions, emitted groups and abandoned
live groups. Each pending summary is linear between rows. The indexed forest
uses ordinary optional records and verifies that every slot is drained.
Errors terminate the stream with the zero-based row, column and reason.
The 80-byte header has its own column numbers at row zero.
