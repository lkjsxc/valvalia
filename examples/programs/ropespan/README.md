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
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py interpreter --through 13
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py native --through 13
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

## Worker replay and failure logs

`audit BYTE` snaps the probe left to a scalar boundary, checks the coordinate
round trip, splits there, verifies both halves and rejoins. It checks all
live and saved ranges against their text. The single-line reply contains
the live version followed by `@ID` and the full state of each snapshot
in save order. Use this command on the ordinary entry to replay a failure.

Stage 13 runs 32 deterministic seeds (0 through 31) with 100 operations per
seed. An audit follows every operation. Each seed starts with text, an
annotation and a snapshot. Python chooses subsequent edits and queries.
The Rust witness owns a separate String and vector for every saved version.
The two workers borrow the same log and keep separate local trees.
`workers.vva` takes `--grant input --grant out --grant threads=2`. One
`---` line separates the two lanes, and `seed N` begins a fresh session.
Workers accept the ordinary commands except `band`, whose erased calls
cannot run inside `par`. Native uses up to two threads. The interpreter
executes both lanes in order. The driver samples child task counts on Linux.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py native --through 13 --suite properties
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py interpreter --through 13 --suite properties --first 0 --seeds 4
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py native --through 13 --suite shrink
```

The properties suite accepts an even number of seeds for bounded batches.
On an unexpected wrong reply it saves the first differing seed to
`target/ropespan-failure-ENGINE.log`. When the disagreement reproduces on
the ordinary entry, the driver deletes blocks and then single commands
to write a smaller `.min.log`. This only establishes local minimality.
The shrink suite plants the comparator change in a scratch copy and tries
every nonempty subsequence of `fixtures/planted.log`. It requires the
shortest failure to match `fixtures/touch.log`, and saves it as
`target/ropespan-minimal-ENGINE.log`.
