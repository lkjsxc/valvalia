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
digest independently. For the first application the caller must also trust
the mapping's parent archive digest. A preceding birth record pins that digest
for subsequent applications.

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

The record holds the child REF and a 73-byte event consisting of `birth-v1`,
LF and the 64 lowercase hex digits of the candidate digest. The LF keeps
plain `advance` and `submit` requests from claiming this action. The record
sync publishes the binding. Recovery can adopt a complete unacknowledged
record by rewriting and syncing it. The 88-byte `head` remains a cache.
Nothing is written under the new tip. The mapping and initial parent archive
remain caller evidence.

* A successful append replies `written N TIP`. A known action with the same
  prior tip, child and digest replies `recorded N TIP` even after later writes.
  These replies acknowledge storage only. Replays need no evidence files.
* A different tuple for that action replies `action-conflict`. A new action
  at an old tip replies `stale N TIP REF`. Both precede object validation.
* A wrong parent replies `not-a-child`. Missing or mismatched evidence and
  incomplete objects give `incomplete` with a reason on stderr. The usual
  `invalid`, `no-history`, `damaged` and uncertain I/O outcomes apply.

Run `sh tools/history-test.sh --compiler target/valvalia` for the native writer.
The [test](../../tools/history-test.sh) compares mid-record, post-sync and
post-head retries with one uncut append. Linux `flock` and `/proc` hold writers
between object staging and append for SIGKILL and contention tests. These
exercise process recovery. Power loss and device ordering remain untested.
