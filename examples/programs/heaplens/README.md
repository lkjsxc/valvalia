# Heap Lens

Heap Lens explains which roots and fields keep a buffer live in a synthetic
snapshot. Run from the repository root with `VALVALIA_COMPILER` set to an
executable with its library beside it. The comparison commands also need
Python 3 and rustc on PATH. Only the owner reads stdin and writes stdout.

```sh
p=examples/programs/heaplens
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/document.heap"
{ cat "$p/fixtures/document.heap"
  printf '?joined forward inspect 30 doc\n?joined forward savings doc cache\n?joined forward release 30 3\n'
} | "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant threads=4
```

Closing `doc` leaves buffer 30 reachable through `cache` and its `recent`
field. The first command in the pipeline asks for that proof. The next
shows that the 4096-byte buffer needs both removals. The last finds all
smallest root sets that free it. There is one option, `cache doc`, freeing
three objects and 4128 bytes.

## Snapshot format

Use one record per line with whitespace between words. Blank lines are ignored.
Separate snapshots with LF, three hyphens, LF. Each snapshot ends with one
dot on its own output line, after any number of query replies. The whole
input may contain up to 1 MiB of UTF-8. Dump errors give a one-based line
within the snapshot, or zero for stream errors. Query errors use
`error CODE`. The next query can still run.

* `object ID SIZE CLASS` declares an object. At least one is required.
* `root NAME ID` binds a unique name. At most 64 roots are allowed.
* `edge RULE FROM FIELD TO` is a strong reference.
* `weak RULE FROM FIELD TO` records a non-marking reference.
* `map RULE MAP KEY VALUE` marks VALUE one round after both inputs are live.
  The inputs may coincide. A cycle through VALUE cannot supply a missing
  input. All rule kinds share one ID space.

Forward references work. Decimal object IDs are 1 through 4096 and unique rule
IDs are 1 through 8192. Sizes and their sum must fit an unsigned 32-bit byte
count. Names, fields and classes contain 1 to 64 ASCII letters, digits, hyphens
or underscores. The dump reply lists counts (objects, bytes, roots and rules)
and the resolved records in ID or name order.

## Queries

Each query starts with `?` and occupies one line except for replay evidence.
With no query the default is `?dump`. Output is written one query at a
time. Repeated or expensive queries can produce much more output than input.

Append `?live` to see each object with its minimum depth or unreachable status.
Totals list live count, live bytes, unreachable count and unreachable bytes.
Queries are separated by question marks. Each uses the same immutable dump.

`?why ID` prints one reason per necessary object in depth then ID order.
At depth zero the alphabetically first root wins. Otherwise take the lowest
rule ID at the first possible depth. Each line starts with depth and object
ID, followed by `root NAME`, `edge RULE SOURCE FIELD` or `map RULE MAP KEY`.
Use `?replay ID` followed by these lines to verify the canonical proof. A
missing or unreachable object has no proof.

`?omit NAME ...` lists the number, bytes and IDs of objects lost when those
roots disappear together. `?rank` orders single removals by decreasing bytes,
then name. For the document fixture either root alone retains the buffer.
Removing both frees 4128 bytes. In `fixtures/weak.heap`, removing doc frees 10
of 11 bytes. Run the check command with `--mutant` to check the oracle against
a temporary version that ignores the key.

`?fields` groups the chosen reasons by field, with separate root and map
groups. Each line gives count and bytes. The retained line sums all groups.

## Rounds and diagnostics

`?audit [NAME ...]` omits the named roots, runs both the full scan and the
waiting index and compares every frontier with its chosen reasons. Step zero
lists roots. The final empty step establishes closure. The two cost rows give
rounds and visits. A scan visits every rule per round, including weak links.
The index counts a visit for each distinct live input of a marking rule.

`?serial` and `?reverse` accept the same omissions as audit. Four partitions
own rules by ID modulo four. Each batches row gives the round and one
`partition=unique-inputs/proposals` pair per worker. Reverse consumes the
same batches in reverse order, including their contents, after recording
them in partition order.

`?switch A B` stops the query omitting A after its first join. A new query
omitting B rejects the old replies and a future step before applying either.
It finishes on the reused index, then reruns all roots and compares with a
fresh team. Query versions belong to one team within one snapshot.

`?limit N [NAME ...]` allows 0 to 4097 joined steps. A complete result
includes reasons, classes, fields and losses. Until a whole round produces
no new IDs the only reply is `unfinished STEPS`. This also applies to a
zero budget with no active roots. `?fault duplicate` and `?fault missing`
exercise rejection of an extra or missing receipt before any marks change.

`?scan [NAME ...]` and `?wait [NAME ...]` each return rounds, visits, live
object count, bytes, sum of depths and sum of chosen non-root rule IDs.
From stage 11 the harness times a 128-object chain and 126 shared-key
entries with two roots. Each process answers four queries (omit none, doc,
cache, both). Python times wall seconds through stdout collection. Native
and Rust run prebuilt executables. Interpreter time includes loading and
checking freshly emitted IR. Expect process startup and load noise.

## Joined queries

Use `?joined MAPPING COMMAND`. Choose `serial` to rehearse, `forward` for
joined rounds or `reverse` to reverse the physical worker assignment at
every round. The four logical partitions and the order of collected results
stay fixed. `--grant input --grant out` enable the streams. Add
`--grant threads=N` to allow up to N threads. The default is one.

* `limit N [NAME ...]` and `fault duplicate|missing` also show each
  `partition ID FIRED PENDING VISITS` followed by the three shutdown totals.
  These count marking rules, including rules that lost a tie. A partial run
  exposes only its status and worker counters.
* `switch A B` runs the stopped-query exercise with this assignment.
* `inspect ID [NAME ...]` omits names and explains one object. Incoming
  rules are chosen, tied, later, ignored (weak), or blocked by the listed
  missing inputs. A live back edge alone cannot start a cycle.
* `compare [NAME ...]` reports losses and changes in depth or immediate
  reason. Unchanged and already-dead objects are counted separately.
* `class CLASS [NAME ...]` groups retained, released and previously dead IDs
  with counts and bytes. Shared ancestors in the surviving proofs appear once.
* `savings [NAME ...]` compares combined and single removals. For each lost ID,
  `sufficient` lists every selected name whose removal alone would free it.
  Zero, one and multiple such names give the disjoint byte totals `joint`,
  `unique` and `overlap`.
* `release ID TRIALS [NAME ...]` finds all ways to free a target by removing
  the fewest roots. Here names restrict **which roots may be removed**.
  All are eligible by default. `minimum N K` gives removal count and number
  of solutions. Each `option COUNT BYTES NAME ...` gives total loss, ordered
  by increasing bytes then name sequence. `protected` includes a proof
  using only ineligible names. An initially unreachable target gives
  `already-dead`.

Release searches in order of removal count. Every solution must break the
current proof, so only the eligible names in that proof need a branch.
The search deduplicates sets before solving them and finishes the whole
first successful level. The trial limit of 1 through 1024 counts complete
queries, including the original roots. An over-budget level yields only
`unfinished trials`. The number of possible combinations can grow
exponentially. For `fixtures/pairs.heap`, `?joined forward release 5 7`
finds four two-name choices and a budget of six is insufficient.

In `fixtures/join.heap`, worker 1 discovers map 2 at depth one. Worker 3
discovers key 4 at depth two. Worker 0 keeps the first input across joins
and proposes buffer 5 at depth three. Two rules discover buffer 7 at depth
four. Rule 5 wins. Step five proves closure.

The heap borrows names from the input throughout. Workers share a read-only
frontier and routing table. Each copies the interested numeric IDs into
its inbox and keeps private slots with input IDs and depths. After
`std::slice::par_for_each` joins, the owner takes each owned batch,
including its vector of proposals and their numeric evidence. Names are
resolved at the owner. No name or proposal vector needs cloning. Query
changes copy the root mask and reset the slots. A future pool with phases
could handle the dispatch, reply collection and restart in `workers.vva`.
This version uses only the slice helper and `Threads`.

## Reproduction

```sh
p=examples/programs/heaplens
mkdir -p target
rustc --edition=2021 -O "$p/reference.rs" -o target/heap-rust
{ cat "$p/fixtures/join.heap"; printf '?joined forward limit 5\n'; } | target/heap-rust
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
python3 -B "$p/check.py" interpreter --through 13 --mutant
python3 -B "$p/check.py" native --through 13 --mutant
```

The Rust comparison covers dump parsing and errors, scan and wait measurements,
and the tested joined limit and fault commands on well-formed snapshots.
It uses scoped threads for parallel assignments. Python intersects all
closed sets for up to ten objects, uses a queue on larger heaps, relaxes
depths independently and enumerates root subsets on small cases.

For short runs, pass `--section core`, `--section timings`,
`--section controls` or `--section threads`. The last section can also be
split with `--width 1`, `--width 2` and `--width 4`. By default all applicable
sections and widths run. The six ownership and authority controls include
passing twins. Five have Rust comparisons. The last checks valvalia's
restriction on sending the owner's output grant into a parallel arm.

The thread check looks for `par` in freshly emitted valvalia IR. On Linux
it samples the native child's `/proc/PID/task` count during 96 repeated
synthetic queries and checks all output. Sampling can miss brief peaks.
A grant sets a maximum and the interpreter may run serially. The harness
uses a 45-second deadline for ordinary compiler and workload subprocesses,
25 seconds for the sampling loop and shorter deadlines (5 to 20 seconds)
for individual controls.
