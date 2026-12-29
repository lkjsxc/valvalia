# Lock Plan

Read batches from standard input. A line containing just a dot ends a batch.

Start each batch with one command, then give the releases and projects in
that order. The last batch may end at EOF. Use LF and separate fields by
spaces or tabs. Blank lines are skipped and still count toward line numbers.

```text
update
release app 1 codec 1 2
release app 2 codec 1 2
release codec 1 io 1 1
release codec 2 io 2 2
release io 1
release io 2
project tools app 2 2
old app 1 codec 1 io 1
.
```

A release has a name and version. A project has just a name. Finish either
line with zero or more triples of package, minimum, maximum. Both bounds
are inclusive. Each old line adds name and version pairs to the preceding
project. A name can occur only once in a project's lock.

* `list` takes only releases. It sorts them by ASCII name and numeric version.
* `check` checks the supplied lock against all reachable requirements.
* `solve` returns the first solution, deciding names in ASCII order and
  trying the newest matching release first.
* `update` searches all solutions. It first minimizes old entries lost or
  changed, then new entries. The greatest version vector in ASCII name
  order wins ties. Absence is zero, including in the printed deltas.

Use `budget N` before the first project to change the 4096 trial budget
per search. A search stopped early prints `limit search` even if some
candidate worked. An exhausted search without a solution prints `impossible`.

Add `why NAME` to a project for a shortest explanation. Each step shows
all incoming ranges from that parent, in numeric order, followed by the
selected name and version. The first step uses the project as its parent.
Equally short paths are compared by their complete sequence of names.
`loops` lists distinct names hit a second time on a simple path from any
root, including paths that continue past the target. Duplicate edges share
a visit. Beyond 512 visits, including repeated names at cycle boundaries,
`limit paths` replaces both explanation lines. This leaves the lock intact.

## Limits

The stream keeps at most 8192 input bytes per batch plus one lookahead
byte and a 4096-byte input block. Overlong batches drain to the next dot.
Use UTF-8 and names of 1 to 24 ASCII letters, digits, underscores or hyphens.
Versions and explicit budgets are decimal 1 through 9999. Each batch can
contain 12 package names including old or missing packages, 24 releases,
32 distinct projects, and 96 requirement triples including all roots.
Diagnostics on fields give a one-based line and byte column in the batch.

`report` updates every project and emits one `uses` row per selected
name. An impossible or incomplete search contributes nothing. The
`count` lines reuse borrowed catalogue names after the owner drops
the project strings and temporary rows. The two-lifetime writer receives
both names through a generic method. The owner projects the package by
checking the index and reading the field explicitly.

## Manifest requests

`ask` solves the same update using one serial slot per project. The
version index contains release keys in catalogue order. A worker chooses
the next release, suspends the search and sends one owned request. Between
passes the owner copies just that manifest into a table. Workers see a
read-only table during the next pass. They retain IDs, ranges and decisions
between calls. Each slot keeps its own undo log, incumbent and trial count.

In the trace, projects are numbered from zero in input order and requests
from one within each project. An `ask` or `accept` line contains project ID,
request number, package name and version. A `done` line names the finished
project ID. The final project sections are always in input order.

`share` groups requests by the exact release key after every pass.
`read NAME VERSION WAITERS` marks the first load. `hit` marks reuse
in a later pass. The `reads` total excludes parsing and final checks.
Two releases of one package occupy separate cache entries. Empty
manifests have an explicit loaded bit, so a leaf is loaded just once.

For delivery tests use `test` and put `inject NUMBER ACTION` after a
project line. The action runs when that project requests manifest NUMBER.
The selector is a captured predicate kept at the owner. `hold` delays a
reply by one pass. `repeat` sends an extra copy in the following pass.
`cross` sends a copy to the next project, wrapping around if needed, and
has no effect with one project. `number` or `key` first sends a copy
with a changed request number or version. `cancel` retires just this
waiter. Each original reply is still delivered. A worker logs every
acceptance and refusal, including duplicates that arrive after completion.
An `ignore` line gives the recipient before the rejected reply fields.

A line containing `audit` before the first project in a request run
prints a final reconciliation. Each request must end in exactly one
acceptance or cancellation. Every delivery, including copies and delayed
replies, must end in an acceptance or an ignore. The owner checks these
identities even without the audit line. Before printing a winner the
owner walks from the roots again using the original release manifests.

## Comparing loads

`full` copies every manifest into a private snapshot per project.
`demand` uses the shared cache with trace output disabled. Both print the
same lock and change sections as `update`, preceded by batch counters.
A trial assigns a matching version. A backtrack withdraws that assignment,
including after scoring a solution. A request is a round trip for a release
the worker has not yet accepted. A read loads a dependency list, even an
empty one. An accepted fact remains usable by its recipient across rollbacks.

Bytes are a logical transport model. Count eight bytes for each integer.
A manifest has a three-word header (package ID, version, length) and
three words per edge. Charge one such transfer per load, and a four-word
ticket in each direction per request. The immutable table is borrowed
during a pass. The common index, result and trace are excluded. These
figures do not measure allocation, hardware traffic or standard I/O.

[The timing case](fixtures/speed.in) has four projects, eight names and
two releases per name. Following the upper chain reaches a constraint
from h back to a at the last step. The timing script checks every byte
against complete-assignment enumeration. It reports medians for three
processes per mode and engine. Each process runs three batches in the
interpreter or 600 in native code and Rust, to amortize process startup.
The interpreter reads freshly emitted IR. Compilation is outside the
interval. The reported ratios compare milliseconds per batch.

## Compiler checks

[The six source pairs](mistakes.py) start with small working programs in
[mistakes](mistakes/). Each program runs before a single replacement.
The harness checks the compiler's first diagnostic, location and reason,
and Rust's first error code for the five shared cases.

| Edit | Expected valvalia result | Rust |
| --- | --- | --- |
| Keep the short-lived project field | E_BORROW | E0515 |
| Return a name in a local catalogue | E_BORROW | E0515 |
| Push onto a path with an active reader | E_BORROW | E0502 |
| Reuse the moved request | E_MOVE | E0382 |
| Pass one mutable stack as both workers' stacks | E_BORROW | E0499 |
| Move a stdin read into a parallel arm | E_AUTHORITY | valvalia grant only |

[The scoring control](mutant.py) copies product sources under `target`
and changes the objective to count only changed roots. The supplied app
upgrade must then pick codec 2 and io 2 on the false tie, while a second
root forcing codec 2 makes both programs agree. Both locks are reachable.
A compiler failure or an unrelated difference fails this test.
