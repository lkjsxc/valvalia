# Scroll Find

Search a batch of complete terminal snapshots offline. The input starts after
the session client has reassembled the viewer's snapshot payloads. The search
never opens a PTY, interprets escape sequences or renders a screen.

From the repository root, set `VALVALIA_COMPILER` to the valvalia executable
and run the [six-frame demo](fixtures/demo.in).

```sh
p=examples/programs/scrollfind
"$VALVALIA_COMPILER" run "$p/main.vva" --engine native \
  --grant input --grant out --grant threads=2 < "$p/fixtures/demo.in"
```

Query 2, `界X`, shows how terminal columns differ from scalar offsets.
In frame 1 the wide scalar occupies columns [6,8) and X starts the next
row. After a resize to six columns they share a row. The alternate screen
in frame 3 hides the entire primary buffer. Frame 4 restores it.

```text
Q 2 3
H 1 false 2 0 6 8 1 0 1
H 2 false 1 1 0 3
H 4 false 1 1 0 3
N 1 1
```

## Batch format

Send at most 262144 bytes including the envelope. Begin with five unsigned
decimal fields separated by single spaces and terminated by LF.

```text
frame_count query_count selected_frame anchor_row anchor_column
```

Supply 1–32 frames and 0–16 queries. The selected frame must exist. Anchor
coordinates are comparison points in 0–262144 and may lie past the last cell.
First send all query records, then all frame records. Each record contains
a decimal byte count, a colon and exactly that many bytes, with no separator
between records. For example, `4:界X` encodes one query. Queries are literal
UTF-8 with no normalization, case folding or special syntax. Empty queries
produce zero matches.

Each frame includes the final dot line and LF. The [decoder](decode.vva)
reads the dimensions, active buffer and flags, three cursor lines, modes,
tabs and optional primary position. Dimensions range from 1 to 65535.
Each buffer contains a history count followed by that many retained rows
and a screenful of visible rows. The alternate snapshot carries both
buffers. Both are validated and only the active one contributes text.

The [cell reader](cells.vva) consumes optional pen changes before cell
markers. A dot introduces one scalar and `>` introduces a wide scalar
followed by `<` and a space. The markers determine width. Spaces remain
searchable, including right padding. A row starting with `+` continues into
the next physical row. A row starting with `|` ends the logical line.

## Output

All indices, byte offsets and coordinates start at zero. Row zero is the
oldest retained row, or the top visible row when history is empty. A query
emits one header, its hits in frame and reading order, and one navigation
record.

```text
Q query_index hit_count
H frame_index starts_in_history span_count row lo hi ...
N next_hit_index previous_hit_index
```

The Boolean is `true` or `false`. Each triple covers columns [lo,hi) of one
physical row. Hit indices count from the beginning of this query's results.
[Navigation](navigation.vva) compares hit starts strictly with the anchor on
the selected frame, wrapping at either end. With a single hit both indices
refer to it. With no hit on that frame the result is `N - -`, including when
the query has zero hits.

A malformed batch emits only `B byte` with an offset in the input. A malformed
snapshot emits only `E frame_index row byte fault`. Its byte offset is relative
to that snapshot, and its row is local to the buffer being decoded. Header
errors use row zero. The decoder reports the first failing field, cell or
missing byte. No partial results precede errors.

## Search and checks

The [index](index.vva) builds fresh logical runs for every snapshot, so
resizes, eviction and buffer switches cannot retain old coordinates.
The [generic matcher](search.vva) uses a prefix table to find overlaps.
Each hit borrows the original wire slice between its first and last scalars.
The two arms of `par` share one pattern. Their results are merged in frame order.
Only the caller writes results. Work per query is linear in query length,
indexed cells and emitted spans. The [writer](output.vva) expands one page
of spans at a time because total output can be quadratic for highly
repetitive text on narrow screens.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/scrollfind/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/scrollfind/check.py native
```

The [oracle](check.py) walks candidate starts on independent cell matrices,
checks the [owned source](owned.vva), and compares every record at thread
widths 1 and 2 on a small batch. A temporary version joining every row must
produce exactly one extra hit on the hard-ended `abc` / `def` pair.

To reproduce the [raw frames](fixtures/viewer.snap) from the original
producer, use a checkout containing the following commit. The [input](produce.py)
ends text feeds with FF and the ASCII resize with FC, in hexadecimal.

```sh
set -e
p=examples/programs/scrollfind
mkdir -p target
tmp=$(mktemp -d target/scrollfind.XXXXXX)
git archive 544c1a11d31dc0c5cdaca886d280626796d18d0e examples/avt | tar -x -C "$tmp"
python3 -B "$p/produce.py" | nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run \
  "$tmp/examples/avt/screen.vva" --engine native --grant input --grant out > "$tmp/viewer.snap"
cmp "$tmp/viewer.snap" "$p/fixtures/viewer.snap"
```
