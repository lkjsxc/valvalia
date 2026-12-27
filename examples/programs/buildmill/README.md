# Build Mill

Run from the repository root with VALVALIA_COMPILER pointing to valvalia.
The cumulative checks use Python 3, GNU Make, Git and private Linux
loopback and worker fixtures. The cc -MMD comparison runs when cc is
available. For a busy host set VALVALIA_MILL_TEST_SECONDS=240 in the
environment to raise the per-invocation harness timeout.

```sh
b=examples/programs/buildmill
mkdir -p target
work=$(mktemp -d "$PWD/target/mill.XXXXXXXX")
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/main.vva" --engine interpreter \
  --grant src="$PWD/$b/fixtures/src" --grant work="$work" --grant input --grant out < "$b/fixtures/demo"
nice -n 19 ionice -c 3 python3 -B "$b/check.py" interpreter --through 51
nice -n 19 ionice -c 3 python3 -B "$b/check.py" native --through 51
```

The [demo](fixtures/demo) builds a diamond. Stdin is UTF-8, at most 65536 bytes.
Start with `build GOAL` or `dry GOAL`. A comma-separated list selects the union
of the named closures once. A star selects everything. Separate up to eight
manifests with a line containing only `%%`, as in the [batch](fixtures/batch).
Each gets a fresh snapshot and one result. The total stdin bound still applies.
Each subsequent line is `NAME OUTPUT RECIPE OPTION INPUT...` split on ASCII
whitespace. Names and outputs are unique basenames of 1–48 ASCII letters,
digits, periods, hyphens or underscores, excluding dot and dot-dot.
Use @NAME for target results and slash-separated components relative to
the stable read-only source root for files (128 bytes maximum).
All target references and cycles are checked. Only selected sources are read.
Among ready targets the smallest name in byte order runs first.

- `copy -` takes one input.
- `join HEX` inserts a separator of up to 32 bytes in lowercase hex, or - for empty.
- `archive -` prefixes each item with its two-byte little-endian length.

Limits are 128 targets, 1–64 inputs per recipe, 64 distinct sources of up to
2 KiB each, 64 KiB total source and 16 KiB per output. Order and repeats matter.
A dry run computes proposed bytes in memory. Stdout records actions and generation,
or `error OP POSITION` with one-based declaration number or zero for global errors.

Use a separate empty private work root. A permanent file named `writer`
serializes publishers with a nonblocking exclusive lock. Its creation can
be the first filesystem effect even on a dry run. The binary
`current` selects `filesN` and `cacheN` for decimal generation N (1–65535).
Use the shortest unsigned little-endian encoding, one byte through 255 and
two thereafter. A matching `sealedN` marker is required. Zero in the log means
nothing published. Numbers never wrap. Start a fresh root upon exhaustion.

Each publication first syncs a matching claimN file and the work directory,
then creates fresh directories. It syncs the files and both
directories, seals the generation, syncs the work directory, then writes
and syncs `pending`, renames it to `current` and syncs the directory again.
Interrupted staging can leave unreachable directories and pending data.
Reopen the selector after a post-rename error. A failed final sync can
leave the new selector visible. The checks inject process-level failure on
each side of rename. They do not simulate disk faults or power loss.

## Reuse

Each generation has one cache record per selected target, keyed by name.
MILL03 and a one-byte recipe code precede
five fields (output basename, separator, ordered inputs, dependencies, result). A field is a
little-endian u32 length followed by bytes. The inputs field contains a u32
count then pairs of identity and content fields. A final little-endian u32
Adler-32 covers all previous bytes. Reject records larger than 128 KiB.
Use an exclusively owned work root. Exact comparison detects stale artifacts,
incomplete records and version mismatches. This is not authentication against
someone who can rewrite private state.

Decisions appear in build order. A hit requires exact equality, including the
actual output. Miss reasons are cold (no generation), absent (unreadable
record), damaged (framing/version), recipe, output, options, dependencies, inputs or artifact.
A complete hit with the same file set leaves the selector unchanged.
A subset goal publishes only its selected closure, even when it all hits.
The check makes a scratch copy and sorts just the input pairs in its key.
The same clean builder must then catch the erroneous hit after reversing a join.

## Discovery

The [include fixture](fixtures/includes) uses `expand -` with one source.
Replace an entire `!include PATH` line including its LF or CRLF with the
recursively expanded bytes of PATH. The directive also works at EOF.
The spelling requires one ASCII space, no indentation or trailing spaces.
Bare `!include` is an error. Other lines pass through verbatim. Paths use
the source grant root even in nested files. Count the root in the limits of
16 active files and 256 visits per expansion. Active repeats are cycles.
The 16 KiB output bound applies during expansion. Each distinct file is
read once per manifest and shared by all jobs.

The dependencies field for expansion is a sequence of path and raw content
field pairs in first-visit order. Rediscovering it from scratch drops removed
edges. A switch between equal fragments reruns the expansion but can leave a
downstream recipe eligible for reuse. Other recipes have an empty dependencies
field. A failed expansion never reaches publication.

## Isolated execution

`main.vva` evaluates directly. `parent.vva` adds an Image, Clock and Threads. Both
take a ReadDirectory for src, Directory for work, Stdin for input and
Stdout for out. This example uses a fresh test key outside both granted
trees and deletes the private test material on exit.

```sh
(
  set -eu
  umask 077
  b=examples/programs/buildmill
  mkdir -p target
  testdir=$(mktemp -d "$PWD/target/mill-worker.XXXXXXXX")
  mkdir "$testdir/private" "$testdir/work"
  key="$testdir/private/key"
  trap 'unlink "$key"' EXIT
  head -c 32 /dev/urandom > "$key"
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" build-child "$b/worker.vva" \
    --no-store --image-key "$key" -o "$testdir/child"
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/parent.vva" --engine interpreter \
    --grant src="$PWD/$b/fixtures/src" --grant work="$testdir/work" --grant input --grant out \
    --grant image="$testdir/child" --grant clock --grant threads=2 --image-key "$key" < "$b/fixtures/includes"
)
```

The child is native even for an interpreted parent. Only the parent opens
files and expands includes. Two attached workers each receive a Channel
and no handles in subsequent messages. Each reuses a 17000-byte receive
buffer for one request at a time. Job numbers start at 1 on each channel and count requests.
The entire session uses a 60-second absolute monotonic deadline. The harness allows 90 seconds
per compiler invocation, including interpretation of the full source limit.
Set VALVALIA_MILL_TEST_SECONDS to adjust that harness limit.

Each packet is BM01, a one-byte tag, a little-endian u32 job number and
one length-prefixed field. Tag 1 carries a recipe byte (copy 1, join 2,
archive 3, expanded copy 4), separator field, u32 count and that many byte
fields. Tag 2 returns output bytes. Tag 3 with an empty body reports output
overflow. The parent checks the expected byte count and the validity of
an overflow response separately. Stop (4) and finished (5) have empty
bodies and the next job number. Publication requires the final reply, EOF,
a successful wait and a zero i64 entry result. Errors terminate and reap
the worker. Protocol errors identify the expected sequence number.

The [worker contract](../../process-workers.md) preserves packet boundaries.
A successful frame must also pass an independent ordered byte comparison
in [verify.vva](verify.vva). The cursor walks the parent's frozen parts,
including expanded input, join separators and little-endian archive sizes.
This takes a second pass linear in output length and needs no second output
buffer. The first mismatch reports its zero-based offset and stops publication.
Checks cover an equal-length edit, a scratch child returning A,C for A,B,
and a scratch parent skipping only the byte comparison. Both parents accept
the honest child. The Python clean builder catches the wrong publication.
Scratch children exercise
malformed messages, replay, early exit and failed completion. A scratch
parent expires the deadline immediately after a successful receive.

The generic evaluator in [recipe.vva](recipe.vva) accepts a manifest-backed
view from [local.vva](local.vva) or nested packet views from
[packet.vva](packet.vva). The trait methods and evaluator have empty
authority ceilings. Its boxed size calculation captures owned overhead.
[graph.vva](graph.vva) keeps borrowed inputs after the iterator is gone.
The parser converts Syntax to Fault with From and the question-mark operator.
The [authority twin](fixtures/authority.vva) passes until a scratch edit adds
a transitive stdout write. A Rust or C function signature alone does not
declare a transitive operation ceiling.

## Scheduling

The parent considers the first two targets in the deterministic plan together
when both are ready. It submits both misses before receiving the second reply
then the first, and commits the pair in plan order. A dependent waits for its
predecessor. This bounded policy can leave capacity idle. Two outstanding
requests demonstrate concurrency in the protocol. There is no speedup claim.

A job and its result (including overflow) now wrap the recipe or answer with
a length-prefixed identity. The identity contains an attempt byte (1 or 2),
u32 declaration line and output basename field. The parent checks the entire
echo together with the per-channel sequence before accepting an answer.
On receive loss it reaps the lost session and retries once on the remaining
worker after draining its own job. Invalid replies, a second loss, shutdown
errors and deadline expiry fail the build. Scratch children return a stale
attempt after reassignment and change the output identity independently.


## Packet loans

The first packet's nested views stay live through submission of the second
and collection of both replies. The [parent](remote.vva) owns separate
receive buffers, then gives two concrete host-free `par` calls distinct
output counters. The byte cursor and the generic input trait have empty
authority ceilings. The [trait control](fixtures/twin.vva) adds a transitive
output write only in a scratch copy. No erased call enters either arm.
Threads widths 1 and 2 permit different schedules. These runs measure
functional equivalence and make no claim about observed overlap.

## Reader lifetime and reclamation

Use [pin.vva](pin.vva) for a reader that must outlive another publication.
With `b` and `work` from the demo, run the following in a second terminal
with stdin open. Wait for its generation number, read that `filesN` tree
and only then send one byte or close stdin.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/pin.vva" --engine native \
  --grant work="$work" --grant input --grant out
```

Acquisition takes the same writer lock, opens and locks the selected seal
and releases the writer lock. One reader per generation can pin. A busy
seal refuses a second reader. Process exit also releases the kernel lock.
A pin requires a Directory for coordination, so use trusted local readers.

At most eight generation numbers can occupy the root at once. When a build
needs space it collects the oldest unlocked sealed generation older than
the selector. Unsealed reservations consume quota. A pin prevents collection. Neither an
unknown name nor an incomplete directory alone authorizes deletion.
After the commit sync the publisher removes its claim and syncs again.
An error releasing the claim can therefore follow a successful commit.
Run [recover.vva](recover.vva) under the same private-root assumptions.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/recover.vva" --engine interpreter \
  --grant work="$work" --grant out
```

Recovery holds the writer lock. It checks each claim against its number,
drops just the claim on the selected generation, skips busy seals and
removes other claimed directories before releasing their claims. Repeating
recovery after interruption is safe. A malformed claim stops recovery.
Unclaimed incomplete directories still require manual inspection with all
clients stopped. Collection syncs a claim before unlinking any seal.

## Run Routes archive

[archive.vva](archive.vva) takes the direct builder's grants and one extra
Directory named `archive`. Give it a fresh private archive and work root,
one owner and a batch of build commands. Each command produces a numbered
run (r1, r2, …) for project mill. Failed builds produce an empty directory
and failure row. A successful run copies its pinned files. Catalog creation
is last, so discard the private root on any export error.

The file `catalog.tsv` contains LF-terminated rows of tab-separated ID,
project, decimal sequence, result and zero or more `basename:size` entries.
The export has at most eight runs, 16 artifacts each and 256 KiB including
the manifest. A dry request does not publish and gets a failure row.

The stage 10 check exercises the [archive batch](fixtures/archive) and
exports Run Routes from Git commit
`2dc2691fa6bdb336d4bcff0d06c314d5a1592292` with its LICENSE and NOTICE
into a temporary directory. The checkout must contain that object.
The [peer driver](peer.py) starts the unchanged server on the selected
engine with output, root (read-only archive), listener=127.0.0.1:0,
clock, ready, stop and scratch. It checks the list, latest successful run,
empty and binary GET and HEAD, comparison and graceful drain.

## Watch

Run [watch.vva](watch.vva) with the same grants as main. Put one manifest
in `build.mill` in the source root. Send LF on stdin to sample it and its
selected inputs. Send EOF or let the loop exit after eight ticks. The caller
controls cadence and keeps inputs stable during each sample. A tick reports
one normal build result. The loop recovers after missing sources. It rereads
content even after an equal-size atomic replacement with unchanged mtime.

## Incremental explanations

Replace `build` by `why` for a dry run that also emits a path after each
inputs or dependencies miss. Compare identity and bytes in declaration
order, then follow the first changed target edge to its own first cause.
Expansion paths follow the first visit from root to changed fragment.
An unchanged prerequisite moved to a new position appears as `@NAME`.
A removed trailing input is identified by its old zero-based index.
A recipe, option or output-name change already has a direct reason.
Detailed explanations reopen mismatching records under the writer lock.
They never publish a generation.

## Resuming a watched build

Use [this manifest](fixtures/resume) as build.mill with a file named seed.
The resume command publishes with the same first-cause paths as why.
The cache records retain exact ordered inputs and discovered dependencies.
A published resume generation also stores the decision lines and paths
in cacheN/@, outside the target namespace. Read it under a pin. Exact hits
leave this last publication history alone. On restart send LF again.
Each tick rechecks the files against the selected records. A replacement
from xy to xz changes the copy, both branches and their join exactly once.
The checker also runs a scratch length-only comparison against the same
cold oracle and requires a stale xy,xy result.

This demo reopens the watch process on each line. The last invocation
reuses generation 2. The middle invocation explains the right-hand path.

```sh
b=examples/programs/buildmill
mkdir -p target
demo=$(mktemp -d "$PWD/target/mill-resume.XXXXXXXX")
mkdir "$demo/src" "$demo/work"
cp "$b/fixtures/resume" "$demo/src/build.mill"
for value in xy xz xz; do
  printf %s "$value" > "$demo/src/next"
  mv "$demo/src/next" "$demo/src/seed"
  printf '\n' | nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/watch.vva" --engine interpreter \
    --grant src="$demo/src" --grant work="$demo/work" --grant input --grant out
done
cat "$demo/work/files2/final"
```

## Importing dependencies

Run [imports.vva](imports.vva) with --grant input --grant out and
[one rule](fixtures/sample.d) on stdin. Output is the decoded target then
ordered prerequisites separated by tabs, with LF at the end. Repeats stay.
The Make reader accepts 8192 bytes, one target immediately followed by a
colon, and 1–64 prerequisites. Paths use up to 128 ASCII letters, digits,
hyphens, underscores, dots, slashes and backslash-escaped interior spaces.
Backslash LF separates prerequisites. A final LF is optional. Empty, dot,
dot-dot and absolute components, variables, comments, additional rules,
ambiguous escapes and unfinished continuations fail with dep-syntax at
the byte count consumed. Oversize input fails with dep-size. No path is
opened. The checker compares a local cc -MMD fixture when cc is installed.

## Prerequisite queries

Run [depscan.vva](depscan.vva) with input and out. Supply two Make rules
separated by a line containing %% and repeat for up to four snapshots
with the same separator. Each pair replaces the preceding pair. Other
prerequisites are external sources. A row gives the stable build order
by rule number, count and packet size in bytes (u32 count and one u32
length per name), then tab-separated names in original order, repeats
included. A cycle reports the self-edge rule number or zero for a pair.
A duplicate target, odd group count or invalid rule rejects the batch.

## Order-only prerequisites

After the content inputs, an optional vertical bar introduces 1–64 target
references. They enter the goal closure, cycle check and dispatch order.
Their bytes and names stay out of the recipe and cache key. In the
[policy example](fixtures/policy) a version edit rebuilds tool alone.
The planner stores the requested goal set in an owned closure for the
duration of planning. Repeated roots and order edges schedule a job once.

## Wide plans

[parallel.vva](parallel.vva) adds --grant threads=1 or --grant threads=2
to the direct builder. Two pure arms scan separate halves of the graph
for the next ready target before dispatch. Their winners compete by name.
The 128-bit membership set counts repeated prerequisites once. The tests
compare a 128-node chain and fan-out mixture against the serial invocation
and Python ordering, including a cycle crossing the split. Width grants
permission to schedule. These tests do not measure overlap.

## Interrupted results

A worker may send one tag 6 preview before a normal complete result. It
carries the same identity and 1–256 initial result bytes. A preview never
advances the job number. Its bytes must be a strict prefix of the final
answer. A disconnected worker loses the preview. The retry uses a fresh
attempt on the surviving session under the original deadline.
The checks terminate only a private fixture worker after send and after
preview receipt, then check the installed bytes and a stale attempt echo.

## Guarded discovery

With an externally supplied guarded manifest on stdin, the producer must
atomically replace .epoch with a strictly increasing odd decimal number
before changing any source and the next even number afterwards. Start at
2. Use canonical nonzero usize digits without LF. Never reuse a number.
The builder reads a stable even value before discovery, after evaluating
the graph and after worker shutdown just before deciding publication.
A changed or invalid marker refuses the build. Retry from a fresh request.
The result identifies a consistent past snapshot. A later edit during
staging can make it stale by publication. An uncooperative writer can
defeat this convention. The manifest itself must remain stable.

## Interrupted collection

Once the collector holds an older seal it syncs a claim before removing
the seal. It syncs the deletion before removing the claim. Recovery can
therefore finish a partial collection using the same ownership check as
an interrupted publication. A sync error leaves durability uncertain.
Keep the root, reopen the selector and recover under the writer lock.

The checks interrupt a one-output publisher under the real lock, race a
second writer and retain a pinned older generation. A separate model drops
unsynced bytes and entries in copies of the private tree before reopening. It assumes
a local filesystem with coherent advisory locks, atomic rename, durable file
sync and durable directory sync, and models rollback to the last synced
directory state. It does not test physical power loss or arbitrary torn
writes. Malformed ownership evidence always requires inspection.

## Make comparison

Run [makefile.vva](makefile.vva) with input and out on the
[fixed fixture](fixtures/make). The projection supports copy and join
without a separator, basename sources and order-only target edges.
It emits only literal cat recipes. The manifest supplies no commands.
Use an empty private directory with S_ prefixed source names. The default
goal selects the complete closure with O_ prefixed output names. The
checker executes only the fixed fixture using make -rR -j1, compares all
bytes, restores a changed source timestamp and compares again after -B.
An ordinary timestamp check can leave the stale bytes in place.

## Rolling offers

With one publisher owning fresh work and archive roots, run
[rolling.vva](rolling.vva) with the archive entry's grants. Supply one
build per invocation. Each successful changed generation through 8 creates
a synced snapshotN directory containing only run rN. A one-byte latest
file selects it by atomic rename. A repeated build keeps the selector.
A rejected graph never updates it. Keep earlier directories for existing
leases. Give each new Run Routes instance the selected directory at startup.
This changes the offered archive, not the listener of a running instance.
The checker holds the first pin while comparing complete HTTP artifact
maps from overlapping old and new servers and requiring stale IDs to fail.
A failed export may leave a private partial snapshot and an advanced build
selector. Retry the same build to replace an unfinished, never offered directory
and its pending selector under the archive lock. A later changed build can
skip it and leave an unreachable directory. Do not edit either root or roll
back latest. Tests kill the exporter before catalog commit and after writing
next while an older server is live. There is no cross-root transaction or archive collection.

## Partial discovery

Run [discover.vva](discover.vva) with src, a separate empty work directory
and out. The fixed entry file is root. Follow the guarded .epoch protocol.
Each process reads up to eight previously unseen files. Reopen on partial
until complete. The four fields give status, epoch, prior and current
counts. The index stores DISC01, a length-prefixed decimal epoch, path and
byte fields in first-read order and an Adler-32 footer. A changed epoch
starts over. Replaying the walk restores include stack and output order.
Only consume result after complete for the desired epoch. A partial or
failed invocation may leave the previous result. Use a private root,
one client and no external edits. The checksum detects accidental damage.

## Explaining reuse

The audit command is a dry why query with one additional observation per
eligible hit. If a prerequisite changed its inputs or discovery record,
the consumer's exact ordered key still proves equal input bytes at that
edge. The reuse line names the first such prerequisite in input order and
its first changed path. Reversing two equal fragments reruns the join and
keeps a downstream copy. A changed fragment with different bytes plans
both jobs instead.

## Focused checks

Replace `--through 51` with `--stage N` to run only checkpoint N plus
`dep.sample` (escaped space), `dep.max` (64 prerequisites) and
`dep.parent` (parent path refused). Checkpoint 26 checks the inventory
and deliberately omits one ID. The cumulative mode runs each case once.

## Generated graph

Run [generated.vva](generated.vva) with src, work and out. Put
`object: root.c a.h` in out.d under src and provide both inputs there.
One rule, at most 2048 bytes, must target object with root.c first.
The builder joins those inputs as object, copies it to bundle and copies
root.c to stamp. It rereads all inputs and then out.d before publication.
Retry changed-source or changed-rule with a fresh process. Atomic file
replacement and stable bytes during the final check are assumed. This
cannot detect a change reversed between reads or promise later freshness.

Packet decoding validates all lengths once and retains a borrowed field
stream. Evaluation and reply verification each advance their own offset
through the same bytes. Prerequisite queries chain borrowed names directly
for sizing and again for emission. Neither path needs a vector of views.

## Admission

[turns.vva](turns.vva) takes input and out. Feed at most 32 decimal byte
masks on the first line and a manifest of at most eight targets after it,
8192 bytes total. Bits select available declaration slots from zero.
Each turn grants the first two eligible actions in plan order, marking
them complete for the next turn. Rows give ready skips followed by grants.

Checkpoint 30 exports Session Hub at
`f96281fb9a3ae48c25cc6a41999135586e2de93e` using git archive with LICENSE
and NOTICE, copies [the adapter](fixtures/hub.vva) and [the queue](ready.vva)
beside rotation.vva, and verifies byte equality. Its input is up to 32
raw masks. The peer checks the rotating grants and advances its cursor.
Reproduce with `python3 -B examples/programs/buildmill/check.py native --stage 30`
or substitute interpreter. The pinned commit must be available locally.

## Per-recipe retries

Append .once to a recipe name to limit it to one send. The default budget
is two. Each dispatched recipe stores a closure over its budget. The worker
parent consults that closure on transport loss after draining both replies.
A preview alone never installs an output. Retry policy does not affect
output bytes or cache identity.

[The planner](graph.vva) keeps an iterator over pending node IDs across
calls to advance. Repeated edges schedule one node but still contribute
repeated recipe bytes. The [walk fixture](fixtures/walk.mill) pauses at
a shared leaf and resumes the remaining branch. A fresh plan checks the
entire graph for cycles even if a requested closure omits some nodes.

Generated planning reads the whole rule and snapshots all named sources
before taking the work lock or dispatching recipes. It converts parser and
snapshot errors into `input REASON OFFSET PATH`. Syntax offsets count
bytes consumed. File offsets give bytes successfully read before failure
or the 2048-byte ceiling. Paths may include spaces. Build errors retain
the normal format.

## Readiness

Run [readiness.vva](readiness.vva) with input, out and threads=1 or
threads=2. The first line contains a scan count (1–256) followed by
completed target names. A manifest follows, 65536 bytes total. This
diagnostic scans every declared target, including cycles. Blocked rows
name missing prerequisites in declaration order. The final ready row
lists the next runnable targets by name. Both arms read the same edge and
completion tables and write disjoint halves before output. Checkpoint 34
also samples the native child's Linux task directory during a bounded
128-node run. Task presence alone gives no timing or speedup guarantee.

### Revision-bound dispatch (35)

In turns.vva the first revision is 1. A mask may end in /N for the live
revision when the worker replies. Revisions are nondecreasing usize values.
On a change the planner invalidates all completions and prints stale for
each delayed reply. For example, 3 3/2 3 3 on the chain a then b accepts a,
discards b and runs both again. A decrease rejects the request with the
zero-based turn index. Dispatch seals the revision and selected index.
The replies module can check a ticket but cannot rewrite its revision.
The issuer trusts the planner to compute the eligible mask.

### Draining a grant (36)

Each turn counts issued tickets and settled replies, including discards.
Before advancing, credit.vva checks that settled never exceeds issued and
returns exactly the outstanding count. Stage 36 tests one extra completion
as a constant and as input length, then removes the subtraction in scratch.
The bad constant fails at the call (E_CONTRACT). The dynamic cases fail
at the requires and ensures clauses (R0009 and R0010 respectively).
A bad decimal mask is an ordinary input error.

### Generated header (37)

[header.vva](header.vva) needs input, out and a writable src. Feed a
positive decimal version of up to nine digits without a leading zero
or newline. Invalid digits report version, excess bytes report dep-size.
A single producer writes and syncs generated.new before renaming it to
generated.h and syncing the directory. A leftover generated.new blocks
creation until the owner checks it. With out.d listing root.c then
generated.h, deleting the header blocks publication. A new version
rebuilds unit and link and reuses stamp. The stage checks the whole
output set against [a clean Make build](fixtures/header.mk).

### Reopening a generated graph (38)

The generated entry recovers previous claims under the writer lock
before consulting the selected cache. A competitor gets busy while
publication is in progress. Once the lock is released, a new request
reclaims incomplete staging and plans its own changes from the selected
generation. Invalid claims stop recovery. Use an exclusive private work
root with the permanent writer inode, reliable local locks, atomic rename
and working file and directory sync. Readers pin a sealed generation.
Before selection only the old set is visible. After durable selection
the new set must survive. The existing cut tests also cover loss of an
unsynced rename.

Stage 38 kills a process after all prerequisite records have been
written, before syncing their directory. A competing rule requests
c.h with identical bytes to the interrupted b.h. The check compares
every selected record including ordered identities and bytes. Separate
copies model lost directory entries and inject a damaged claim.
These tests make no physical power-loss claim.

Try a complete rebuild from the repository root with the same compiler
and b variable as above.

```sh
demo=$(mktemp -d "$PWD/target/mill-graph.XXXXXXXX")
mkdir "$demo/src" "$demo/work"
printf 'C\n' > "$demo/src/root.c"
printf 'object: root.c generated.h\n' > "$demo/src/out.d"
for version in 17 18; do
  printf %s "$version" | nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/header.vva" --engine interpreter --no-store \
    --grant input --grant src="$demo/src" --grant out
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/generated.vva" --engine interpreter --no-store \
    --grant src="$demo/src" --grant work="$demo/work" --grant out
done
cat "$demo/work/files2/bundle"
```

### Pending replies (39)

[Pending](pending.vva) owns the dispatch during a turn. Its linear
payload must be consumed on every normal return, including the path
that discards a stale result. The fixture skips settlement on just that
path in scratch and requires E_OBLIGATION. The seal still protects the
revision, and credit still checks the batch totals.

### Two generated rules (40)

Use the generated builder's pair entry for out.d and other.d. The first
must name object and start with root.c. The second must name second and
start with other.c. Both use the same snapshot and the same input limits.
The two ordered joins feed bundle, object first. Each cache record binds
the decoded edge names and their bytes to its result. Whitespace in a rule
can change between builds without invalidating those edges. During a build
both raw rules must still match before linking and at final validation.
On changed-rule or changed-source, start a fresh request.

From the repository root with b and VALVALIA_COMPILER as above, try this
with a fresh private work directory.

~~~sh
demo=$(mktemp -d "$PWD/target/mill-pair.XXXXXXXX")
mkdir "$demo/src" "$demo/work"
printf L > "$demo/src/root.c"
printf R > "$demo/src/other.c"
printf H > "$demo/src/shared.h"
printf 'object: root.c shared.h\n' > "$demo/src/out.d"
printf 'second: other.c shared.h\n' > "$demo/src/other.d"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/generated.vva" --entry pair --engine interpreter --no-store \
  --grant src="$demo/src" --grant work="$demo/work" --grant out
cat "$demo/work/files1/bundle"
~~~

The result is LHRH. Stage 40 switches an extra edge in other.d while
bundle waits. GNU Make checks all outputs in a fresh tree. A length-only
comparison incorrectly reports three hits after the swap.

### Recheck before selection (41)

The generated builder checks source and rule bytes again after syncing
pending, before renaming it to current. A late change leaves the old
selection and a claim. A fresh request recovers under the same writer
lock. Keep inputs stable during that last comparison and rename. Changes
reversed between reads remain undetectable.

Stage 41 stops a process with a synced output, sealed graph and pending
selector. Another request competes with the retry. The loser sees busy.
The check reconstructs all selected records, including ordered names,
bytes and checksums. A separate copy drops the unsynced pending directory
entry, and another injects an invalid claim. The local filesystem and
sync assumptions above apply. Only a process is killed.

### Borrowing prerequisite names (42)

[Offsets](fixtures/offsets.vva) uses two fixed ASCII rules, including a
repeated prerequisite. Only the byte owner survives the selection block.
The outer loop collects each row with an inferred region. Stage 42 also
tries nested map, an explicitly named collect and dropping the byte owner
before reading. The fixture needs only out. Reproduce focused checks with
the commands above, replacing --through 51 with --stage 42.

[Selection](fixtures/selection.vva) returns a whole sealed name across
a module boundary. [Its caller](fixtures/pick.vva) uses a concrete closure
and a match for the optional view. Stage 43 also tries an erased callable,
Result::ok and a caller forging the public field. The seal restricts
representation access even when a field is visible. Only out is granted.

[Row reuse](fixtures/reuse.vva) reads the second row after clearing a
shared scratch buffer on the first iteration. Stage 44 compares an early
return with conditional and scoped variants. A write before the last
read must fail. The only grant is out.

### PNG Stream reservations (45)

Run the focused driver with --stage 45 on either engine. Git must contain
PNG Stream commit 81f9ba67ae2901b66c2fd04da1576c7e054c55da. The driver
archives the sources, LICENSE and NOTICE, checks the extracted bytes
against Git and places the unchanged budget.vva beside
[charge](fixtures/charge.vva) and the Build Mill modules. The entry needs
out and a fresh work directory. Two implementations of Measured charge
five artifact bytes and up to 180 encoded record bytes. Only accepted
items can create files. The oracle checks every decision, count and
byte of each MILL03 record. An empty artifact fits at the exact limit.

Stage 46 stages the same pin with a [lazy adapter](fixtures/charges.vva).
Its [caller](fixtures/lazy.vva) holds one iterator across two batches of
up to two items. A late failure carries the prior usage and requested
amount through From and ?. The next item can still fit. The caller needs
only out. The negative fixture changes the measured unit from usize to u8.

### Shared graph (47)

[Impact](fixtures/impact.vva) takes input, out and threads=1 or threads=2.
One input byte n requests 1 + 128n repetitions per split. The four affected
targets all depend on a changed header. Two host-free calls traverse the
same graph, filling disjoint rows. A repeated target straddles the middle
split. The merge prints IDs once in declaration order. Python recursively
checks every set and the schedule. Linux task counts during the bounded
native repeat show task presence only and say nothing about CPU overlap.

### Scaling diamonds (48)

[Measurements](measure.py) run the normal builder on 3 and 30 independent
diamonds, 12 and 120 actions. The seed is 17. Each one-byte source starts
at seed plus diamond index. Every third source toggles between its initial
value and that value plus one. The builder copies to both branches and
joins their results. Byte counts include the manifest and referenced source
bytes. A cold build and one dirty warmup precede three dirty samples and an
unchanged control. All six complete traces, selectors and output trees per
size must match the Python builder.

The timer includes process startup, input, output, cache reads and synced
publication. Linux wait4 reports the individual child's peak RSS in KiB.
The interpreter also loads and checks IR. Native compilation and source
lowering are separate. The driver prepares files and checks answers
outside the timer. No persistent compiler store is used. OS caches are
uncontrolled. The work root starts empty apart from the writer inode.

### Wide frontiers (49)

[Frontier](fixtures/frontier.vva) uses input, out and clock. The harness
copies the modules into scratch, exposing graph::ready there. One warmup
and three measured passes parse a Make rule per action, walk from all
diamond tips, choose every ready target serially over the full range and
check an in-memory exact hit per target. The clocks exclude manifest
indexing, cache construction and I/O. These phase costs describe the
fixture. They do not partition the builder's wall time. Checks cover
decoded name bytes, the complete reachable set, every scheduled ID and
returned byte counts. Only generated inputs with fewer than 128 targets
belong here.

### Path components (50)

The [split reduction](fixtures/split.vva) needs clock and out. Compare the
character delimiter with a borrowed string literal by changing just the
argument to split. The embedded library's character pattern constructs
a temporary string for each candidate byte. A string pattern can compare
the fixed delimiter directly. The driver checks a length score including
empty components on six passes and reports the last five.

### Scanner prediction (51)

Repeat stage 49 with the original scanner and a scratch copy changing
only the slash pattern in depfile::take. Also try one shared target with
119 dependents, each reading a nested path. This exposes more candidate
bytes per rule. Expect the literal to reduce scanning time on both
shapes. Timing is observational and carries no pass threshold.
