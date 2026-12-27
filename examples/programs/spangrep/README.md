# Span Grep

From the repository root, set `VALVALIA_COMPILER` to a built valvalia binary.

```sh
p=examples/programs/spangrep
{ printf 'find\naa\n'; cat "$p/demo.log"; } | nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out --grant threads=1
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$p/check.py" "$engine" --through 54
done
```

Send `find` and a printable ASCII pattern as two LF-terminated lines,
then ASCII log bytes to EOF. LF alone ends a record. A final unterminated
line counts. Each selected line produces `S:line` and each nonempty match
`M:line:start:end:bytes`. Split only the four leading colons. Lines start
at 1 and half-open byte offsets start at 0 in the log, including earlier LF.
`C:count` counts selected lines. Errors use `E:operation:offset`.

The pattern accepts concatenated literal bytes, escaped metacharacters, dot,
positive and negated brackets and ascending ranges. Limit patterns to 256 bytes
and lines to 16384 bytes before LF. For multiple searches send `cases` LF,
then for each search the decimal byte length of the log and the pattern as
two LF-terminated lines followed by exactly that many log bytes. End with an
empty length line.

## Expression grammar

A branch is a sequence of atoms. Separate branches by `|`, and group
branches with parentheses. Empty branches are allowed. Quantify one atom
or group with `?`, `*`, `+` or `{m}`, `{m,}`, `{m,n}` with decimal bounds
from 0 through 16 and m ≤ n when both are given. Only an outer branch
can start with `^` or end with
`$`. For example, `^a|b$` anchors each branch separately. Use
`^(a|b)$` to anchor both ends. A zero-width match selects a line and emits
no span. At each earliest start keep the greatest accepting end across
all alternatives, then resume there after a nonempty match.

Escape a backslash or one of `.^$*+?()[]{}|` with a backslash for a literal.
In brackets a leading caret negates, an initial closing bracket represents
itself and a hyphen is literal at either edge. Brackets exclude backslashes,
ordinary nested opening brackets and hyphen range endpoints.
Patterns have no backreferences or multiline expressions.

Nesting stops at 16 groups and the expanded graph at 2048 states including
accept. The postorder syntax tree gives a capped expansion count and minimum
length before any graph is built. Arena handles join fragment exits to
entries. An append-only builder freezes into owned transition arrays. A
worklist marks each reachable state once per closure, even for nullable loops.

## Streaming output

Use another first line to select the operation. `count` prints only a decimal
selected-line count and LF. `extract` prints each nonempty match and LF.
`literal` and `template` take an extra LF-terminated field of up to 256 bytes
after the pattern. The former substitutes that field verbatim. In the latter
each `&` inserts the whole match, `\&` inserts an ampersand and `\\` a
backslash. Other escapes fail. Both write just the rewritten log with its
original LF bytes. Earlier output may already have been written on error.

```sh
printf 'template\na|aa\n<&>\naaa\n\naa' | nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/spangrep/main.vva --engine interpreter --grant input --grant out --grant threads=1
```

For deterministic split checks the `frames` driver takes an LF-terminated
length and a decimal split offset on the next line, then an ordinary request
including mode and exactly that many log bytes. It passes two borrowed
pieces to the same line reader. End the sequence with an empty length line.
This driver limits each log to 32768 bytes. Responses concatenate in request
order without separators. Ordinary streams have no overall log size field.

## Reuse and batch execution

The `stats` mode takes a cache capacity line after the pattern. It emits
the find records followed by one diagnostic record. Capacities are decimal
from 0 (off) through 128 entries. Ordinary modes use 32. A miss in a full
cache executes the same transition without replacing an entry. The key
includes the ordered list of active consuming states, the byte and whether
it is the last byte of this line. A hash collision requires full equality.
Acceptance before the byte is handled separately.

After more than two line lengths of forward steps, the next attempted
start builds a temporary reverse index when the budget allows.
One bit per state at each byte boundary records whether a path leads to
acceptance. The reverse walk honors both anchors and uses the same class
predicates.
It can rule out attempts and continuations. Forward search still decides
the longest accepting end.

The `batch` header has five LF-terminated fields in order.

1. `batch`
2. First expression
3. Second expression
4. Cache capacity per expression and block
5. Replacement template shared by both expressions

Then send the log to EOF. For example, from the repository root run

```sh
{ printf 'batch\na|aa\n[a-z]+$\n32\n[&]\n'; cat examples/programs/spangrep/demo.log; } | nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/spangrep/main.vva --engine native --grant input --grant out --grant threads=2
```

Blocks hold up to eight lines. Each line produces records for pattern 1
then pattern 2. Each group starts with `P:id:line`, includes the usual
selection and match records, and ends with `R:rewritten-line` plus LF,
even for an unterminated last input line. Only the standalone replacement
modes stream raw output. After the last block, each pattern gets two totals.

- `T:id:selected-lines:nonempty-matches:matched-bytes`
- `D:id:states:hits:misses:stored:bypassed:guided-lines`

The single-pattern diagnostic uses id 1. Misses equal stored entries plus
uncached steps. The batch sums insertions across blocks. Guided lines count
reverse indexes built. The limits apply per expression. Diagnostics use
zero-based offsets into the pattern, template, header field or log in error.
Malformed framing ends the request stream. A search error in a length-framed
log allows the next frame to run.

## Implementation and checks

The stream entry uses stdin (`input`), stdout (`out`) and `threads` with a
positive width. [Paired calls](../../../docs/language.md#paired-calls) use
two concrete scans of the same frozen block. Each scan owns its cache and
returns a vector of per-line results with nested vectors of borrowed byte
slices. The scans release their caches before returning. The parent computes
totals over iterators, calls the stored replacement closure, then clears the
block. The boxed closure captures the owned parsed template. No erased call
or capability enters a scan.

The Python 3.10+ harness requires GNU grep and the selected compiler. It
caches emitted valvalia IR under `target/spangrep` by compiler digest,
absolute entry path and source digest. Run one check at a time.
For the shared grammar it runs C-locale `grep -aEnbo` and `grep -aEn`
independently and splices replacements from reported offsets. The
[pattern list](patterns.txt) is tested against all 31 lines of length
zero through four over a and b. Use `--through N` for all stages up to N. Use `--stage N` for only N plus
the frozen checks expr.0 (aa), expr.11 (empty input) and expr.16 (bad range).
Stage 27 checks exact case IDs and rejects a missing boundary case.

| Through | Added checks |
| --- | --- |
| 1 | Literals, brackets, offsets, selection and malformed patterns |
| 2 | Expressions, limits, first-end mutant and arena controls |
| 3 | Fragment boundaries, extraction, counting and replacement |
| 4 | Cache counters, reverse pass, line and frame limits, ordered paired output at widths 1 and 2 |
| 5 | Sorted directories, binary framing, quotas and refusal of links |
| 6 | Long lines, split inputs and reverse index fallback |
| 7 | Pattern sets, overlapping edits, tie mutant and authority control |
| 8 | ASCII bracket classes, exact counts and unbounded repetition |
| 9 | Numbered capture histories and replacement references |
| 10 | Piece Text scripts, saved bytes, tie mutant and undo |
| 11 | Include and exclude precedence |
| 12 | Held pages and replay at widths 1 and 2 |
| 13 | Directory export, sibling names and late refusal |
| 14 | Exact ticket replay and stale sources |
| 15 | Work slicing and changed-file refusal at a pause |
| 16 | Borrowed captures, segmented views and the reset mutant |
| 17 | Joined context against GNU grep |
| 18 | Per-pattern path policies and changed filters |
| 19 | Serial and paired file budgets, including late failure |
| 20 | Configurable record ceiling and captures across the old limit |
| 21 | NUL framing and GNU grep binary offsets |
| 22 | Process interruption, checkpoint contention and modeled loss |
| 23 | Exact plans, expansions and second-file replacement |
| 24 | Piece Text undo, redo and revision refusal |
| 25 | Reverse cursors and bounded match retention |
| 26 | Resumable ordered union against separate searches |
| 27 | Focused and full inventories with a missing-case control |
| 28 | Restart inside a record with active states and captures |
| 29 | Winner identity, forward and reverse cuts and the lost-ID mutant |
| 30 | Direct slice array, NUL and authority |
| 31 | One generic selection library with Piece Text |
| 32 | Stored file priority closures |
| 33 | Stored borrowed iterators and exhaustion |
| 34 | Pattern and checkpoint errors in review |
| 35 | Shared record groups, context and native task observation |
| 36 | Foreign token construction and fresh bytes |
| 37 | Static and dynamic span contracts |
| 38 | Retained editor histories and stale second version |
| 39 | Interrupted review, reordered plans and prefix revalidation |
| 40 | Selected winner ordinals and zero-width edits |
| 41 | Approve directional pages after reopening a review |
| 42 | Per-expression restart and lost pending winner |
| 43 | Reopened pages and stale later document |
| 44 | Borrow capture slices after dropping per-expression hit lists |
| 45 | Check callable selection and sealed result transfer across modules |
| 46 | Exercise path-specific exits and reuse the record buffer |
| 47 | Order replacements and insertions with Piece Text Located keys |
| 48 | Keep a lazy cursor across joined batches and convert a late error |
| 49 | Share automata across record partitions and merge absolute hits |
| 50 | Measure exact union answers at four and forty records |
| 51 | Separate stepping, merging, reverse paging and capture times |
| 52 | Isolate failed-prefix retries in a single-operation timing pair |
| 53 | Test reverse feasibility on partial and successful runs at both scales |
| 54 | Cross-check peak memory with GNU time and an empty record set |

Changing the accepting update to return immediately in a scratch copy
must produce spans [0,1) and [1,2) for `a|aa` on `aa` LF. The unchanged
oracle requires [0,2) with the same selected line. The
[arena twin](brand.vva) runs the product linker, then a one-argument change
in scratch must get `E_BRAND` for a foreign destination. The compiler checks
arena provenance. Selecting the longest end remains a matching rule.

## Directory search

The separate [directory entry](forest.vva) adds the read-only grant
`root`. Give it a stable tree of regular ASCII files with UTF-8 names.

```sh
p=examples/programs/spangrep
printf 'tree\na.\n' | nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/forest.vva" --engine native --grant root="$p/sample" --grant input --grant out --grant threads=1
```

The two input lines are the operation and expression. Files come in unsigned
byte order of full relative paths. Each starts with `F:length:path` and LF.
Read the exact byte length, even across LF. Each file restarts line numbers
at 1 and offsets at 0, with the usual S and C records. Match records use
`M:line:start:end:length:bytes` and LF, counting bytes from the final colon.
The walker checks at most 128 entries (including directories), 8 nested
directories, 256 path bytes and 262144 retained file bytes. Each list call
allocates the names of one directory before the entry check. Reading probes
one extra byte at the quota. An inaccessible or nonregular entry including
a link stops the walk with its one-based sorted depth-first entry number.
All file reads finish before scanning. Content errors may follow prior output.
Stage 5 checks sibling order, framing, quotas, refusals and GNU grep per file.

## Chunk and reverse budgets

Stage 6 reads each record into a chain of 1024-byte chunks, freezing once
at LF or EOF for contiguous borrowed slices. During this copy both stores
can be live. The line limit is independent of the chunk width. A reverse
index uses 8 × (length + 1) × ceil(states / 64) payload bytes. The default
budget per search is 1048576. The incoming edges and work queues are
bounded separately by the graph limit. An oversized table is skipped
before allocation. Forward search alone can take quadratic time.

The stdin operation "tune" takes the same fields as stats, followed by two
decimal lines for chunk width (1 through 16384) and reverse byte budget
(0 through 9999999999). Zero disables indexing. Its output follows stats.

## Ordered pattern files

Run the [sample declarations](rules.txt) over the example tree.

```sh
p=examples/programs/spangrep
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/forest.vva" --engine native --grant root="$p/sample" --grant input --grant out --grant threads=2 <"$p/rules.txt"
```

Use an LF-terminated field for each item. Send `set`, cache size per
expression (0–128), chunk width, expression count (1–16), then triples
of unique name (1–32 bytes), pattern and literal replacement (0–256 bytes).
All declarations compile before any search output. A repeated pattern with another
name has its own cache. IDs start at 1 in declaration order.

- `N:id:length:name` precedes the files. Each F record starts a file.
- In line then ID order, `S:id:line` signals selection. Every nonempty hit
  follows as `M:id:line:start:end:length:bytes`.
- Each line ends with zero or more `W:id:start:end:length:replacement`
  records in snapshot order. Merge the independent nonoverlapping grep
  streams by earliest start, greatest end, then lowest ID. Discard hits
  overlapping a winner. No zero-width edit is produced.
- `T:id:selected-lines:matches:matched-bytes` ends each file for each ID.

Two concrete calls divide the expressions over a frozen eight-line block.
The generic [collector](collector.vva) sends borrowed records to an
in-memory sink after the join. Stage 7 also checks the [writer twin](authority.vva)
and reverses only the ID tie in scratch. Widths 1 and 2 test deterministic
results. A Threads grant permits scheduling and gives no evidence of overlap.

## C-locale expressions

Stage 8 supports the twelve ASCII classes inside brackets, for example
[[:digit:]] and [^[:alnum:]_]. The names are alnum, alpha, blank, cntrl,
digit, graph, lower, print, punct, space, upper and xdigit. They may mix
with literal bytes and ranges but cannot serve as range endpoints. An
unknown name reports class-name at its first byte. A missing inner
terminator reports class-end at the nested opening bracket.

An exact count repeats its operand that many times. Omitting the upper
bound after a comma allows more repetitions. A zero exact count compiles
to a jump. For an unbounded positive count, only the last required copy
loops. Expansion accounting precedes graph allocation. Nullable bodies
can loop without consuming input, so closure visits each state once per
boundary. Escape both braces to match a literal count.

## Captures

Change the set operation to `capture`. Each opening parenthesis
numbers a group from 1 to 9 in source order. Open and close instructions
each cost one extra state per expanded group. In a replacement, `\0` inserts
the whole hit. Use `\1` through `\9` for a group and `\\` for a backslash.
All other escapes and undeclared numbers fail at the backslash before
the first file, even for rules that never win. Ampersands are literal.

Every M record is followed by one G record per group, in number order.
The fields are G, rule ID, whole start, group number and either a hyphen
for absence or start, end, byte length and exact bytes, separated by
colons. Matched empty groups have equal endpoints. Both absence and an
empty group expand to zero bytes.

The engine replays the exact chosen span independently of its transition
cache. In source order try left alternatives first and repetition before
exit. The first history to reach a state at a boundary wins. Tags never
affect suffix feasibility. Skip a cycle returning to that same state and
boundary, even if it writes tags. A repeated group retains its last
completed participation. Stage 9 compares unambiguous edits with GNU sed
-E and exhausts small competing decompositions of runs of a's.

## Piece Text transaction

Use the [editor request](piece.txt) with the directory entry. Give the
operation `piece`, a UTF-8 basename (1–256 bytes without CR, LF, NUL or
slash, excluding dot and dot-dot), then the cache, chunk, count and
declaration fields from capture. In this mode each file uses a separate request.
The source must remain unchanged through the editor's read. Reserve
the `E:` prefix for diagnostics when automating single-file requests.
A filename alone can look like an error if its name starts with `E:`.

After validation, stdout contains the filename line, then a batch line
with a space-separated list of start, end and x-prefixed hex triples.
All coordinates refer to the same file snapshot. With no edits only
the filename is written. A refusal writes only an E record. Check for
success before forwarding output. Only ASCII text and substitutions
are supported. No endpoint may split CRLF. Allow 65536 bytes before
and after, 131072 inserted bytes, 1048576 script bytes including LF,
and the normal per-line limit. Reserve room for any appended commands.

Stage 10 exports Piece Text revision
f80a831ffd84ffffd2f04de14cd9644b58bacb57 with git archive including
LICENSE and NOTICE under target. The check needs that local Git object,
tar, GNU sed and GNU grep. The peer receives read-only source, a separate
writable dest, input and out. The check appends export, save to a fresh
name, then undo and export for a changed file. It verifies every reply,
saved bytes and the original file, including both tie-break versions.

To export, apply, save and undo the sample with the pinned peer, run
the following from the repository root. The source and destination
directories stay separate. The last export shows the restored bytes.

```sh
set -eu
p=examples/programs/spangrep
mkdir -p target
work=$(mktemp -d target/spangrep-demo.XXXXXX)
mkdir "$work/dest"
peer=f80a831ffd84ffffd2f04de14cd9644b58bacb57
git archive "$peer" examples/programs/piecetext LICENSE NOTICE > "$work/peer.tar"
tar -xf "$work/peer.tar" -C "$work"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/forest.vva" --engine native \
    --grant root="$p/sample" --grant input --grant out --grant threads=2 \
    <"$p/piece.txt" >"$work/script"
test "$(head -n 1 "$work/script")" = example.log
printf 'export\nsave edited\nundo\nexport\n' >>"$work/script"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$work/examples/programs/piecetext/main.vva" \
    --engine native --grant source="$p/sample" --grant dest="$work/dest" \
    --grant input --grant out <"$work/script"
cat "$work/dest/edited"
```

## File filters

The `filter` operation reads an include list, then an exclude list, then
the same cache, chunk, count and declaration fields as capture. Each list
starts with its decimal count (0–16), followed by that many LF-terminated
byte globs (up to 256 bytes each). Match the full relative path. A star
matches any number of bytes and a question mark matches one, including
slashes. Backslash quotes the next byte. Case is significant.

Any exclude wins. With no includes, accept all remaining files. Otherwise
require at least one include. Walk all directories and check entry kinds
before filtering. Only accepted regular files consume the read budget.
Stage 11 checks order, overlap, escaped wildcards, refusal of an excluded
link and skipping an oversized excluded file.

## Resuming within a held search

Use `pages` instead of `filter` with the same filters and capture rules. The
engine reads the file set once, reports the N records then H:total and
accepts pairs of decimal lines, a zero-based file index and a page size
(1–128 files). An empty index line ends the session. For each request it
returns the complete F through T results for each file, then P:start:next:total.
Use next for the following request. An index equal to total returns no
files. Repeating a position replays the same bytes, including after a
directory entry changes. A failed request ends the session without a P
record. Positions are valid only in this invocation.

Stage 12 replaces entries between requests on a private tree, retries a
page, seeks back to zero and compares each result against the original
input copies at both worker widths. The input tree must remain stable
until the held set is complete. Enumeration is not an atomic filesystem
snapshot.

## Directory transactions

Use `bundle` with the fields of filter. The [example](bundle.txt)
searches the sample tree for log files and uses a capture in a rewrite.

```sh
p=examples/programs/spangrep
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/forest.vva" --engine native \
    --grant root="$p/sample" --grant input --grant out --grant threads=2 <"$p/bundle.txt"
```

The first line is `L:file-count:script-bytes`. Then each file produces
`B:path-length:script-length:` followed immediately by the exact path
bytes and script bytes. The final LF belongs to the script. A script
starts with the basename. For each packet grant the editor that file's
parent directory as source and a fresh output directory as dest.
Preserve the input tree until all peers have read their files.

Each file uses the Piece Text limits above. Exclude names with
CR or LF in their basename. All scripts together can occupy 2097152 bytes.
A script error stops publication with a single
`E:file:index:path-length:path:operation:offset` record. The index starts
at 1 in filtered path order. A basename error uses the byte offset in the
relative path. Validation covers the entire bundle. Applying the scripts
still creates an independent transaction per file. Stage 13 feeds the
framed scripts to the editor after searching at both worker widths and
checks that a bad last file leaks no earlier script.

## Saved file positions

Run the [ticket fixture](ticket.txt) with the directory entry.

```sh
p=examples/programs/spangrep
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/forest.vva" --engine native --grant root="$p/sample" --grant input --grant out --grant threads=1 <"$p/ticket.txt"
```

Use LF after the mode `ticket` and page size. Then send two blobs. Each
blob is its decimal length, LF and that many raw bytes. Send the filter
request without its mode (up to 20000 bytes), then the previous ticket
(up to 320000 bytes, empty to start). The reply is a page without N or H,
then K, a colon and a ticket blob. Store only complete tickets privately.
SG1 tickets contain the next index, declaration blob and alternating path
and content blobs of the entire filtered snapshot. Replay compares the
canonical bytes before any page output. A mismatch gives E:stale:index.
This checks exact content, including earlier files. It assumes a trusted
ticket store and stable enumeration. Indexes are seekable and unsigned.

## Work slices

Except for checkpoint.vva, the modes below use forest.vva with the same
grants as the ticket example. Numbers are unsigned decimal with at most
ten digits. Inputs use LF after each field except raw blob payloads.

The directory mode `walk` reads one capture expression and a positive work
allowance, each followed by LF. It searches for nonempty spans only. After
each F header it reports M:line:start:end and participating G:id:start:end
using absolute offsets. A pause P:file-index:line:start:position:work gives
the zero-based file index, one-based line, line-relative candidate and
next byte, and cumulative work. Supply another positive allowance to resume.
The program reopens and compares the entire tree before continuing.
E:stale:work ends the session on change. D:work completes the scan.

Each unit is one byte transition of the full active state set. The
[stride scanner](stride.vva) saves both the set and its best accepting
end. It never uses the reverse table. The charge excludes initial closures,
line reads, revalidation and capture replay. It bounds forward transitions,
not elapsed time. Up to ten decimal digits per allowance.

## Borrowed windows

Send `windows`, segment width and capture pattern as three LF-terminated
fields to the directory entry. Zero uses one flat view. Widths 1–16384
split each record into views. Each F header precedes nonempty hits.
R:id:start:end:length:context-length: is followed by the exact capture,
its context and LF. Group 0 is the whole hit. Only participating groups
follow. Context extends one byte each way inside the record. The limit
is one million forward transitions per record. E:work gives the absolute
next byte. A record and all its fragments are released together.

## Line context

Directory mode `context` takes three lines after the mode. Supply the
number of lines before and after (each 0–1024), then the expression.
Within each F frame, selected lines use a decimal line number and colon,
neighbors a number and hyphen. Both include the line bytes and LF.
Separate groups with two hyphens and LF only across a gap. Half-open
ranges meeting exactly at an endpoint form one group. This mode retains
all rows of one bounded file at a time, including empty rows.

## Per-pattern paths

Use directory mode `policy`, the number of policies (1–16), one include
and exclude list pair per policy, then the capture declaration fields
starting at cache capacity. The counts must agree. Each stored predicate
owns its parsed globs. A path with at least one enabled expression gets
one F header, then I:id and tree search records for each enabled ID in
declaration order. The tree byte quota covers even disabled files here.
The ticket operation uses one shared filter and binds its original bytes,
including changes leaving the same selected names.

## File pairs

The directory modes `pairs` and `serial` take a decimal forward transition
budget per file, then the fields of filter. Both use the work scanner
without a cache and ordinary LF line chunks. Each sorted path gets an F
header, W:id:start:end per winning edit, then B, a colon and a script blob.
No records are published until every script passes the bundle limits.
E:work-file:index names the first exhausted file, starting at 1. Each
worker owns its rows and returns them at the join. Only the parent calls
the format closures. No channel or independently scheduled service
participates. Widths 1 and 2 exercise scheduling permission only.

## Longer bounded records

Directory mode `long` inserts a record limit (0–262144) between width
and expression. It emits L:base:end before each record, excluding the
delimiter. An empty file has no records. Each LF completes one, including
an empty record, and a final nonempty suffix needs no LF. Both window
modes now borrow their pieces directly from held file storage. A piece
starts every width bytes within a record. Metadata uses one slice per
piece. The first excess byte gives E:line with its absolute offset.
The windows mode keeps its 16384-byte line ceiling.

## Zero-delimited input

Directory mode `nul` has the same width, length limit and pattern fields
as long mode. NUL ends a record. LF is ordinary record data. Each path is
framed as F, a colon, UTF-8 path bytes and a NUL. L and R retain their
ordinary format. Read the byte counts of both R payloads before consuming
the final LF. Offsets include all prior separators. ASCII rules still
apply. Use GNU grep with -az on common expressions to compare hits.

## Durable record checkpoints

Use a private, trusted, local Linux state directory, separate from the
regular source tree and config directory. All writers must cooperate.
The [checkpoint entry](checkpoint.vva) reads one expression with a final LF
from config/pattern and accepts three LF-terminated decimal fields. Supply
the expected generation (initially 0), a record count (1–262144, or 0 to
replay the last reply) and barrier flag 0. For example, run from the root.

```sh
p=examples/programs/spangrep
mkdir -p target
work=$(mktemp -d target/span-state.XXXXXX)
mkdir "$work/config" "$work/state"
printf 'ab\n' >"$work/config/pattern"
for generation in 0 1; do
    printf '%s\n1\n0\n' "$generation" | nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/checkpoint.vva" --engine native --grant root="$p/sample" --grant config="$work/config" --grant state="$work/state" --grant input --grant out
done
```

C:generation:file-index:offset:work precedes M:file-index:start:end records
for the committed page. Indices start at zero. The next cursor points to a
record boundary or file count at EOF. Reaching EOF again leaves generation
unchanged. A wrong generation reports the current generation. After a lost
reply request count zero at that generation. Deduplicate by generation.
The scan keeps exact pattern, paths and bytes with the last reply (1 MiB
maximum) and cumulative work. A changed snapshot or expression is stale.
Each LF record may use up to the whole tree byte quota and one million
transitions. Change to a fresh state directory to start another scan.

Writers hold a nonblocking exclusive advisory lock on writer, discard
leftover pending, write a private pending file, sync it, atomically rename
to scan and sync the directory. Never remove writer during use. With atomic
same-directory rename and reliable file and directory fsync, a process
restart sees the new generation from rename onward. Loss of unsynced
directory entries may retain the old generation until directory sync.
A failed directory sync reports uncertain, requiring inspection and a
successful sync before relying on durability. Stable source trees and
trusted state are assumptions. No filesystem-wide transaction is provided.
For interruption tests flag 1 emits locked, written, synced, renamed and
committed lines at reached steps and waits for a go line at each. The
checker kills only its private processes and models unsynced loss separately.

## Multi-file review

Use directory mode `review` followed by a declaration blob as for ticket,
a file count and one decimal caller revision per selected path in byte
order. These are caller assertions, independent of file timestamps.
Numbers end with LF. The reply is V, a colon and a private plan blob.
The SG3 line precedes a blob holding the declaration blob and every
selected path and file as alternating blobs. The file count follows,
then per file a path blob, version and change count. Each change has
rule ID, absolute start and end, original blob and expansion blob. Limit
the plan to 4 MiB and each file to one million forward transitions.
Ordinary paired script limits also apply.

Send the same fields under `accept`. H and LF indicate that the first
snapshot and plan are ready. Send the review blob alone. Exact comparison
and a second held read precede all script frames. A plan mismatch,
changed tree or other rejection yields no script. Successful output
uses the pairs format. Keep inputs stable after validation. The protocol
only validates a whole batch for export. Applying separate scripts
cannot guarantee an atomic multi-file commit.

## Editor round trips

Use `apply` in place of accept for newly opened Piece Text documents.
Each revision must be zero or E:revision identifies the first incompatible
file (starting at 1). This mode emits verified scripts for the pinned peer.
It adds export after the single batch, then undo, export, redo 1 and export.
Unchanged documents get only export. Script and bundle caps include these
commands. Feed the B blobs to separate peer invocations as for bundle with
one source parent and a fresh destination per file. Files must remain equal
to the accepted snapshot until opened. The scripts do not save to disk.

## Previous matches

Directory mode `reverse` takes five lines. Supply a sorted zero-based file
index, exclusive byte end, result count (1–1024), work allowance and
expression. M:file:start:end records come newest first, followed by D:work.
Search earlier files and the cursor file in forward order with the normal
line bound. Retain the last requested number of hits ending at or before
the cursor. A crossing match is omitted and the cursor never becomes an
artificial end anchor. Use the oldest returned file and start as the next
cursor. This rescans the prefix and stores only a bounded ring of results.
Insufficient work returns E:work:allowance without any matches.

## Resumable pattern union

The directory mode `union` takes filter and capture declaration fields,
then the same positive work allowances as walk. Pauses add a one-based
pattern ID between line and candidate start. After a complete record the
program emits every M:id:start:end, including duplicates and overlaps
between different expressions. Each expression still chooses nonoverlapping
spans. Sort by start, decreasing end and increasing ID. This mode retains
up to 16 match streams for one line, revalidates selected files after each
pause and reports total forward work with D. It emits no edits.

## In-record checkpoints

With the same checkpoint command, use flag 2 (3 with barriers) and a fresh
state directory. The count now buys byte transitions, up to 262144 per call.
Zero replays. SG4 keeps the ordered active instructions, candidate, next
byte and best nonempty end inside the current record. Capture expressions
are enabled. Participating groups follow each M as G:id:start:end. Offset
stays at the record start while paused. Generation stops at 9999999999.
Use smaller pages if the reply exceeds 1 MiB. Trust state contents and
keep the same build. Publication and recovery assumptions are as for SG2.

## Winner pages

Run the [two-direction example](pages.txt) from the repository root.

```sh
p=examples/programs/spangrep
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/search.vva" --engine native --grant input --grant out --grant threads=1 <"$p/pages.txt"
```

The search entry takes pages, the capture declarations (cache and chunk
fields validated but unused), and one blob of up to 16384 ASCII bytes
without LF. Follow with a request count (0–1024) and triples of direction
(0 forward or 1 reverse), skipped winners and requested count (0–16385).
All numbers use decimal lines. Search each expression as for union, also
keeping empty matches and advancing one byte after each. Use earliest
start, longest span, then lowest ID. Skip overlaps and ties at an empty
winner. Reverse these same winners for backward requests. The table lives
for this session. One million transitions total are available before
E:work:id. E:page reports an invalid skip or request.

M:id:start:end precedes each hit. Participating captures use G:id:start:end:
then a blob. R: and a blob give the expansion. P:next:total ends each page.
Use next as the next skip in the same direction. A terminal empty hit counts.

The framed entry borrows exactly two slices in a fixed array. Checkpoint
30 tries all cuts of a three-byte record containing NUL. The collector
keeps Record in its method argument and an empty authority ceiling.
Removing the abstract promise or writing through a helper fails the check.
Unequal byte-string branches in editor.vva still need explicit slice views.

## Shared selection

Replace pages with select and omit page requests for W and S rows
(tag, rule ID, start and end separated by colons). Winners precede
skipped candidates. [Selection](selection.vva) accepts candidates sorted
by increasing start, then preferred order. Adjacent ranges can win.
An insertion excludes the same start. Run `--stage 31` on each engine
to extract Piece Text 39e9c47352ddeb30a131479a9ec8779124b307f6 with LICENSE
and NOTICE and build the [adapter](peer/adapter.vva) under its module root.
It reads a record then ID-prefixed edit commands on stdin, applies the
selected edits with Piece Text and writes decisions and exported hex to
stdout. This test entry assumes well-formed ordered fixtures. The older
Piece Text pin remains in use for the original script checks.

The rank operation replaces the page requests with two filters as for
filter, then a path count (0–128) and LF-terminated paths up to 256 bytes.
It tests the same record at each path. L rows prefer lower IDs and H rows
prefer higher IDs on equal spans. D ends a path. The stored closures own
the parsed file rules and the tie direction. No file grant is needed.

Use scan with a step count (0–32774) and one direction per step instead
of page requests. Two independent iterators borrow the winners. Each
step returns M:id:start:end or D on exhaustion. A zero-width winner
consumes one step even at the end of an empty record.

## Record review

Search mode offer reads a blob of capture declarations (without mode,
at most 20000 bytes), then 1–4 documents. Supply the count then each
positive increasing ID, version and single-record blob. V: and a private
SG5 blob bind exact declarations, canonical decimal document fields, all
source bytes and the batch blob. Mode verify takes the same fields then
the returned blob. Exact agreement releases the batch. B:id:version:count
introduces each document's M, G and R rows. Limit 64 edits per document,
1 MiB of rows and 1200000 token bytes. Errors emit only E:reason:rule:offset.
Pattern IDs start at one. Other faults use rule zero. A stale offset is the
first differing byte of the token. This protocol assumes trusted callers.

Search mode groups takes capture declarations and a blob of up to 65536
ASCII bytes split at LF. Each half of the record table gets one million
transitions. Workers share the input and patterns and update separate
output slices. The parent merges touching one-line context bands.
C:first:end gives a zero-based half-open row interval. L:index:base:hits
precedes the row and LF, then its M, G and R rows with record-local offsets.
Checkpoint 35 checks grants threads=1 and threads=2 and uses Linux procfs
to observe a second task in the private width-two native executable.
The runtime can fall back to serial scheduling. No speedup is assumed.

Mode release takes verify's fields followed by the freshly read document
count and heads (ID, version and blob for each). The script writer receives
a [sealed token](proposal.vva) only after exact review comparison. Its apply
method consumes the token and compares all versions and bytes before
returning any batch. A stale second document gives E:fresh:0:2 for ID 2.
The caller supplies fresh reads and keeps source data stable through use.

Selection computes width under a begin ≤ end precondition and a result
equal to end minus begin postcondition. This determines whether to advance
past an empty winner. Stage 37 checks a statically reversed call and both
dynamic failure sites in scratch. Reversed spans supplied to the selection
library itself are skipped before the width call.

Mode multi takes the same fields as release and emits one Piece Text
multi command including exact document versions. Edited records exclude
CR so byte offsets are UTF-16 columns on line zero. Insertions must be
ASCII and the command fits in 1 MiB. Omit documents without hits and
reject an empty command. The editor enforces its own budgets. Stage 38
opens two buffers at the shared pin, builds revisions 1 and 2, and checks
both family histories after success and after a later version conflict.
Keep the workspace stable between review and use. The editor checks
versions in that workspace. There is no disk transaction.

Use pause on offer fields with at least two documents and a first document
with winners. K: carries a private SG6 blob after rendering those winners.
In a new process retry takes the offer fields followed by that blob. It
compares the complete plan and all heads, retains the first document's
rows and scans the rest. Reordering two tied patterns makes the checkpoint
stale. Keep the blob intact. A damaged prefix can alter the returned V:
offer, which verify, release and multi independently regenerate before
acceptance. This is a caller-managed stop between documents. The separate
SG4 walk tests interruption around a filesystem rename.

Mode picked inserts a count (1–256) and strictly increasing one-based
winner ordinals between the original heads and the SG5 blob in multi.
Count across documents in review order. A borrowed cursor consumes
the list as each winner is rendered. Omitted winners stay in the review
and never promote overlapping candidates. All heads still need fresh
comparison. Duplicate, decreasing or missing ordinals reject the command.
Stage 40 applies a zero-width insertion in one buffer and a selected
capture replacement in the other.

Mode pagepick takes one pages triple per document in place of the
picked list. Each triple addresses that document alone. Counts stop at
the last available winner. The editor always gets changes in source
order, even for a reverse page. The [example](pagepick.txt) omits the
last empty match in the first buffer and keeps the middle winner in the
second. Stage 41 checks the fixture against a pause and retry and runs
the resulting command in Piece Text.

```sh
p=examples/programs/spangrep
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/search.vva" --engine native --grant input --grant out --grant threads=1 <"$p/pagepick.txt"
```

## Checkpoint an ordered union

Use search mode cut with offer fields and a decimal transition allowance
per expression (0–1000000). The first record shares its million transitions
across the cut and restart. K: returns a private SG7 blob up to 1 MiB.
It binds the complete SG5 header, ordered active lists, start, position,
optional best end and remaining budget. Each completed start retains its
longest hit with the lowest matching rule ID. Empty matches include end
zero. A finished expression has an empty state.

Use resume with the same offer fields and the SG7 blob in a new process.
The first record continues from those lists and later records run normally.
The result is a V: offer. A changed header gives E:stale:0:offset.
Keep the checkpoint intact with the same build in trusted storage.
This is a clean process stop. Only a newly recomputed review can approve
edits. Run the cut, losing-candidate mutant and passing control with
python3 -B examples/programs/spangrep/check.py interpreter --stage 42.

Use repage with resume fields followed by a page request count and
triples as for pages. Only the first record is displayed. A bad later
request can follow already emitted pages. To apply edits, take the V:
blob from resume into pagepick and supply fresh heads. The complete
review is recomputed before release, including unselected records.
Run this two-engine demo from the repository root to save a checkpoint,
read it in another process, page in both directions and test the selected
edits in Piece Text. A changed second file must leave the first untouched.

~~~sh
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B examples/programs/spangrep/check.py "$engine" --stage 43
done
~~~

## Selection checks

Use --stage 44 through --stage 46 individually to exercise borrowed
captures, sealed results and loop exits. The loop keeps the inner map,
infers the collection region and reads retained data after dropping the
index. Concrete selection and explicit matching transfer the result.
Dropping the data first, opening the sealed representation or clearing
the buffer before the last read must fail.

Run --stage 47 with Piece Text commit
5a1af8888694843e57774fca76be1e18064cd9ab available in Git. The checker
exports the peer program, LICENSE and NOTICE into private scratch, verifies
the staged files byte for byte and calls ordered.vva from controls/order.vva
with stdout only. Pattern priority decides the winner before editing.
Equal insertions keep their submission order at a shared seam.

Check 48 keeps a lazy Located iterator across requests. It rejects a bad
associated key, converts a late range error and checks exhaustion.
Check 49 stages controls/records.vva in place of the search entry's main
function. It runs the ordinary scanner with a shared rule table and two
disjoint output slices. The fixture takes only complete ASCII lines,
at most 65536 input bytes and one million transitions per half. The
native task observation requires Linux procfs. Use the driver to supply
input, out and threads grants at widths 1 and 2.

Check 50 uses the same entry at width 1 with seed 422030, four records
and ten copies of that block. Sample zero warms each size. Three more
samples compare all absolute matches with the independent byte model.
Each line of sample output ends with wall seconds and peak KiB from
wait4. Interpreter execution includes IR loading and checking. Native
building is separate from running the resulting executable.

For --stage 51 the driver separates stream generation at the single
ordering call in scan_bytes. The input and out grants are joined by
clock. For each of four passes, phase rows list a clock-only interval,
stepping, merging and selection, reverse indexing and copying, capture
replay (all nanoseconds summed over records), then forward transitions.
Input parsing, pattern construction, output and answer checks are
outside the phase timers. All four passes check every hit and group.
Discard the first pass when comparing medians.

Check 52 compares one-byte restart with skipping the failed run in a
specialized a+b search. The latter only applies to this pattern.

Use --stage 53 to test a general reverse feasibility filter in a scratch
copy of the scan, on flat windows only. Its cost includes constructing
the reverse table after more than two line lengths of failed work.
It omits impossible starts, which changes the transition count and
would change checkpoint timing. The program retains ordinary stepping.

Run --stage 54 on Linux with GNU time at /usr/bin/time for a second
memory measurement. The wait4 peak in 50 can include the Python
driver's resident memory before exec. Start each engine through the
smaller launcher on the same inputs, including an empty-record-set
control. The three final numbers are peak KiB, minor faults and major
faults. A zero peak does not mean that the process used no memory.
