# Piece Text

From the repository root, set `VALVALIA_COMPILER` to an absolute compiler path.

```sh
p=examples/programs/piecetext
mkdir -p target
out=$(mktemp -d target/piece.XXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter \
  --grant source="$p/fixtures" --grant dest="$out" --grant input --grant out <"$p/demo.txt"
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 3
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 3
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

## Piece edits

- `edit start end xHEX` replaces a half-open range and returns the new byte
  count. Use equal offsets to insert and `x` to delete. All literals are
  valid UTF-8 encoded as hex pairs. The retained insertion pool is 128 KiB.
- `find xHEX [low high]` lists overlapping byte starts in order, or `-`.
  A window keeps only hits contained in that range. Empty patterns fail.
  Search is byte-literal, so it can identify just the LF of a CRLF, even
  though that hit cannot be used alone as an edit range.

The index packs up to 16 pieces per block. It binary-searches cumulative
byte offsets and composes cached summaries with one partial piece for a
position. Edits rebuild the block directory from retained descriptors,
coalescing adjacent ranges from the same source. Only changed fragments
need scanning. Inverse positions stream the pieces for line starts.
Search carries its matched prefix across every fragment boundary.

## Transactions and diagnostics

- `batch start end xHEX [start end xHEX ...]` uses coordinates in the current
  snapshot. Triples can arrive in any order. Ranges may touch but cannot
  overlap or share a start. Validation precedes publication and pool use.
- `replace xPATTERN xREPLACEMENT` takes leftmost nonoverlapping matches from
  one frozen search. Zero matches leave the revision unchanged. Both commands
  return the final byte count.
- `mark name byte L byte R` sets or replaces a directed selection. Each endpoint
  can use either affinity. Names use 1–64 ASCII letters, digits, underscores
  or hyphens. `unmark name` removes it. Both return a new revision ID.
- `marks` lists name, base and tip in creation order. `resolve name` returns
  base and tip as line and UTF-16 column pairs followed by the selected bytes
  in document order as x-prefixed hex.
- `undo` and `redo childID` return the restored revision ID. `children`
  lists immediate redo choices. Empty lists of children or marks use `-`.
  `tree` returns the current ID and the parent IDs in revision order.
  Root 0 has parent 0. Each successful batch creates a single child.

At an insertion, L stays before the new text and R moves after it. Endpoints
inside a removed interval (including its start) collapse to its start before
applying insertion affinity. An endpoint at the old end follows the replacement.
When two edits touch, the second controls affinity at their shared edge. If
the result would bisect CRLF, L moves before CR and R after LF.
