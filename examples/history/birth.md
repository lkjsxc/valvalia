# Read-only birth inspection

[`inspect_birth_v1`](revision.vva) compares one supplied application with a
stable, offline snapshot. Keep the expected log tip, parent REF and parent
archive digest independently of the submitted archives. The reader takes
these expectations from stdin. A mapping derived from the submission alone
can establish only internal consistency. A read-only grant cannot freeze
concurrent changes or establish a live tip.

## Manual native replay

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
only the checked-in fixtures.

## Inputs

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

## What the reply establishes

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
