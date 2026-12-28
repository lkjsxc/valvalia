# Rope Span

Replay UTF-8 edits on a persistent text rope and a separate index of marked
byte ranges. Both trees use AVL rotations. On a successful edit, the old
version stays valid until its last handle is dropped.

Run from the repository root with a prebuilt valvalia in `VALVALIA_COMPILER`.
The main entry reads the whole log from standard input and writes replies to
standard output. The checker also uses Python 3 and rustc (edition 2021).

```sh
printf '%s\n' 'set leaf🌱\n' 'mark 9 4 8' 'save 1' 'insert 0 new ' 'view 1' |
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/ropespan/main.vva --engine native --grant input --grant out
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py interpreter --through 12
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py native --through 12
```

## Log

Use one UTF-8 command per LF-terminated line, with one space between fields.
TEXT consumes the rest of the line, including spaces. Escape LF, CR and
backslash as `\n`, `\r` and `\\`. Offsets, IDs and coordinates are unsigned
decimal machine words. Text ranges are half-open and use zero-based byte
offsets. A and B must fall on Unicode scalar boundaries for edits and marks.

| Command | Effect |
| --- | --- |
| `set TEXT` | Pack greedy leaves of at most 64 bytes, clear live marks and keep saved versions. |
| `left TEXT`, `right TEXT` | Join on the named side. |
| `split BYTE` | Show both byte lengths and escaped halves, then rejoin. |
| `insert A TEXT`, `delete A B`, `replace A B TEXT` | Edit the live document. |
| `locate BYTE`, `byte LINE COLUMN` | Convert to and from zero-based scalar columns. LF alone begins a line. CR counts as one scalar. |
| `chunks -` | Alternate front (0) and back (1), then show the reconstruction. |
| `mark ID A B`, `unmark ID` | Add a nonempty annotation with a unique ID or remove it. |
| `point X`, `range X Y` | Return sorted IDs intersecting a byte or [X,Y). Empty and reversed windows give no hits. |
| `band LOW HIGH X Y` | Also restrict IDs to [LOW,HIGH). |
| `save ID`, `load ID` | Retain an immutable version or switch the live copy to it. |
| `view ID`, `forget ID` | Read or release a saved version. |
| `shared ID` | Check actual Rc identity anywhere between the saved and live text trees. |

A text reply gives `ok BYTES SCALARS LFS |TEXT` after checking every height,
balance factor, leaf bound and summary. An annotation reply gives
`marks MAX_END ID:A-B ...` in start/ID order after recomputing counts,
heights and maximum ends. If there were marks before a range edit, its reply
includes the resulting marks before the text. Rejected edits report
`reversed`, `outside` or `continuation` followed by the unchanged state.
Reversal takes precedence, then A, then B.

An edit first deletes [A,B). Endpoints inside it collapse to A, later ones
shift left and a span reduced to a point disappears. Insertion then moves
starts at or after A and ends strictly after A. This excludes insertions
on either outer edge. An equal-width replacement inside one leaf uses
copy-on-write down its path. Affected annotation trees are rebuilt in key
order through ordinary inserts when endpoints change.

## Scope and verification

Use well-formed logs. Unknown commands, malformed escapes and invalid number
syntax can trap. The log, live trees, saved paths and rendered replies must
fit in memory. The ID lookup scans marks, while overlap queries skip
subtrees whose maximum end is too small. Checking all records in a reply
takes at least linear time. The sharing diagnostic can take quadratic time.

Python generates cases, tracks surviving annotated bytes, and checks every
reply against both the chosen engine and a flat Rust String/vector witness.
The comparator mutation runs in a temporary copy under target. With
`fixtures/touch.log`, the changed comparator must add exactly ID 7.

The stage 11 timing run uses `speed.vva` with the additional grant
`--grant timer`. The driver supplies 500 fixed-width edits, 500 queries,
50 saves and 50 reads on a 72-byte Greek document (seed 422030).
It checks every reply, then reads summed nanoseconds for edits, queries and
saves. The clock includes call overhead and scheduling delays. Parsing,
rendering and the invariant walks fall outside those intervals.

Use `--suite replay` to isolate the cumulative log and comparator checks or
`--suite timing` for only the timing workload. By default all applicable
checks run sequentially.

Stage 12 (`--suite ownership`) checks five paired sources in
`fixtures/ownership` with rustc and valvalia. Each negative case pins the
diagnostic code and valvalia location. Each passing twin must run on the
selected engine and with Rust.
