# Patch Stack

Patch Stack keeps checked file edits, branch tips and action receipts in
one private directory. It operates on bytes. A narrow Git patch format
supports text review.
The history tracks file bytes independently of compiler admission. Use a
trusted store and cooperating writers. Authentication and power-loss
recovery are outside the model.

## Run

From the worktree root, set `VALVALIA_COMPILER` to the absolute path of
the valvalia executable. The [demo](demo.sh) creates disposable stores
under `target/`, picks a splice onto a branch with a local file, reverts
it and reopens both results. It also previews text, merges changes,
transfers the suffix, materializes an offline tree, audits the copy,
checks the index and replays an ordered series onto a fresh branch.

```sh
nice -n 19 ionice -c 3 sh examples/programs/patchstack/demo.sh
nice -n 19 ionice -c 3 python3 -B examples/programs/patchstack/check.py interpreter --through 27
nice -n 19 ionice -c 3 python3 -B examples/programs/patchstack/check.py native --through 27
```

The demo uses the native engine by default. Set `ENGINE=interpreter` for
the interpreter. For one request with the [sample tree](fixture/), use

```sh
mkdir -p target
store=$(mktemp -d "$PWD/target/patchstack.XXXXXXXX")
stack_request() {
    nice -n 19 ionice -c 3 timeout 60 "$VALVALIA_COMPILER" run \
        examples/programs/patchstack/main.vva --engine native \
        --grant "source=$PWD/examples/programs/patchstack/fixture" \
        --grant "store=$store" --grant input --grant out --grant threads=2
}
printf 'init\n' | stack_request
printf 'commit main 0 fix\nsplice a 1 2 1\nbcQ' | stack_request
printf 'show 1 a\n' | stack_request
```

The final command returns exactly `aQde`, without a newline. The store
remains in `$store`. Use separate roots, a stable source and cooperating writers.
The entry takes a `ReadDirectory` for source, a `Directory` for the
store, `Stdin`, `Stdout` and `Threads`. Init, audit and directory staging read the source. Freeze it for
the full walk. Each file is read to EOF on one regular descriptor.
The scan cannot detect concurrent changes across files.

## Requests and replies

Send one request per process and close stdin. For multiple requests with
the same grants pass `--entry stream`. Prefix every request and reply by
its unsigned four-byte little-endian size. Truncated or oversized framing
ends the stream. Each store request locks and opens the store afresh. Separate fields with one
ASCII space and terminate each header with LF. Use unsigned decimal
numbers without leading zeros. A length counts raw bytes immediately
after the header. No separator follows a payload. For example, the
splice in the command above claims two bytes `bc` at offset 1 and
replaces them with one byte `Q`.

| Request header | Meaning |
| --- | --- |
| `init` | Save revision 0 on main in a new store |
| `commit BRANCH TIP ID` | Apply the batch following this line |
| `fork BRANCH TIP ID NEW` | Give NEW the same tip, without a new revision |
| `pick BRANCH TIP ID REV` | Replay REV's edits at their original offsets |
| `revert BRANCH TIP ID REV` | Apply REV's inverse as a new revision |
| `preview` | Follow with a complete mutation request and cancel its prepared write |
| `import` | Follow with a complete bundle for a new store |

A new revision gets a store-wide, increasing number. A fork returns
`forked NEW TIP`. A new revision returns `written REV`.
Import and receive return the verify summary. All actions with IDs share
one namespace. An exact retry returns the original reply before checking
the tip, even after import. Different request bytes under a known ID
give `action-conflict`. A fresh request requires the exact current tip.
A preview records no ID. Its output for a new revision is the proposed
reply followed by `patch N` and N bytes, `inverse M` and M bytes, then
the new archive. A previewed fork returns the proposed reply and heads.
An already recorded retry returns just its receipt reply.

Errors have the form `error OPERATION POSITION` and LF on stdout.
The number can identify a byte offset, a zero-based edit, action or
revision, a limit or the current tip for stale requests. I/O failures
carry errno. The process can exit normally after reporting an error.
Raw file replies are unframed, so use the archive for unambiguous
success framing when bytes could look like errors.

### Unified text patches

`unified OLD NEW PATH` writes a whole-file replacement hunk for one
existing regular text file, or no bytes for equal text. `apply BRANCH TIP ID`
followed by one patch accepts Git's `diff --git a/P b/P`, optional
`index HEX..HEX 100644` (informational), matching `--- a/P` and `+++ b/P`,
then 1–128 ordered hunks. Lines are UTF-8 without NUL. Use LF framing,
standard old and new coordinates with optional counts and the Git
missing-newline marker. Every removed line and context byte must match.
The result becomes one exact whole-file splice. Export reserves 108 bytes
for an apply header within the action limit. No fuzzy placement, modes,
renames, binary deltas or quoted paths. Only the first four whitespace
fields of a hunk header are significant. Use a single space between fields.
The Threads grant permits paired line indexing with `par`. The checks
exercise widths 1 and 2 without measuring actual overlap.

### Two parents

`merge DEST TIP ID SOURCE TIP` requires one best common ancestor
following both parent edges of earlier merges. Use `bases A B` with two
revision numbers for `bases COUNT` and all best revision IDs in increasing
order, one per line. [Ancestry](ancestry.vva) excludes every common
ancestor reachable from another common ancestor. A criss-cross with
more than one best base gives `error ambiguous COUNT` before any merge
or resolution, including replay of an older arbitrary tie break. It accepts equal changes,
one-sided changes and nonoverlapping line regions. The bounded diff fallback
can conservatively report an overlap. Structural path collisions fail validation.
A clean merge creates a revision even if its first-parent patch is empty.
The source number of a merge or resolution is its second parent. Logs,
`since`, picks and inverses retain first-parent semantics.

Conflicts return `conflicts BASE COUNT`, then each path on a line followed
by its destination and source candidates. Each is `absent` or `file LENGTH`
and raw bytes. No tip or receipt changes. Submit
`resolve DEST TIP ID SOURCE TIP` with one `PATH ours` or `PATH theirs`
line per conflict in reported order. Both tips must still match.
A replayed receipt takes priority over stale checks.

### Offline copy

Pass `--entry materialize --grant store=PATH --grant dest=EMPTY --grant input --grant out --grant threads=2`
and send `materialize REV`. This entry needs its own empty private Directory
apart from the store. It preflights 96 file and directory names, 32 files,
four components and 128 × 256 bytes including page rounding. It charges
all-zero pages in full. A failure can leave `pending` in the destination.
Only the final `tree` directory is published and it never replaces a name.

[Peer checks](peer.py) require local Git object
`c921a50ed2a5cf4074b6a55307d778f8628639a5`. They extract the unchanged Tree
Image program and license files with git archive and run `pack`, `check`,
`list` and one `get` per file with separate source and dest grants. Validate
path, inode, link count and size before comparing raw payloads. An error-like
prefix can be ordinary file content.

After running the requests above, use the same store and
a fresh export directory. The copy appears under `$offline/tree`.

```sh
offline=$(mktemp -d "$PWD/target/patchstack-copy.XXXXXXXX")
printf 'materialize 1\n' | nice -n 19 ionice -c 3 timeout 90 "$VALVALIA_COMPILER" run \
    examples/programs/patchstack/main.vva --engine native --entry materialize \
    --grant "store=$store" --grant "dest=$offline" \
    --grant input --grant out --grant threads=2
printf 'audit 1\n' | nice -n 19 ionice -c 3 timeout 90 "$VALVALIA_COMPILER" run \
    examples/programs/patchstack/main.vva --engine native \
    --grant "source=$offline/tree" --grant "store=$store" \
    --grant input --grant out --grant threads=2
```

For the pinned peer, pass `--grant source=$offline/tree --grant dest=IMAGE
--grant input --grant out` with `pack` on stdin. Use an empty IMAGE directory.
For `check`, `list` and `get PATH`, pass `--grant source=IMAGE --grant dest=EMPTY
--grant input --grant out` with another fresh directory. Use absolute paths.
The stage 10 test runs this sequence with the selected engine.

### Incremental exchange

`delta ACTIONS` uses the first ACTIONS receipts as an agreed prefix.
The reply is `delta 1 ACTIONS COUNT`, the 32-byte SHA-256 of the prefix's
canonical bundle, COUNT new action frames and the 32-byte SHA-256 of
the complete target bundle. Send `receive` followed by this reply to
a store containing exactly that prefix. Any difference in the prefix,
replayed replies or final digest rejects the entire transfer. Repeating
a nonempty transfer fails the base check. Compare the receiver's bundle
if a reply is lost. Digests check agreement without authenticating a sender.

### Resumable conflict queue

`begin DEST TIP ID SOURCE TIP` saves a local review for two conflicting
tips. `choose ID PATH ours` or `choose ID PATH theirs` records the next
path in order. Repeating a matching decision is safe. `resume ID` returns
`decisions DONE COUNT`, the partial resolve request and the complete
conflict report. `finish ID` requires all choices, checks both tips and
commits the resulting resolve action. Retry finish to recover its receipt.
`discard ID` clears the local review without affecting committed actions.

One `review` file stores `review 2 LENGTH`, LENGTH bytes of the partial
resolve request and the complete original conflict report. Candidate
bytes and presence must match exactly before using saved choices.
Old unframed reviews require a fresh review. The same store
lock covers updates via synced `review-next` and rename. Unfinished decisions
are local and excluded from bundles. Reopen recalculates conflicts and
rejects stale tips. A later review requires discarding the previous review,
even after finish. Until discard, a repeated finish or resume returns the
original receipt when already committed. The request is limited to 32 KiB and the full local file to 232,832 bytes.

### Check an offline copy

Bind the frozen copy to the ordinary source grant and send `audit REV`.
The [comparison](audit.vva) returns `audit REV EQUAL MISSING EXTRA CHANGED`
with file counts. Each difference in path order has a header
`missing PATH SIZE`, `extra PATH SIZE` or `changed PATH OLD NEW OFFSET`.
The offset is the first differing byte or the length of a shared prefix
when one file ends there. Then `patch N` and N bytes describe the edit
from REV to the copy. The final `inverse M` and M bytes restore REV.
An exact copy returns zero lengths. Metadata and empty directories are
outside the archive. Audit creates no receipt and moves no branch.
Send a nonempty batch explicitly with `commit BRANCH REV ID` to accept it.

### Edits

| Header | Payload |
| --- | --- |
| `create PATH NEW` | NEW bytes for an absent path |
| `remove PATH OLD` | OLD bytes equal to the entire file |
| `rename PATH DEST OLD` | OLD bytes equal to the entire file, DEST absent |
| `splice PATH OFFSET OLD NEW` | OLD exact bytes then NEW replacement bytes |

All coordinates, presences and absences refer to the parent. A path
can take part in one operation or multiple disjoint splices. Splice
starts must be distinct. An insertion inside another range conflicts.
An insertion at its exclusive end is allowed. A zero-length deletion
with a zero-length insert is refused. Even the final hunk must validate
before the branch moves. File/directory collisions in the result fail.
Paths affected by rename cannot also be spliced. Picks keep other
destination bytes and never search for matching text at other offsets.
Inserts have an empty preimage and check only path and offset bounds.

The inverse walks the unchanged gaps in both files to adjust later offsets
and joins adjacent deletions that collapse to a single insertion point.
The program reparses the inverse, checks its preconditions against the
result and demands the complete parent file set and bytes back.
Reverting a revision need not move a branch back to an old tip.

### Queries

| Header | Reply |
| --- | --- |
| `tip BRANCH` | `tip REV` |
| `branches` | `heads N` then N lines of `NAME TIP` in creation order |
| `export REV` | Canonical tree archive |
| `list REV` | Same headers as export, omitting payloads |
| `show REV PATH` | Raw file bytes |
| `patch REV`, `inverse REV` | Edit batch or empty for an unchanged tree |
| `diff OLD NEW` | Edit batch taking OLD to NEW or empty for equal trees |
| `log BRANCH [PATH]` | Parent chain, newest first, optionally limited to edits touching the exact path |
| `since SOURCE DEST` | `base REV` then SOURCE revisions since the common ancestor, oldest first |
| `receipt ID` | The action frame with its original request and reply |
| `verify` | `verified REVISIONS BRANCHES ACTIONS` after replay |
| `snapshots` | Verify summary, description and archive per revision, then each `branch NAME N` and N ancestor IDs on separate lines |
| `bundle` | Complete store including every branch and dependency |

Revision descriptions are `REV PARENT OPERATION SOURCE`. Init uses zero
for parent. Picks, series steps and reverts name the copied revision as source
without adding ancestry. Merges and resolutions name their second parent. A path query checks either rename endpoint,
without following the other name through history. Init has no edits.

Diff emits removes and splices in old path order, then creates in new
path order. It trims equal whole lines, keeps LF as data and uses a
longest common subsequence within the remaining region. On ties it
drops the left line first. The budget is 32,768 table cells per query.
A region beyond that budget or the remaining batch space becomes one
splice. Every nonempty diff is reparsed and applied to verify the target.

## Stored format and checks

An archive is `tree COUNT` and COUNT entries sorted by path bytes. Each
entry is `PATH SIZE` and SIZE raw bytes. The exchange bundle uses the following format. Every header ends with LF.

1. `stack 1 ACTIONS` and the root archive.
2. For each accepted action, `action SIZE`, SIZE original request bytes
   and the original reply line. For a revision-producing action, append
   its description line, `inverse SIZE`, SIZE inverse bytes and its
   complete result archive.
3. The branches reply followed by `end REVISIONS ACTIONS` and EOF.

[Replay](replay.vva) starts from the supplied root. It recomputes each
transition using earlier derived revisions only, rejecting repeat IDs,
unknown or stale parents, invalid source links, changed replies, result
trees, inverses, heads, counts and partial or extra data. It separately
applies the stored inverse to the decoded result and checks canonical
inverse bytes. Import also checks the complete re-encoding before
publication. A consistent rewrite of the entire history, including its
root, cannot be detected without an external reference.

[Local storage](content.vva) keeps the ordered references in `history`.
It begins with `refs 1 ACTIONS BODIES`, then one object basename per line.
Names are `blob-ORDINAL-LENGTH-SUM` in first occurrence order. Start SUM
at zero, multiply by 251, add the byte and reduce modulo 10000019 at each
step. Equality uses complete bytes even on a checksum collision. The
checksum detects some accidental damage. It offers no authentication.
The root and each result use `tree N` and N lines of `PATH ORDINAL`.
Keep the exchange action frames and footer, deriving descriptions and
inverses from replay. A cold open checks the referenced bytes and exact
canonical metadata. An original `stack 1` file upgrades on the next write.
Use `gc` under the same lock to remove unused `blob-*` files and
`object-next` after a verified open. All retained revisions stay live.
Reserve these names. Concurrent uncooperative filesystem edits are outside
the model.

[Publication](publication.vva) removes an abandoned `next`, stages
new bodies via `object-next`, syncs each file and renames without replacement.
It syncs the directory and compares all bodies before staging the references.
For `next` it creates the file
privately, writes all bytes, syncs the file, closes it, renames it to
`history` and syncs the directory. Reads ignore `next`. A directory
sync failure after rename yields `error uncertain ERRNO`. Reopen and
inspect the receipt before deciding what to do. A lost reply can also
leave the caller uncertain. There is no rollback journal or
power-loss guarantee. Reserve the entire private directory for this tool.

Every store request opens the stable `lock` file for append and takes an exclusive
advisory lock before loading history. Keep the directory private and never
remove or replace the lock. A single nonblocking attempt returns
`error busy 0` on contention. Retry the same request after the writer exits.
Even rejected initialization can leave the empty lock file.

[Recovery checks](recovery.py) instrument only a scratch copy. A marker
signals the parent before the fixture writer waits on a second locked
file. Kill that process group after creation, write, file sync, rename,
directory sync or just before returning. Reopen with the ordinary binary,
check the entire old or new bundle and retry the ID twice. Only `history`
is authoritative. A directory named `next` forces a real pre-rename failure.
A separate injected sync failure after rename returns `error uncertain 5`
even though the edit is visible. These cuts test process interruption on
a functioning filesystem. They make no prediction about power loss.

## Bounds and evidence

- At most 32 files and 81,920 file bytes per stored tree, including duplicate
  content. Empty directories and metadata are omitted. The walk visits
  up to 128 entries including directories. The host lists each directory
  before the program can check the entry count.
- A path consists of one to four slash-separated components, including
  the file name. Components, branch names and IDs contain 1–48 ASCII
  letters, digits, dots, underscores or hyphens, excluding `.` and `..`.
- A batch holds 1–128 edits. Old and new payload totals are independently
  capped at 81,920 bytes. Headers allow 512 bytes before LF. Action and
  inverse frames allow 200,000 bytes apiece.
- At most 80 revisions including init, eight branches including main and
  86 actions. The complete bundle and history file each have a 32 MiB
  limit. Requests allow an additional 512 bytes for framing.
  Ordinary cold opens replay the whole history. Stream reads can reuse a checked
  history only after comparing metadata and every referenced body under
  lock. Mutations evict it. Heap needs include temporary
  copies, decoded changes and output. A smaller host budget can trap.
- [check.py](check.py) runs cumulative stages 1–27 by reopening per frame and racing separate processes using
  IR cached under `target/` by compiler and source contents. It checks
  Python snapshots, receipts, inverse coordinates, exact archives, bad
  bundles and simulated interrupted publication. It changes the old-byte
  comparison to length alone in a scratch copy and requires the exact
  erroneous transition from `abcde` to `aQde` for the false claim `XX`.
  Another scratch copy makes absence equal to a present empty file in
  [merge](merge.vva). Both programs must agree on two deletions. Only
  the mutant advances main on deletion versus replacement with empty.
- [Unified](unified.vva) indexes pairs of line tables and
  [transfer](transfer.vva) computes two bundle digests under a Threads
  permit. Both widths are checked. [Queue](queue.vva) stores a closure that
  owns nested choice rows and checks retries against the saved decisions.
- [Reader](objects.vva) has implementations for a borrowed table and an
  owned pending tree in [revision.vva](revision.vva). [Validation](validate.vva)
  groups references through filter and collect and retains a base slice
  after dropping the draft. [Log queries](log.vva) own a boxed path
  capture. [Wire errors](wire.vva) cross modules through From and `?`.
  The empty authority ceilings cover pure replay and validation.
- The linear transaction passes through generic `?Drop` lock, object
  and reference helpers before publication, cancellation or uncertainty.
  [Forgetting it](controls/forget.vva) on
  an ordinary error return must fail with `E_OBLIGATION`.
  [Cancellation](controls/cancel.vva) runs on both engines. This checks
  consumption only. Content checks and file ordering remain application code.

The design draws on [guarded history](../../README.md#guarded-history-reference),
the line comparison in [diff](../diff.vva) and the scan and shared revisions
of Branch Box at `cf75dfce9`. The implementation and fixture are original.

The [conflict control](controls/conflict.vva) loses a prepared update
after generic lock and object helpers. The [settled twin](controls/settled.vva)
cancels it. Publication keeps the token through index verification and
explicitly cancels, publishes or reports uncertainty. A local copy of
the index at the write boundary avoids a conservative loan refusal.

### Indexed cold export

With the usual grants, `index` forces replay of a `refs 1` store and
publishes `index` via synced `index-next`. Its reply is `indexed COUNT`.
`indexed REV` returns the same archive as `export REV` by seeking directly
to a revision's tree in memory. It still reads all objects under lock.
A missing index gives an I/O error. A changed table, history or object
can give `stale-index` or a decoding error. Rebuild with `index` after
writes. The side file is disposable. Verification and publication ignore it.

The [index](index.vva) has a 1 KiB limit. Its table is `index 1 COUNT`
followed by one decimal byte offset per revision in order, each line
ending in LF. Append SHA-256 over the concatenation of the history
digest, each body digest in slot order (all SHA-256), and the table.
This assumes a trusted builder and private files. It detects accidental
changes and provides no sender authentication. Checkpoint 14 reports
one fresh process per lookup, including engine startup and warm filesystem
caches. These measurements alone cannot establish a speed advantage.

### Review one path

`audit BRANCH TIP PATH` requires the named current tip and compares one
exact path after the same bounded read-only walk. Counts and edits cover
only that path. A path absent on both sides contributes zero to every
count. Missing a tracked empty file produces a remove with a create as
its inverse. The stage 15 mutation substitutes an empty file for a
missing directory entry and must incorrectly report one equal file.
Use the ordinary commit with the same expected tip to accept a batch.

### Stage a group of paths

Send `stage REV COUNT directory` or `stage REV COUNT bundle OTHER`,
then 1–64 unique exact paths on separate lines, followed in the second
form by a complete canonical bundle containing revision OTHER. The
directory form reads the frozen source. Every selected path must differ.
[Selection](groups.vva) keeps all hunks for each selected path, verifies
the intermediate tree, its inverse and the remaining edits against both
borrowed trees. A path collision or budget failure in the intermediate
tree refuses the group. The reply contains length-prefixed `patch`,
`inverse` and `remainder` batches followed by the staged tree archive.
No branch moves. Commit only the desired batch with the expected tip.

### Compare detached archives

`compare serial` and `compare split` take two consecutive tree archives.
Each may contain 64 files and 131,072 payload bytes. These requests
use only the input frame and leave the store unopened. The response is
a batch of at most 128 whole-file edits in path order. Store admission
still checks its smaller tree and payload limits. [Comparison](compare.vva)
pairs paths before splitting the sorted rows between two host-free
arms. Each returns a bounded result at the join. There is no worker
queue. Tests compare every byte with serial output and Python at
Threads widths 1 and 2. Actual overlap is unmeasured.

### Resume a relative transfer

The receiving store supplies `offer`, returning `offer ACTIONS` plus the
32-byte base bundle digest. Send `part OFFSET` followed by that offer to
the sender, starting at zero. Send `append` followed by its reply to the
receiver. Resume with `offset` to get `offset NEXT TOTAL` after a checked
reopen. Use NEXT as the next byte offset. At TOTAL send `install` to replay
the complete delta under lock and publish once. Check the bundle after an
uncertain reply. Use `clear-parts` to discard staging, also after success.

A [part](parts.vva) is `part 1 OFFSET TOTAL`, the base and complete delta
digests, up to 512 delta bytes, then a digest of everything preceding it.
Use SHA-256 throughout. Only the last part may be short. The private
`parts` file stores the accumulated prefix in that envelope at offset
zero via `parts-next`. An unexpected offset, changed digest, stale base
or incomplete installation leaves history untouched. One pending transfer,
1 MiB maximum delta. The sender rebuilds the delta per request and the
receiver rewrites its prefix. Only the transport is incremental.

### Publish a reviewed edit

`lease BRANCH` returns `lease TIP` and 32 bytes of SHA-256 over
`lease BRANCH TIP` with LF followed by the complete tip archive.
`guarded BRANCH TIP ID` takes those 32 bytes then an ordinary batch.
A new ID must match the tip and review token. An identical receipt still
wins on retry. Independent branches may advance between review and commit.
The digest checks file state, branch and revision number, without proving
repository identity or approval by a person. Stage 21 checks both legal
writer orders, a repeated ID and a lost reply after directory sync.

### Pin a reader across reclamation

Use `--entry pinned --grant store=PATH --grant input --grant out`.
Send a four-byte little-endian frame containing `pin REV` with LF. Wait
for the unframed `pinned REV` line. [The reader](pin.vva) now owns a
checked revision in memory and has released the store lock. Close stdin
to receive `inverse N`, N bytes and the tree archive. Bound the wait
in the caller. Other writers and GC can run during the wait. All revisions
remain live. Collection only reclaims abandoned objects and staging files.

Stage 22 separately tests process death and models a local filesystem
where file sync persists contents, directory sync persists name changes
and rename of a synced file is atomic. Before directory sync an old or
new name may survive. Unsynced temporary bytes may be missing or torn.
The checks reconstruct representative old/new states, reopen every
surviving branch and inverse, and collect again. Failed directory sync
after reclamation reports `uncertain`. This is a model under explicit
ordering assumptions, without a physical power interruption.

### Index exchange (23)

`patchset OLD NEW` emits a section per changed path. Unchanged binary paths
are skipped. `apply-set BRANCH TIP ID` takes the concatenated patch after
the header LF and validates all sections against that tip before one commit.
Use `git apply --cached --check -` before `git apply --cached -` in an
isolated matching index. To send staged edits use
`git diff --cached --no-renames --no-ext-diff --no-textconv TREE`.
Only regular 100644, unchanged path spelling, ASCII path tokens without
a .git component, UTF-8 without NUL and the existing hunk rules are
supported. A rename crosses as remove and create. Index identifiers are
syntax hints. Source lines and coordinates decide applicability.
New and deleted files require mode lines and /dev/null for nonempty
content. Mode alone represents an empty file. Up to 64 distinct sections,
128 hunks each, 199888 bytes on export and 200000 including the action
header on import. A duplicate path, binary patch, mode change or bad
preimage refuses the entire action. The regular tree budgets still apply.

### Stored reviews (24)

The materialize entry also accepts "reviewed BRANCH TIP" followed by LF
and the exact 32 bytes returned after the lease header. It checks the head
and token under lock, then releases the lock and exports that snapshot.
It cannot promise the branch stays there. The same empty destination and
Tree Image page and name restrictions apply. Stage 24 uses the pinned peer
to save a snapshot, change live data, restore, reopen and extract it. After
a one-byte working copy change, the inverse from audit restores the archive
as a new revision. The original read grant receives no writes.

### Restartable picks (25)

Send "series BRANCH BASE NAME SOURCE ..." and LF with 1–16 distinct
nonroot revision IDs and a component of at most 45 bytes as NAME.
Reserve NAME-1 through NAME-16 as action IDs for this plan. Inspect the
returned step and submit its exact bytes as a separate ordinary action
(or prefix with preview and LF). Repeat the unchanged series request.
A completed series returns "complete COUNT FINAL_REV" and LF. The
receipts in history and in bundles contain the entire plan. Reusing the
name for a changed plan, skipping a step, moving the unfinished target
or failing the ordinary edit preconditions prevents advancement. Each
successful pick remains committed if a later step fails. Retry lost
replies with the same step bytes or query the plan after reopening.

### Rename review (26)

Send "moves OLD NEW COUNT" and LF followed by 1–32 lines of "FROM TO".
Each source must disappear and each destination must be new. Endpoints
are single-use and bytes must match exactly. The supplied pairing resolves
identical content. The reply contains patch and inverse frames, then both
complete tree archives. Declared renames precede ordinary differences on
the remaining paths. This read-only operation checks the entire forward
and reverse results. Use ordinary remove and create records for a move
that also changes content.

### Export a selection without a commit (27)

Use "stage-git REV COUNT directory" or "stage-git REV COUNT bundle OTHER"
with the same path list and source data as stage. The result is one
raw Git patch. The usual selection checks still cover the entire
remainder. Only selected changes must fit the text subset. The program
reparses the patch against REV and compares the result to the staged
tree before returning it. No action is recorded. The
[fixture](fixtures/selected.diff) omits a binary edit and an unrelated
text edit while removing a tracked empty file.
