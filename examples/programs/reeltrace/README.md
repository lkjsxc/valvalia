# Reel Trace

Run from the repository root with `VALVALIA_COMPILER` pointing at the selected
binary next to its `library` directory.

```sh
p=examples/programs/reeltrace
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out < "$p/fixtures/manifest.txt"
mkdir -p target/reeltrace
rustc --edition 2024 -O "$p/witness.rs" -o target/reeltrace/witness
for engine in interpreter native rust; do
    python3 -B "$p/check.py" "$engine" --through 10
done
```

Each log ends with a line containing a period. An optional leading line
containing a plus sign selects owned lines. The default borrows lines.
Separate words by spaces. `new NAME LENGTH` starts a master.
`?master NAME` asks for its original length. Each reply starts with the
one-based input record number. A successful change reports its revision.
Names are one to sixteen ASCII letters, digits or underscores. Numbers use
decimal digits through 10^12 inclusive. Lengths are positive. Limit a log to
256 changes, 2,048 queries and 128 runs. A request fits in a million bytes of
printable ASCII and LF. Output fits in four million bytes.

`cut INPUT AT LEFT RIGHT` consumes a live roll. Its two output names must be new.
`?ends NAME` prints length and the master and zero-based position of each end.
Use `rewind INPUT NEW` to reverse a roll, including each run.
`splice LEFT RIGHT NEW` joins distinct rolls. `?runs ROLL` counts merged runs.

`pack ROLL BOX` appends to a box. `scrap ROLL REASON` records waste by
one-based record number. `?account` totals all three categories and
`?size KIND ID` selects a roll, box or scrap record.

`?back KIND ID START END` traces a nonempty half-open interval. A piece
such as `box:Q@1-3=A@4-6-` puts A's labels 5 and 4 in positions 1 and 2.
Bounds increase on both sides. The final sign gives direction.

`?find MASTER START END` lists hits in increasing master order. The tail
totals stock and scrap, then affected boxes in order of first hit.

For each valvalia engine run `python3 -B "$p/mutant.py" "$engine" right`
and again with `wrong`. The second check edits a scratch copy and requires
the exact wrong interval on the forward query with all other bytes unchanged.

`?audit` checks both indexes against a full scan, each master partition
and inverse lookups. It reports the run and label counts. Normal queries
seek into the sorted source intervals or a destination's offsets.

Between `begin` and `commit` submit changes only. The first failure
discards the group, later lines are skipped until commit and rollback
identifies the failed record and unchanged revision. An uncommitted draft
dies at the end of its log.

`?open SLOT WIDTH find MASTER START END` or
`?open SLOT WIDTH back KIND ID START END` returns the first 1–32 runs.
The reply shows `SLOT/OPEN_LINE@REVISION:FROM->NEXT`. Use
`?next SLOT OPEN_LINE NEXT` or `?cancel SLOT OPEN_LINE NEXT` exactly once.
Coordinates follow the query's direction of lookup and increase even for
reversed runs. `end` closes the slot. Slots 0 and 1 can share one saved
revision while the working copy changes. A second distinct saved revision
is refused until the last pin goes away. `?pins` lists retained counts.
