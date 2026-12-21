# Birth archives

## Read-only inspection

[`inspect_birth_v1`](revision.vva) compares one supplied application with a
stable, offline snapshot. Keep the expected log tip, parent REF and parent
archive digest independently of the submitted archives. The reader takes
these expectations from stdin. A mapping derived from the submission alone
can establish only internal consistency. A read-only grant cannot freeze
concurrent changes or establish a live tip.

### Manual native replay

Run the [Python 3 test](../../tools/history-birth-test.py) from the repository
root. This is a manual fixture. The native gate image omits Python.

```sh
python3 -B tools/history-birth-test.py --compiler target/valvalia
```

The test builds disposable legacy objects and a log from the original
[r0](../../tools/fixtures/history-birth/r0) and
[request](../../tools/fixtures/history-birth/request/001-refund.json) at
`a403658e3d267401d8ad884d25bdbb605fdd10f1`. These files retain the exact
bytes of `tools/fixtures/history-revision` at that revision. Even a renamed
command in a comment changes the revision ID. Keep this copy independent of
the current history tests. The candidate adds `notes/refund-request.json`
as ordinary file bytes. Both revisions have zero compiler requests.

Replay checks the [frozen mapping](../../tools/fixtures/history-birth/mapping.json),
the entry's grants and reachable operations, and both input directories before
and after each inspection, including refusals and repeats. The optional
[archive generator](../../tools/fixtures/history-birth/generate.py) takes the
reviewed external adapter directory and a new output directory. Replay uses
only the checked-in fixtures. A separate writable copy exercises two
successive publications, retries, damaged objects and invalid mappings.
The verifier tests remove the evidence directory and rebuild checksums for
substituted archives, unrelated lineages and incorrect file projections.

### Inputs

To use an existing copy of this snapshot, export `VALVALIA_HISTORY_STATE` to
the directory containing `log` and `objects/`. The evidence directory contains
`parent.archive` and `candidate.archive`.

```sh
export VALVALIA_HISTORY_EVIDENCE="$PWD/tools/fixtures/history-birth"
target/valvalia build examples/history/revision.vva --library-dir library --no-store \
  --entry inspect_birth_v1 --grant input --grant output --grant errors --grant status \
  --grant root=env:VALVALIA_HISTORY_STATE --grant evidence=env:VALVALIA_HISTORY_EVIDENCE \
  -o target/inspect_birth_v1
target/inspect_birth_v1 < tools/fixtures/history-birth/mapping.json
```

Stdin holds one JSON object of at most 8,192 bytes, through EOF. The schema
`fixture-vvarev-birth-map/1` and source pin in the fixture select this profile.

* `expected_legacy_tip` and `parent_legacy` must match the checksum and REF of
  the entire log, exactly one initial record with no event or tail. An absent
  `head` is allowed. A present one must match the canonical 88 bytes for
  index zero, log length, tip and checksum or inspection refuses with
  `LEGACY_HEAD`. Inspection takes no lock and performs no recovery.
  `child_legacy` must name a revision with that REF as its sole parent.
  The [object reader](objects.vva) rehashes both records and every referenced blob.
* `parent_archive_sha256` and `candidate_archive_sha256` identify the exact
  archive bytes. These, the log tip and legacy object IDs are 64 lowercase
  hexadecimal digits. V1 references carry the `sha256:` prefix and hash
  domain-framed canonical bytes.
* `parent_roots` and `candidate_roots` each require `text`, `lineage`,
  `conflicts`, `source` and `revision`. The candidate must extend the exact
  anchor, journal and application sequence by one application matching
  `intent` and `binding`. Both complete file maps must agree with the
  corresponding legacy objects, including unchanged files.
* `compiler_admission` must be `not_evaluated`.

### What the reply establishes

The [archive reader](birth/archive.vva) validates the ordered, hash-checked
object and authored-base tables and rejects missing or unused entries.
[Journal replay](birth/journal.vva) reconstructs the five roots and occurrences
from a lineage-free anchor. Each birth requires the immutable declaration for
that authored intent, entity and ordinal, and the contextual birth witness
for the actual event. A move requires the same exact version at the authored
base and the application site. An authored base can be on a separate branch
with the same anchor. A no-op preserves the expected text.

This profile supports whole-file births of nonempty bytes, explicit moves and
no-ops. Each archive is bounded to 64 MiB. The legacy file, tree, count and
path limits apply. Paths use printable ASCII components and also exclude
backslash and colon. Executable kinds, legacy requests, unrelated history
and further operations after a conflict are refused.

A matching candidate replies `offline_match_resolved` or `offline_match_unresolved`.
The latter preserves a duplicate birth with two distinct contextual witnesses
in the conflict root. A mismatch replies `refused REASON`. Every reply ends
in `compiler_admission=not_evaluated`. An I/O failure reports `uncertain` on
stderr and exits 1. The child appears only in the supplied objects. Neither
match acknowledges a store action. Inspection has no compiler or writable
directory grant and makes no admission or publication decision.

## Publication

[`publish_birth_v1`](revision.vva) writes to a history used for storage
experiments. Use `submit` for compiler admission. The writer can record either
a resolved or an unresolved application. It has no compiler grant.

Use [`put`](../README.md#history-revisions-and-the-candidate-gate) to store
the parent and child revisions first. Initialize the history at the parent.
Supply the same evidence files as for inspection plus `mapping.json` in the
evidence directory. Keep the expected tip, child REF and candidate archive
digest independently. The candidate digest fixes the parent archive as well.
The cumulative journal and application sequence determine the prefix before
the last application, including its exact object and authored-base closure.
The caller chooses the first anchor. Each adjacent birth pins the parent
archive digest to the preceding event.

Legacy records may precede the first birth. A plain action after a birth
ends the run, even if it keeps the same REF. A new birth at that tip replies
`incomplete` with `BIRTH_GAP` before staging. Known actions and stale tips
still settle first.

```sh
target/valvalia build examples/history/revision.vva --library-dir library \
  --entry publish_birth_v1 --grant input --grant output --grant errors --grant status \
  --grant root=env:VALVALIA_HISTORY_STATE --grant evidence=env:VALVALIA_HISTORY_EVIDENCE \
  -o target/publish_birth_v1
printf '%s %s %s %s\n' "$ACTION" "$TIP" "$CHILD" "$ARCHIVE_SHA256" | target/publish_birth_v1
```

The [store](history_store.vva) locks and recovers the log before checking the
action and tip. For a new action at the current tip, the writer releases the
lock, rehashes the legacy revisions and checks the parent link, mapping, both
archives and file projections. It puts the exact candidate bytes under
`objects/ARCHIVE_SHA256` with the object lock. That lock is released before
the writer reopens the history, repeats both checks and appends one record.
A crash or a lost race can leave an unreferenced object. The protocol assumes
immutable objects, cooperating writers and no concurrent garbage collection.
During initialization `put` holds the history lock and marks `.objects-init`
before creating `objects/`. It clears that mark after syncing the root.
An interrupted initialization can recreate an empty directory. A populated
one is preserved.

The record holds the child REF and a 73-byte event consisting of `birth-v1`,
LF and the 64 lowercase hex digits of the candidate digest. The LF keeps
plain `advance` and `submit` requests from claiming this action. The record
sync publishes the binding. Recovery can adopt a complete unacknowledged
record. The 88-byte `head` remains a cache. Nothing is written under the new
tip. The mapping and initial parent archive remain caller evidence.

* A successful append replies `written N TIP`. A known action with the same
  prior tip, child and digest replies `recorded N TIP` even after later writes.
  These replies acknowledge storage only. `written` checks the transition
  at this tip. It makes no claim about earlier projections or ancestry.
  Replays need no evidence files.
* A different tuple for that action replies `action-conflict`. A new action
  at an old tip replies `stale N TIP REF`. Both precede object validation.
* A wrong parent replies `not-a-child`. Missing or mismatched evidence and
  incomplete objects give `incomplete` with a reason on stderr. The usual
  `invalid`, `no-history`, `damaged` and uncertain I/O outcomes apply.

## Store verification

Point `VALVALIA_HISTORY_STATE` at a stable snapshot of `log` and `objects/`.
[verify_birth_v1](revision.vva) takes a read-only grant and no input.

```sh
target/valvalia run examples/history/revision.vva --library-dir library --no-store \
  --entry verify_birth_v1 --grant output --grant errors --grant status \
  --grant root=env:VALVALIA_HISTORY_STATE
```

The verifier checks every frame through EOF, the links and action uniqueness,
then rehashes each legacy revision and blob and checks the single-parent chain.
For each birth it rehashes the named archive and validates the full replay.
The first archive may already contain several applications. Replaying all but
the last supplies the parent file map. Each later birth must extend the exact
previous archive by one application, so its parent map was checked at the
preceding record. Both endpoints must be request-free and match every file.
Every plain suffix record must also advance to a single child. Repeating the
same REF gives `not-a-child N`, even though plain `advance` accepts it. A
birth beyond a valid plain suffix gives `incomplete N` with `BIRTH_GAP`.

* `verified N TIP` reports the index and digest of the final checked frame,
  including any plain suffix. `no-history` means an absent or empty log.
  `no-birth` means a complete legacy chain without a birth.
* A malformed log, including an incomplete tail, gives `damaged`. A broken
  revision parent gives `not-a-child N`. An invalid event, object, projection
  or lineage gives `incomplete N` and a reason on stderr. I/O failure gives
  `uncertain` on stderr and exit 1.

All verdicts except `uncertain` exit 0. Automation must check stdout.
Retain the expected `N TIP` independently from a trusted writer's `written`
or `recorded` reply under the protocol below. Compare the entire success
line against `verified N TIP` for that snapshot. An older action's `recorded`
identifies its own prefix. Equal heights can have different tips. Never take
a trusted tip from `verified` itself. The verifier checks internal consistency
of the whole chain without reading `head`, locking, repairing or deciding
admission. A complete record can be visible before sync.

### Checking a saved receipt after later writes

Keep the original writer reply outside the store. To accept a newer snapshot
only if it contains that acknowledged prefix, feed the saved line to
[`verify_birth_receipt_v1`](revision.vva) on the same stable read-only snapshot.

```sh
target/valvalia run examples/history/revision.vva --library-dir library --no-store \
  --entry verify_birth_receipt_v1 --grant input --grant output --grant errors --grant status \
  --grant root=env:VALVALIA_HISTORY_STATE < receipt.txt
```

Supply one `written N TIP` or `recorded N TIP` line through EOF, with an
optional final LF. Use single spaces, a canonical unsigned decimal index
(0 through 18446744073709551615) and 64 lowercase hex digits. Other
inputs, including a verifier reply, give `invalid`.

After checking the log through EOF, the verifier compares frame N with the
receipt. A missing or short log gives `missing-index N`. A different tip at
that index gives `tip-mismatch N`, even if both branches have the same
revision IDs. These refusals precede object checks. A match still requires
the full verification above, including at least one birth and all later
records. Only `verified M FINAL_TIP` succeeds, where M is the last index
in this snapshot and may exceed N.

The caller must trust the receipt's origin. A match binds the prefix through
N under the digest assumptions below. It cannot distinguish two valid
extensions of that prefix or establish the latest durable tip.

### Verification costs

Legacy `verify` can recover the store and checks the revision chain, ignoring
birth events and archives. It still returns `verified N`. The offline
[`snapshot`](history_store.vva) holds records and the action index in memory
with no total log bound. Replaying cumulative archives for N adjacent births
can visit O(N²) applications.

## Crash model and proof obligation

Start from a durable history prefix and initialized `objects/`. Assume
cooperating writers using this protocol, immutable object contents, no
external aliases or deletion of data, and unambiguous digests. The cache
`head` may be absent or reverted to an earlier valid boundary. An unresolved
sync failure from an older writer without pending marks is outside this
starting condition.

Track visible and durable file bytes and directory entries separately.
Each write may stop partway. A successful sync persists fresh changes to
that file or directory. Failed syncs give no reply and may leave clean
cached changes that later bare syncs skip. Rename exposes a complete staged
file atomically. Process death drops its locks and retains visible state.
Power loss drops all processes, selects surviving unsynced names and bytes
independently, and may tear an unsynced append. A synced prefix survives.
Private stages are discarded before reuse. Pending marks need only survive
in the visible state until sync succeeds. After power loss the surviving
names are durable and a stale mark can cause an extra publication.

1. Under the history lock, recover, then settle the action and expected tip.
   Return known, conflicting or stale results first. For an eligible request
   release the lock and validate the child and evidence.
2. Under the object lock, finish any pending publication before reuse.
   Sync a private stage, write its 32-byte ID to `objects/.lock`, rename
   without replacement, sync `objects/`, then clear the mark. If interrupted
   with the name present, rehash, stage and sync identical bytes, replace
   that name and sync the directory again. A short mark precedes rename.
   Reuse also syncs the directory. Release the lock before returning to
   history. The mark covers a child REF or blob even when reusing an archive.
   Outside this protocol, an oversized or wrongly hashed pending object
   makes `Objects::lock` return `incomplete` until the store is repaired.
3. Recover and settle again under the history lock. Only the still-current
   tip can advance. Append and sync one frame. Sync a staged head, mark
   `lock` nonempty, rename the head, sync the root and clear the mark before
   replying. Republish a marked head even when it matches.
4. Recovery checks framing, links, actions and any present head boundary.
   Only an unconfirmed torn tail can be trimmed. For a missing or lagging
   head, copy all complete frames to `.log-next`, sync, rename over `log`,
   sync the root and reopen the new inode before publishing the head.
   Each recovery step can itself be interrupted.

**Acknowledgement survival.** For every `written N TIP` or `recorded N TIP`,
every continuation through crashes and recoveries retains the exact log
prefix through N and the durable archive, child REF and blobs of each birth
in it. An action occurs at most once. Its exact tuple retries as
`recorded N TIP` even after later appends. A complete frame eligible for
adoption must already have durable dependencies. The prefix survives even
without a head. Any surviving head names a boundary of the durable log.
At reply the durable head matches the current log boundary.

Run `sh tools/history-test.sh --compiler target/valvalia`. The
[live tests](../../tools/history-test.sh) cut both engines after head rename,
during recovery and after log replacement, including a deleted head. They
also compare sibling tips, refuse a lineage gap and exercise pending object
reuse. Native tests add SIGKILL and writer contention. The
[breadth-first explorer](../../tools/history-crash.c) runs to closure for
two requests at one durable tip, one append slot, two archives and a shared
child REF and blob. It tries identical tuples, conflicting tuples for one
action and distinct actions, including both retry orders. A client can
re-put lost child objects before retry. Mutations must yield shortest
counterexample traces. The [Lean proof](../../formal/README.md#history-crash-protocol)
covers arbitrary log lengths and finite continuations under the assumptions
above. Refinement from the implementation and the behavior of the kernel
and storage device remain unproved.
