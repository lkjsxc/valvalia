# Checked history repair

Run the `history-change-rules` gate locally from the repository root with a
built compiler, Git, tar, jq and the ordinary Linux gate tools.

```sh
bash tests/change-rules/history.sh target/valvalia
```

To keep both full text and JSON notes after a successful run, append a new
output directory such as `target/history-notes` to this command. The runner
uses relative source names so private paths stay out of the exact IR digests.

## Inputs

The [runner](../history.sh) unpacks two Git trees into a private repository
under `target`. A shallow checkout needs no network or commit history. The
trees contain the entire `examples/history` directories, including the
changes to `main`, `history_store`, `history_write`, `objects`, `revision`
and the birth protocol document. To reproduce the source pack in a clone
containing both commits, run

```sh
git rev-parse \
  25c5649970074cbd66b5adbb2b6d6e0566572120:examples/history \
  2e33378c7217f564f4101a3405e1f53e0aafd510:examples/history |
  git pack-objects --stdout --revs --threads=1 --no-reuse-delta --no-reuse-object \
  > tests/change-rules/history/trees.pack
```

The two tree IDs in the runner bind the content independently of compression.
The commits share the same library and [birth inputs](../../../tools/fixtures/history-birth).
The gate uses the tested compiler's embedded library and those fixture files.
It exports checked IR separately for `main.vva` and `revision.vva`. Shared
functions appear in both roots, so their populations do not add.

## Checked evidence

[The note checks](note.jq) require complete facts and a disjoint, exhaustive
[reachability partition](../../../docs/structure.md#change-notes). A note
limited to one row must fail before any rule consumes it.

| Root | Parent → candidate | Local equal | Modified / added / removed | Affected | Unaffected | Unknown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| main | 176 → 177 | 168 | 6 / 3 / 2 | 11 | 166 | 0 |
| revision | 867 → 872 | 850 | 15 / 7 / 2 | 29 | 843 | 0 |

The compiler instantiates concrete methods with authored contracts even
when the program never calls them. Both roots include `Duration::from_mins`,
`Duration::from_hours` and their callee `Duration::from_secs`. All three
are identical and unaffected across the repair. The revision root also
uses the same two ordered map comparisons for `Vec<u8>` and `String` on
both sides.

Both roots also share `Formatter::pad_with_precision` across the repair.
`HashMap::is_empty` has one instance in `main` and two in `revision`.
For each of ten ordered map types, `revision` uses `ensure_sentinel`,
`key_at`, `position` and the node vector’s `is_empty`. All these instances
are locally equal and unaffected.

Two locally equal bodies in `main` and seven in `revision` still reach
changes, including `verify_birth_v1` through `verify_records`. The latter
root leaves `inspect_birth_v1` unaffected under the checked traversal.

| Root | Authority rows shown | Sites added / removed | Signatures | Layouts / types |
| --- | ---: | ---: | ---: | ---: |
| main | 4 | 18 / 6 | 10 | 9 / 9 |
| revision | 12 | 57 / 21 | 16 | 13 / 13 |

The repair adds no declared ceiling, requires or ensures clauses. The JSON
includes presence changes for five and nine added or removed definitions
respectively. `Store::open` loses one truncate and gains one file sync
and one `directory_open_append` site. The two
truncates in `publish_head` have the same displayed arguments. The second
`reply` in `verify_records` also looks like the first. Counts retain those
occurrences and say nothing about execution order or durability.

## Ordinary rules

The [client](../history.vva) uses the [test library](../rules.vva) to check
ten named transitions on each engine. The generic `--policy` refuses new
host operations, including the intended repair. The repair rule allows only
`ir:put` to gain `directory_rename` and `file_truncate` at the entry boundary,
with no grant changes. Each control is checked both as part of the original
repair and as a subsequent edit to the repaired program.

Each engine stages two revisions, publishes a birth and appends a plain
suffix. Both writer tips are pinned independently of the verifier. The
birth verifier must extend `verified N` with the corresponding writer tip.
The older `verify` keeps its reply. Rolling the head back one record and
retrying must return `recorded` and recover identical bytes. The repair
installs a fresh log inode. A read-only descriptor keeps the original inode
observable without creating another name for it.

The seven controls share the repair's write, retry and recovery rows.
Each runs its own legacy and birth verifiers. On a fork of the birth snapshot
the writer appends the original parent as the suffix revision. Every verifier
must report `not-a-child 2` there through `verify_birth_v1`.

- Renaming the local `last` passes `--refactor` against the repair and the rule
  against both parents.
- Reading the clock leaves both replies identical. The certificate reports
  `clock_read` and grant `4:Clock`. Only this control brings in `std::io::word`.
  Both comparisons require the exact digest of its eight-byte read guard
  (`offset + 8usize <= bytes.len()`). The rule refuses `revision authority`.
- Adding the grant without reading the clock leaves both replies and all
  reachable operations identical. This passes `--policy` against the repair.
  The rule still refuses `revision authority`.
- Returning record one's tip at height two passes `--policy`. Compared with
  the old program, even the affected set and all non-body facts match the
  repair. The rule refuses `suffix` against either parent.
- Returning `verified 1` from the legacy verifier refuses `legacy`.
- Dropping the parent check accepts the invalid fork and refuses `invalid`.
- Adding an unused clock grant to `main` refuses `main authority`.

Missing, malformed or duplicated observations hold the comparison. The
library test also checks empty, unnamed and duplicate expectations against
identical observations. A wrong preimage
refuses recovery. These finite cases leave other inputs, interleavings,
failed syncs and persistence after power loss open.

## Interpreter trace checks

The same runner records calls on the pinned trees. The repair replays the
original verifier on the invalid fork through `not-a-child 2`. On a valid
suffix the repair intentionally extends the old reply, so that trace must
diverge at the output write. The repaired tree then serves as the parent
of the refactor and each negative control. The refactor replays the suffix,
invalid fork and legacy traces to completion.

Both clock controls and the extra main grant differ at entry, even if they
never use the extra capability. The wrong tip, stale legacy reply and
missing parent check differ at their first changed stdout write, calls
88, 82 and 84 respectively. Call zero is the entry manifest.
All eleven rows compare [certificate replay](../../../docs/structure.md#certificate-replay)
with a direct run. The refactor skips candidate execution in the certificate
and agrees on all three direct replays. Dropping the sole changed instance
`ir:verify_records` would falsely predict that the stale tip is preserved.
The refactor also tests parent binding since it matches the original calls
but has different exact IR.

For the intentional change, the request names call 88 and the exact move
from `verified 2` to `verified 2 SUFFIX`, each followed by a newline.
[The writer oracle](../history.vva) supplies the suffix. The repair
consumes finish and end of input. A stale birth tip, a second write, the
wrong preimage and a misplaced request each fail.

The [stream fixture](streams.vva) replays a nonzero status, scalar return,
binary input, clock and argument bytes after the granted directory moves.
An altered record must fail integrity checking before any output.
See [interpreter traces](../../../docs/language.md#interpreter-capability-traces).

## Rechecking the pins

A library change can change the checked instances in either historical root.
Use the retained JSON from the runner, or its printed work directory on a
failed pin. To regenerate a missing note there, set `dir` to the work directory
and run the following from the repository root for each root.

```sh
for root in main revision; do
  target/valvalia certificate "$dir/repair-$root.vvair" --against "$dir/before-$root.vvair" \
    --no-store --format note-json --limit 10000 > "$dir/before-repair-$root.json"
  grep -c '^fn ' "$dir/before-$root.vvair" "$dir/repair-$root.vvair"
done
```

Recompute the arrays in `repair` in [note.jq](note.jq) and inspect the
actual sites before updating a pin. Reconcile any change with the checked IR,
including repeated calls, and rerun the full script.

```sh
jq '.counts as $n | $n.by_kind as $k |
  [.changes[] | select(.kind=="instance") | .identity] as $local |
  {definitions: ($n|[.identical,.modified,.added,.removed]),
   contracts: ($k|[.authority,.ceiling,.requires,.ensures,.signature]),
   types: ($k|[.layout,."type-identity",.destructor]),
   partition: (.impact|[.affected.count,.unaffected.count,.unknown.count]),
   sites: (.operation_sites|[(map(.added|length)|add), (map(.removed|length)|add)]),
   callers: ((.impact.affected.instances - $local)|sort),
   operations: .operation_sites}' "$dir"/before-repair-*.json
```
