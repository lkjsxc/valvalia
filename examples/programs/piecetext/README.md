# Piece Text

From the repository root, set `VALVALIA_COMPILER` to an absolute compiler path.

```sh
p=examples/programs/piecetext
mkdir -p target
out=$(mktemp -d target/piece.XXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter \
  --grant source="$p/fixtures" --grant dest="$out" --grant threads=1 --grant input --grant out <"$p/demo.txt"
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 53
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 53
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
  document of storage, bounded by the command count in one session and by archive limits on disk.
- `shared` counts live block bodies held by more than one retained root.
- `walk` checks each live fragment and prefix and returns bytes, scalars and
  breaks. `audit` also checks retained roots, pool accounting, history edges
  and anchor boundaries. It returns the revision count.
- `save basename` creates a new regular file in the output directory and
  returns its byte length after file and directory sync. It refuses path
  components, the private staging name and existing names. See
  [durability](#durable-workspace-files) for interruption and uncertainty.

The `source` grant is a ReadDirectory for stable inputs. `dest` is a separate
Directory for new files. `input` and `out` carry the command stream and replies.
The entry point and request adapters keep file effects outside the editor core. No normalization,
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

Use `--stage N` instead of `--through N` for one checkpoint plus the mixed file, empty file and invalid UTF-8 cases. Checkpoint 27 checks exact selection and deliberately omits one control to exercise accounting.

[check.py](check.py) keeps compiler- and source-keyed valvalia IR under
`target/piecetext`. It checks each script against a whole-string Python model,
including every tiny-sample position, all history branches in the fixtures,
a seeded edit trace and a save followed by a fresh read grant. The negative
controls change only the cross-piece CRLF correction in a scratch copy and
pass a literal length one byte beyond a fixed array to the same contracted
helper used for piece slices. `--through 1`, `2`, `3` and `4` select cumulative
reading, editing, history and storage checks. Stage 5 checks larger files and chunk seams.

## Workspace scripts

Use `workspace/1` as the first line. Keep the stream and directory
grants and supply `--grant threads=1` or `--grant threads=2` in either mode.
An open document starts at version 0. Each new revision and successful
undo or redo advances the version. A key below means two decimal fields,
document ID and exact version. IDs increase from 1 even after close.

- `open basename` returns a fresh ID. Names must be unique while open.
  At most four documents can be open. The default live budget is 196608 bytes.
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

## Durable workspace files

`persist basename` writes a new immutable workspace file under the output
grant. `resume basename` loads it into a fresh workspace session, even when
the original inputs have changed. Both report the open count. Use another
name for the next checkpoint. A successful resume does not read source files.

All exports, peer requests and archives use an exclusive 0600 staging file
named `.piece-pending`. Reserve that single basename.
Use a private directory with a single writer. Publication syncs the file,
closes it, renames without replacement and syncs the directory. A crash
before rename may leave a staging file. Inspect it before clearing the
private name before the next write. A final `uncertain` error means
the rename succeeded and directory sync failed. Check the published file
before retrying. No claim is made for a power loss on a particular filesystem.

The binary format begins with ASCII `PTW1`. All numbers are unsigned
little-endian 32-bit fields limited to 2147483647. A blob is a byte count
then those bytes. A list begins with its count. Fields follow this order.

1. Next ID, then the list of open documents in increasing ID order.
2. ID, version, UTF-8 basename blob, original chunk count, chunks, text
   roots, revision slots, current slot, pins.
3. Each chunk has a compacted flag and a UTF-8 blob. Each root is a list
   of (chunk, start, end) spans. Rebuild all metrics and arena handles.
4. A slot begins with parent plus one. Zero alone denotes a pruned slot.
   Live slots continue with a root number and a list of marks. Marks store
   a name blob and two endpoints (twice byte offset plus one for right affinity).
   Each pin stores a name blob followed by a live slot number.

Archives are at most 4 MiB, 65536 chunks, 4096 roots and 4096 slots per
document, 256 marks per revision and 256 pins per document. The reader checks
bounds, endpoints and graph structure. Files have no authentication or
integrity checksum. Stage 10 checks fresh processes, corrupt archives,
pre- and post-rename interruption and injected directory sync failure.

Run [restart.txt](restart.txt) and [resume.txt](resume.txt) as two processes.

```sh
p=examples/programs/piecetext
mkdir -p target
out=$(mktemp -d target/piece-session.XXXXXX)
for input in restart resume; do
    nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine native \
      --grant source="$p/fixtures" --grant dest="$out" --grant threads=2 \
      --grant input --grant out <"$p/$input.txt"
done
```

## Versioned multi-file changes

`multi KEY count edits... [KEY count edits...]` accepts one group per
document in any order. Give 1–64 edits per group, each with the five
fields of `batch16`. For example, with two open ASCII documents at
version zero, `multi 1 0 1 0 0 0 1 x41 2 0 1 0 0 0 1 x42` changes
the first characters to A and B.

`wrap xPREFIX xSUFFIX KEY count ranges... [KEY count ranges...]` takes
four UTF-16 coordinates per range and surrounds the selected bytes with
the same prefix and suffix in each document. All ranges refer to the
original snapshots. Validation covers every key, range, overlap, insertion
pool and the final aggregate size before any publication. Each participating
document gains one independently undoable revision and one version.
Both operations return the new total live byte count. Allocation and
host traps end a process. These in-memory commands have no disk effects.
Stage 11 checks stale, invalid and overlapping later edits, wrapper
reuse and rollback against all open buffers.

## Line diffs

`diff KEY basename oldVersion` compares a live document to the same
ID and basename at the stated version in an immutable archive. Choose
an archive from this workspace's history. IDs are local to each workspace.
The operation compares aligned fragment runs from both ends, finds the
changed interval and extends it to complete lines, preserving break bytes.
It emits one replacement hunk, which can include unchanged interior lines.
It does not compute a minimum edit script. Reading and rebuilding the saved
archive is separate from computing the incremental change.

The result is a dash for equality or `first removed inserted xHEX`. Starting
at zero-based physical line `first`, remove `removed` complete lines and
splice in the decoded bytes, which comprise `inserted` lines. CRLF, LF
and CR are breaks. A final unterminated line counts. There is no extra
record after a terminal break. Stage 12 compares each patch and export
to complete string reassembly after 36 edits against three persisted files.

`delta KEY revision` computes the same patch from a live revision, including
a revision restored by `resume`. It avoids reloading the archive and skips
ranges sharing the same chunk and offset without comparing their contents.
A pruned revision is an error. Chunk identity is only used inside one store.

## Zero-context review

Run [review.txt](review.txt) in place of demo.txt in the first command.
The first and last records change. Previewing one hunk keeps the old last record.

- `hunks KEY revision` or `hunks KEY archive oldVersion` returns a dash
  for equality, otherwise records separated by `|`. Each record gives
  `oldStart oldEnd newStart newEnd xOLD xNEW`. Ranges are zero-based,
  half-open physical lines. The two hex fields preserve the exact bytes.
- `preview KEY revision forward count` returns the old bytes with the first
  count changes applied. Use `back` to undo that prefix in the current text.
  Neither command changes history. A missing revision or excess count fails.

Every equal line separates hunks. A longest common subsequence keeps
equal heads immediately and skips the old head first on tied alternatives.
This review materializes both inputs and limits the score table to
262144 cells, including one extra row and column. Use the incremental
`delta` or `diff` for a covering interval on larger inputs. Stage 13 checks
Git ranges on unique LF records, repeated lines, CRLF, lone CR, missing LF,
saved forks, exact replay in both directions and a covering-hunk mutant.

`clip DST OLD NEW` compares two open documents and writes the concatenated
replacement bytes into a third. Supply three distinct keys. It returns
`xOLD xNEW` pairs separated by `|` and makes one undo step. Equal inputs
return a dash and leave the target alone. Stage 14 checks every borrowed
run against flat bytes across UTF-16 conversion and the target edit.
The [generic lookup](lookup.vva) uses handles from a particular revision
arena. A foreign handle of the same type fails with `E_BRAND`.

## Stage selected hunks

`stage KEY baseRevision headRevision [index ...]` uses the current base
and a retained head. Give zero-based hunk numbers in strictly increasing
order. An empty list leaves history unchanged. Version, branch, selection,
overlap and capacity checks precede the single transaction. Stage 15 tests
all eight subsets of a three-hunk fork and one undo per nonempty subset.

## Three-way merge

`merge KEY base left right policy` takes three retained revision numbers.
The current revision must be the base and both heads must descend from it.
The merge uses physical lines. Identical changes appear once. Intersecting
deleted ranges, insertions inside a deletion and edits sharing a start
conflict when the changes differ. Insertion at the far end is disjoint.
`stop` refuses at the first conflict. `left` or `right` keeps every hunk
on that side and only nonoverlapping hunks from the other. A losing
multi-line hunk is dropped whole. Stage 16 checks a missing line against
a blank one, coincident insertions, disjoint changes and undo.

## Paired review

`pair KEY base head index KEY base head index` stages one hunk in each
of two distinct files. Each host-free arm compares its own frozen pair
and builds edits. The caller checks both results, both local budgets and
the workspace total before publishing. Stage 17 reverses submission order
and checks a failed second selection against text, marks, history and pool
usage. Widths 1 and 2 have the same serial contract. The width permits
scheduling. These checks cannot establish actual overlap.

## Context patches

`patch KEY revision output` writes an exclusive unified diff against the
retained revision. `import KEY input` reads a source file and applies
all changes in one undo step. An empty patch leaves the document alone.
Stage 18 applies exports with Git and imports `git diff --no-index
--no-prefix -U1 a/log b/log` for an open document named `log`.

Use ASCII letters, digits, dots, hyphens and underscores in basenames.
The file headers must be exactly `--- a/name` and `+++ b/name`.
An optional matching Git title and index line are accepted. Each
`@@ -start,count +start,count @@` range uses Git numbering and may
omit a count of one. The writer supplies one context line where possible.
The reader checks positions, counts, context and removed bytes without
searching for a different offset. It accepts LF and CRLF records and
the English no-final-newline marker. Maximum patch size is 131072 bytes.
NUL, bare CR, unrelated paths and multiple files are outside this subset.

## Explicit workspace budgets

Before opening files, `budget fileBytes liveBytes` sets positive limits
up to 262144 per document and 524288 across all live documents.
The default limits remain 131072 and 196608. Plain single-file scripts
retain the default. Retained insertion bytes remain separately limited.
A nondefault budget uses `PTB1` followed by the two limits as little-endian
32-bit fields, then the ordinary PTW1 fields starting with next ID.

`scanned` reports the number of bytes fed to the metric scanner when
building the current index. It excludes equality comparisons, reused
metrics and position queries. Collection and reopen build new indexes.
Stage 19 replaces an astral scalar split by a 4096-byte read, checks the
four bytes rescored, then visits the same redo branch after collection.

## Checked generations

In a private destination, `checkpoint` publishes the next generation.
Use `recover` in a fresh session to open the highest complete generation.
The previous slot survives replacement of the other. A corrupt newest
slot falls back to its predecessor. With no complete slot recovery fails.
Reserve `.pt-odd`, `.pt-even`, `.pt-staging` and `.pt-lock`.
A leftover staging file is ignored by recovery. The next eligible writer
removes it under the writer lock.

The binary envelope has magic PTG1, generation (1 through 2147483647),
payload length, complete PTW1 or PTB1 bytes, then Adler-32 of everything
before the checksum. Integers are unsigned little-endian 32-bit.
This detects accidental damage. Writers and directory contents are trusted.

Stage 20 interrupts fresh processes during a private write, after file
sync, after rename and after directory sync. Recovery ignores the private
file and sees a completed rename after a process interruption. A separate
model allows loss of unsynced data and directory updates. It assumes a
local filesystem with atomic rename, file sync persisting data and directory
sync persisting names. After rename and before successful directory sync
either old or new may survive power loss. A failed directory sync reports
`uncertain`. Reopen before retrying. No physical power loss was tested.

## Concurrent generation writers

For incremental operation use the same grants with `run ... --entry live`.
Send LF-terminated workspace commands directly, omitting the `workspace/1`
header. Each reply completes one command. EOF ends the session. A partial
last line fails without undoing earlier replies. The same 1 MiB and 256
command caps apply.

Use a private directory on a local filesystem and keep the `.pt-lock` inode
stable. All generation writers take the same nonblocking advisory lock from
the exact saved-byte comparison through directory sync. Contention reports
`lock 11`. The next eligible writer clears abandoned staging under lock.
A stale or uncertain save does not advance the session's base. Inspect a
fresh recovery before retrying. The ordinary export operations retain their
single-writer contract.

`rebase KEY` explicitly moves one direct, unmarked local text revision with
one hunk into a newer generation of the same single-document workspace.
Overlapping lines or shared starts refuse. Earlier remote insertions and
deletions shift the destination. Success adopts the newest tree and makes
one undoable edit on it, returning that generation number. Checkpoint again
to publish. Another intervening writer can still make that save stale.

## Two-file search transaction

Create each request with `find` and run the pinned Span Grep as above.
Put the original requests and corresponding peer responses under the
source grant. `matches2 xREPLACEMENT KEY REQUEST RESPONSE KEY REQUEST RESPONSE`
checks both versions, the full original inputs, ordered match records and
the final aggregate size. The reply is the total live byte count. Each
changed file gets one undo step. On a stale input refresh its request and
response together. Peer responses still use the default 131072-byte input
cap and the inherited ASCII and line limits apply. Supply trusted request
and response pairs. Match validation checks the bytes at each returned
span and relies on the peer for pattern semantics and completeness.

## Resumable review

`pause KEY HEAD NAME [INDEX ...]` saves the ordered selection under NAME
and returns its count. Keep the version and both roots alive, for example
with `persist` and `resume`. Storage-only `compact` and `gc` are safe.
`continue KEY NAME` validates the saved review against both current trees
and applies the selection in one transaction. Version changes, including
undo, invalidate the review. No pin is implied.

PTR1 contains little-endian u32 document ID, version, base revision, head
revision and index count, followed by those u32 indices and length-prefixed
name, base bytes and head bytes. A final little-endian Adler-32 covers all
preceding bytes. Retaining both texts lets the reader check exact content
after storage remapping. Review files contain private document content.

## Versioned LSP workspace edits

`lsp NAME` reads a raw UTF-8 WorkspaceEdit object from the source grant
(up to 131072 bytes). Use the following field order. The bounded subset
takes 1–4 distinct open documents, 1–64 edits per document, exact unsigned
versions up to 2147483647 and literal `file:///BASENAME` URIs.

```json
{"documentChanges":[{"textDocument":{"uri":"file:///a","version":0},"edits":[{"range":{"start":{"line":0,"character":0},"end":{"line":0,"character":1}},"newText":"😀"}]}]}
```

All UTF-16 positions refer to the frozen input. Ranges may arrive in any
order. Equal starts, overlaps, split scalars, out-of-bounds positions,
duplicate destinations, null versions and resource operations refuse the
whole request. One success returns total live bytes and advances each
affected version once. Undo each document separately. This command has
no JSON-RPC or Content-Length envelope.

## Export reviewed heads

`offer NAME KEY HEAD [KEY HEAD ...]` writes one versioned WorkspaceEdit
to a new file in the destination. Each head is a retained revision of
that document. Its differences from the live key become one TextEdit
per hunk, in base order, with exact break bytes in each replacement.
The reply counts documents. Equal texts, duplicate documents, more than
64 changes per file or JSON above 131072 bytes refuse publication.
An offer leaves versions and history unchanged. Applying the result
still requires a current key and sufficient storage and live budgets.

For example, after [review.txt](review.txt), send `do 1 1 undo` then
`offer review.json 1 2 1`. Supply the saved bytes as `review.json` under
the read grant to a session at that same base and version. Run
`lsp review.json` to apply both changes. A second attempt is stale.

## Bounding transaction plans

`multi` and `wrap` check each document key before reading its edit count
or expanding any replacement. A repeated valid key reports `duplicate`
immediately, even if its group is incomplete. At most one plan per open
document is retained. The common publication check also enforces distinct
destinations for the paired, search and LSP commands.

## Sparse review

`sparse ID VERSION REVISION` returns the same hunks as the dense comparison
for up to eight inserted or deleted lines in total. Equal rows match first.
An old row is dropped first on a tie. Distance 9 means the budget was
exceeded. The 19-column table refuses more than 262144 cells with `band`.

`multi` and `wrap` admit at most 64 ranges across all destinations.
They scan keys and counts before expanding text. `ranges N` gives the
first excessive running total. Refusal publishes no revisions.

Checkpoint 31 stages [ordered.vva](ordered.vva) and [adapter.txt](adapter.txt)
beside a Git archive of Span Grep at a67a792b5e8cd623a29c1bf0458aae39fd8f7ab5.
Run `check.py ENGINE --stage 31` with the pinned object available.
The adapter needs only stdout. Both consumers order half-open spans by
start then end and reject intersections. A seam admits an empty insertion.

`prefer ID VERSION left|right|stop` stores a per-document choice for
`merge ID VERSION BASE LEFT RIGHT`. An explicit final choice overrides it
for one merge. Preferences last until close or reopen and are never saved.

`cursor ID VERSION N` pauses a borrowed iterator after N piece runs,
then resumes it. Both positions are absolute byte and UTF-16 unit counts,
including line endings. A missing run reports `run N`.

`alternatives ID VERSION LEFT RIGHT` compares two revisions with the live
base in one thread scope. Both arms borrow the document store. Results
give both complete hunk lists and the number of differing intersecting
pairs. The dense matrix limit applies per arm. Checkpoint 35 uses thread
grants 1 and 2 and samples its own native child's tasks on Linux.

`window ID VERSION REVISION START END` validates byte endpoints against a
retained revision and requires that revision still to be current. It
returns width and hex bytes. The seal protects even public fields against
construction or retargeting outside declared members.

A reversed window returns `order END` before calling [width](width.vva).
The checker requires ordered offsets and enforces the exact difference
on return. Checkpoint 37 tests a reversed call and a wrong returned width.

## Moving a reviewed document

`moveoffer FILE NEW ID VERSION HEAD [ID VERSION HEAD ...]` emits a
WorkspaceEdit starting with one RenameFile. The first document's edits
use its new URI. Other edits use their current URIs. Names in this subset
are 1–255 ASCII letters, digits, dots, underscores or hyphens, excluding
`.` and `..`. The target must be free in the open workspace. The JSON
is capped at 131072 bytes. No source file is renamed by the exporter.

`accept FILE NEW ID VERSION HEAD ...` regenerates the exact proposal and
compares the saved bytes under the destination grant. Any changed proposal,
stale version or invalid plan leaves every open head unchanged. Acceptance
updates the workspace name and advances each edited version once. Undo
restores text and keeps the new name. Use `checkpoint` for persistence.

Checkpoint 39 kills a private child before and after the synced generation
is renamed. On reopen, retry acceptance only on the old generation. A
second acceptance on the new generation fails its version check. The
separate loss model allows either generation after rename until directory
sync. The publication assumptions under Checked generations apply here.

Rename offers and acceptance share a total limit of 64 hunks. Each
document contributes separately, even if two head numbers match.
Checkpoint 40 covers 64 and 65 hunks and a changed offer file.

### Reproduce the interrupted review

From the repository root with the compiler path set, run

```sh
p=examples/programs/piecetext
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$p/check.py" "$engine" --stage 39
done
```

The fixture opens two UTF-8 files, prepares alternate revisions, undoes
both and exports `moveoffer review.json moved.txt 1 2 1 2 2 1`. It saves
the old workspace, runs `accept review.json moved.txt 1 2 1 2 2 1` and
interrupts the next checkpoint at each barrier in a private directory.
Both retries reopen, compare names, versions, history and bytes, then
check that each document can undo its edit.

## Two reviewed renames

Use `moveoffer2 FILE NEW1 NEW2 ID1 VERSION1 HEAD1 ID2 VERSION2 HEAD2`
and `accept2` with the same arguments. Both keys refer to the workspace
before either move. Use distinct documents and distinct new names.
A target may be the other source. Chains free the occupied name first.
A swap reserves the first unused logical basename of the form
`.pt-move-N` starting at zero, then emits three RenameFile operations
before either text edit. This checks only names in the open workspace.
External clients must check their own filesystem before applying the JSON.

The existing name, 64-hunk and JSON limits apply. Acceptance also checks
the live byte budget across every open document before publishing names
or edits. Run the following demo from the repository root. It uses
private read and destination directories, stdin, stdout and one thread.

```sh
p=examples/programs/piecetext
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --stage 41
```

Checkpoint 42 interrupts a private process on both sides of generation
rename. It reopens and accepts only from the old generation. The same
proposal on the new generation is stale. Undo changes each text separately
and keeps the swapped names, even after a third checkpoint and reopen.
The process barriers and separate loss model use the assumptions under
Checked generations.

Checkpoint 43 projects two rows across original UTF-8 pieces, drops
the plan and reads every borrowed slice. The outer loop and inferred
collection run on both engines. The driver also checks the current
nested-map and named-region refusals and an actual early owner drop.

Checkpoint 44 passes a selected prefix across a module boundary.
It compares the concrete callable with a stored erased callable and
an explicit match with converting a sealed result using ok and ?.
Independent attempts to forge or inspect the sealed representation
must fail, while selecting zero bytes succeeds.

Checkpoint 45 reuses the first buffer on the third row using the same parsing loop. It compares a
direct exit, a conditional exit and a scoped borrow. A write before the
final use of the borrowed row must fail.

Checkpoint 46 requires Git with Span Grep revision
5f74bb467d58dc67ff8830954b8a50287a64a848 available locally.
[joined.py](joined.py) extracts the sources, LICENSE and NOTICE with
git archive and checks the staged selection module against that commit.
The [adapter](probes/proposals.vva) preserves priority within equal
starts. A winning insertion occupies its start. The independent model
checks every winner and skipped item for proposals and point marks.

Checkpoint 47 keeps a borrowed iterator over the winners between
batch reads. A failed read consumes the offending row. The next row
remains available. A separate compile check changes only the required
associated span type.

Checkpoint 48 shares a frozen pool of text pieces across three documents.
Two host-free calls resolve edits into disjoint output slices. The driver
checks all four cuts with thread grants 1 and 2, including empty halves,
a tie at the first piece boundary and stable document order. It samples
the native child via Linux procfs and checks an overlapping write separately.

Checkpoint 49 builds [an edit workload](probes/fragment.vva) using the
product store, index and UTF-16 lookup. Seed 17 generates 16 or 160
eight-byte pieces. Alternate zero-width insertions and replacements
across seams. The driver checks every offset and output byte with an
independent Python model. It builds IR and native code separately and
measures elapsed time with wait4 on Linux. A separate checked run via
GNU time reports peak resident KiB without the Python launch footprint. Each
size has one warmup and three measured processes, including startup,
input, index construction and output. Use a quiet host for comparisons.

Checkpoint 50 adds a clock grant in the profiling fixture. On the
160-piece input, five samples after one warmup time ordering, coordinate
lookup, piece slicing and assembly separately. Data generation, index
construction, answer serialization and checking are outside those
intervals. Clock calls and normal host scheduling affect the samples.

Coordinate lookup was slowest in the initial native run. A boundary
check and prefix calculation both find the piece at the same offset.
Checkpoint 51 isolates the within-block walk in [reduce.vva](probes/reduce.vva).
It compares an extra search with reusing its answer on the 159 nonzero
offsets. Both versions check the sum of all piece indices on every pass.

Checkpoint 52 compares a [single walk](probes/fused.vva) with the
existing lookup, first on the original 160 pieces, then on alternating
6- and 10-byte pieces with identical concatenated bytes and proposals.
Both give all offsets and the full edited text to the same checker.
The original input also runs without phase clocks before and after the
change. This fixture covers ASCII text. It leaves production lookup and
its UTF-8 and CRLF checks in place.

To repeat a measurement, use the command below with a checkpoint
from 49 through 53. The harness gives the workload input and out,
adds clock for phase measurements and uses only clock and out for the
small reduction. Each measured child has a 210-second deadline.
Times vary with the host and carry no pass threshold.

```sh
p=examples/programs/piecetext
stage=52
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$p/check.py" "$engine" --stage "$stage"
done
```

Checkpoint 53 alternates the two lookups in a single process for each
160-piece layout. Eight measured pairs after one warmup pair give
each lookup four chances to run first. The driver checks every column
and reports how often the single walk was faster within a pair.
