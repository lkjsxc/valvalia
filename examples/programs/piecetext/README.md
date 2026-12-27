# Piece Text

From the repository root, set `VALVALIA_COMPILER` to an absolute compiler path.

```sh
p=examples/programs/piecetext
mkdir -p target
out=$(mktemp -d target/piece.XXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter \
  --grant source="$p/fixtures" --grant dest="$out" --grant input --grant out <"$p/demo.txt"
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 1
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 1
```

The first stdin line names a regular UTF-8 file in the read directory. Keep the
output directory separate. Each subsequent line is one whitespace-delimited
command. The script is at most 1 MiB and execution stops after 256 commands.
The file may hold 65,536 bytes. Coordinates are zero-based decimal. Offsets
inside a scalar or CRLF and columns inside a surrogate pair are invalid.

- `pos byte` gives the line and UTF-16 column. `at line column` reverses it.
- `starts` lists byte offsets, including a final empty line after a break.
- `select start end [start end ...]` returns half-open byte ranges as
  comma-separated x-prefixed hex. `export` selects everything.
- `stats` reports bytes, scalars, logical breaks, pieces and blocks.

Responses begin with `ok` or `err`. A failed query names the operation,
reason and offending number. Input preserves original bytes including NUL.
