# Reel Trace

Run from the repository root with `VALVALIA_COMPILER` pointing at the selected
binary next to its `library` directory.

```sh
p=examples/programs/reeltrace
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out < "$p/fixtures/manifest.txt"
mkdir -p target/reeltrace
rustc --edition 2024 -O "$p/witness.rs" -o target/reeltrace/witness
for engine in interpreter native rust; do
    python3 -B "$p/check.py" "$engine" --through 1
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
