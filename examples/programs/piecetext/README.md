# Piece Text

From the repository root, set `VALVALIA_COMPILER` to an absolute compiler path.

```sh
p=examples/programs/piecetext
mkdir -p target
out=$(mktemp -d target/piece.XXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter \
  --grant source="$p/fixtures" --grant dest="$out" --grant threads=1 --grant input --grant out <"$p/demo.txt"
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 4
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 4
```

The first stdin line names a regular UTF-8 file in the read directory. Keep the
output directory separate. Each subsequent line is one whitespace-delimited
command. The script is at most 1 MiB and execution stops after 256 commands.
The file may hold 131,072 bytes. Coordinates are zero-based decimal. Offsets
inside a scalar or CRLF and columns inside a surrogate pair are invalid.

- `pos byte` gives the line and UTF-16 column. `at line column` reverses it.
- `starts` lists byte offsets, including a final empty line after a break.
- `select start end [start end ...]` returns half-open byte ranges as
  comma-separated x-prefixed hex. A single selection command may request up
  to 1 MiB in total including repeated ranges. `export` selects everything.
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
coalescing adjacent ranges from the same source. Full blocks can be shared
by reference across revisions. Their cumulative prefixes are local to each
root. Splits and merges copy at most 24 descriptors at a time. A multi-block
root has at least eight pieces per block. Only changed fragments need
scanning. Regular file reads keep chunks of at most 4096 bytes and
carry incomplete scalars to the next chunk. `at` binary-searches the line and
UTF-16 prefix at each block and skips whole pieces before scanning the final
fragment. Bulk coordinate conversions still share a temporary map. `rescored`
counts block summaries constructed for this root, excluding shared blocks.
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

## Editor coordinates

- `line n` returns start byte, end before the break, next start (or EOF),
  UTF-16 content length, content hex and break hex. A missing break is `x`.
- `mark16 name line column L line column R` uses the same affinity rules as
  `mark`. `batch16` accepts one or more groups of
  `startLine startColumn endLine endColumn xHEX` in snapshot coordinates.
- `type xHEX` replaces all named selections in one transaction. Empty
  selections act as carets. Missing, overlapping or duplicate ranges fail.
- `find16` takes the same literal and optional byte window as `find` and
  returns comma-separated `line:column-line:column` ranges. A hit ending or
  starting inside CRLF fails the whole conversion.

## Storage and saving

- `compact` returns the new piece count. It copies a fragmented live root to
  one frozen chunk and checks its ranges against the old layout. It preserves
  revision IDs, marks and redo choices. Empty and single-piece roots stay put.
- `storage` reports retained insertion bytes, compacted bytes, total chunks,
  roots and revisions. Compaction does not reclaim the insertion pool. Old
  snapshots can reference removed text. Each compaction adds at most one
  document of storage, bounded by the command count.
- `shared` counts live block bodies held by more than one retained root.
- `walk` checks each live fragment and prefix and returns bytes, scalars and
  breaks. `audit` also checks retained roots, pool accounting, history edges
  and anchor boundaries. It returns the revision count.
- `save basename` creates a new regular file in the output directory and
  returns its byte length after file and directory sync. It refuses path
  components and existing names. A late write or sync error can leave a new
  partial file. The program leaves that name alone. An existing destination
  is never truncated.

The `source` grant is a ReadDirectory for stable inputs. `dest` is a separate
Directory for new files. `input` and `out` carry the command stream and replies.
Only the file module and entry point use these capabilities. No normalization,
BOM stripping or newline rewriting takes place. CR, LF and CRLF are preserved.

## Copied source example

[The recorded batch](source.txt) edits two ranges of [hello.vva](fixtures/hello.vva),
an unchanged copy of [examples/hello.vva](../../hello.vva) at 87425776e
under the repository's [Apache 2.0 licence](../../../LICENSE). It resolves a
diagnostic, saves the compacted result and undoes the batch in one step.
Run from the repository root with the compiler variable set as above.

```sh
p=examples/programs/piecetext
mkdir -p target
saved=$(mktemp -d target/saved.XXXXXX)
fresh=$(mktemp -d target/reopen.XXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine native \
  --grant source="$p/fixtures" --grant dest="$saved" --grant threads=1 --grant input --grant out <"$p/source.txt"
printf 'edited.vva\nline 2\nexport\n' | \
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine native \
    --grant source="$saved" --grant dest="$fresh" --grant threads=1 --grant input --grant out
```

## Checks

[check.py](check.py) keeps compiler- and source-keyed valvalia IR under
`target/piecetext`. It checks each script against a whole-string Python model,
including every tiny-sample position, all history branches in the fixtures,
a seeded edit trace and a save followed by a fresh read grant. The negative
controls change only the cross-piece CRLF correction in a scratch copy and
pass a literal length one byte beyond a fixed array to the same contracted
helper used for piece slices. `--through 1`, `2`, `3` and `4` select cumulative
reading, editing, history and storage checks. Stage 5 checks larger files and chunk seams.

## Workspace scripts

Use `workspace 1` as the first line. Keep the same four stream and directory
grants and supply `--grant threads=1` or `--grant threads=2` in either mode.
An open document starts at version 0. Each new revision and successful
undo or redo advances the version. A key below means two decimal fields,
document ID and exact version. IDs increase from 1 even after close.

- `open basename` returns a fresh ID. Names must be unique while open.
  At most four documents and 196608 live text bytes can be open.
- `close KEY` discards one document. `do KEY command` runs a single-buffer
  operation, including independent undo, mark and save operations.
- `snap KEY` reports ID, version, tree, marks and hex bytes. `family`
  joins these records in open order with a vertical bar, or returns a dash.
- `copy DST a b SRC c d` pastes frozen bytes [c,d) over [a,b). The source
  and target may coincide. `join DST a b SRC c d OTHER e f` concatenates
  two ranges into a third document. Use three distinct documents. The two
  copies are host-free parallel arms. The width permits scheduling and
  makes no promise of overlap. Stage 6 tests both widths and arena brands.

## Editor notifications

`receive KEY basename` reads a complete LSP frame under the source grant.
`notify KEY xHEX [xHEX ...]` feeds the identical decoder arbitrary byte fragments.
Send a single `Content-Length: N` header ending with CRLF CRLF (64 header bytes,
65536 body bytes maximum). Count UTF-8 bytes. No trailing bytes are allowed.

This JSON subset uses the following field order, standard escapes including
surrogate pairs, JSON whitespace and unsigned decimal numbers up to 2147483647.

```json
{"jsonrpc":"2.0","method":"textDocument/didChange","params":{"textDocument":{"uri":"file:///a","version":1},"contentChanges":[{"range":{"start":{"line":0,"character":0},"end":{"line":0,"character":0}},"text":"X"},{"text":"full replacement"}]}}
```

Use the literal file URI prefix above followed by the open basename. Version
must increase. Supply 1–64 changes. A missing range replaces the entire buffer.
Each UTF-16 range sees all earlier replacements in this notification. Publication
creates one undo step. Invalid changes roll back text, selections and insertions.
Stage 7 checks fragmented frames, rollback and a frozen-range mutant.

## Span Grep

Use `find KEY xPATTERN request` to write a frozen Span Grep request in
the output directory. Its bytes are `find`, LF, 1–256 printable ASCII pattern
bytes, LF and the entire log. Only ASCII logs with at most 4096 bytes before
each LF are eligible. CR counts as content here. Give the peer a read of
the request on stdin and capture its stdout under a fresh source basename.

`matches KEY xREPLACEMENT response` takes the original document key and
a response basename. The response must fit 131072 bytes and end with LF.
`S:line` selects increasing one-based LF records, `M:line:start:end:bytes`
specifies nonempty ordered global byte ranges and `C:count` closes the
response. Piece Text checks record bounds, payloads, CRLF boundaries and
the selection count. It relies on the caller to pair a response with its
original key and on the peer for pattern semantics and completeness.
All replacements become one undo step. Zero matches leave history alone.

Stage 8 requires GNU grep and the local Git object
`1527f0dbec41b060de7102deaa602885a3d5b8e8`. [peer.py](peer.py)
archives that unchanged Span Grep directory, LICENSE and NOTICE into a
temporary directory under target. It runs the selected engine with
`--grant input --grant out --grant threads=1` on the exported bytes and
compares records with C-locale GNU grep. The example replays the same edit
prefix against unchanged input to import the response in a second process.

## History reclamation

Use `pin name`, `goto name` and `unpin name` for named checkpoints in a
single buffer. Names follow mark rules. `prune child` drops a redo subtree
unless it contains a pin and returns the removed count. The tree retains
a dash for each removed ID. Later revisions never reuse those IDs.
Pin, unpin and prune advance a workspace version. Travel advances it on
a change of current revision. `audit` counts live nodes and `storage` reports
all allocated revision numbers, including holes.

`gc` traces the remaining revisions and merges intervals per source chunk.
It rewrites the live intervals, rebuilds roots and returns released insertion
bytes, retained insertion bytes and live nodes. It leaves versions alone.
The 128 KiB insertion limit still applies between collections. Stage 9
checks a retry after filling the pool, partial chunks and retained branches.
