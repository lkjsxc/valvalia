# Build Inbox

Replay an offline build history and select a failure to inspect next. The
[entry](main.vva) only reads stdin and writes stdout. It never runs a build
or contacts a session manager.

From the repository root, set `VALVALIA_COMPILER` to a built valvalia binary.
Run the [demo](demo.txt) with exactly these two grants.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/buildinbox/main.vva \
  --engine interpreter --grant input --grant out < examples/programs/buildinbox/demo.txt
```

At event 7 the selection is `C 1`. Three tasks need both A and B.
Fixing either one alone leaves all three waiting. Fixing C releases P.

## History format

Declare 1 to 16 tasks in topological order, one per line. Separate declarations
from 0 to 256 events with a line containing only `--`.

```text
NAME DURATION [PREREQUISITE ...]
--
start NAME ID
line NAME ID FILE ROW COLUMN CODE MESSAGE
exit NAME ID STATUS
inspect
next
retry NAME NEW_ID
```

Names are unique, case-sensitive and contain 1 to 24 ASCII letters, digits or
underscores. Dependencies must be distinct earlier names. Durations are decimal
integers from 1 to 1,000,000 in a common unit. The longest path can total
16,000,000. Declaration fields allow runs of spaces. Events use one space
between fields. FILE and CODE are nonempty tokens. ROW and COLUMN are positive
decimal strings without leading zeros. MESSAGE is the entire nonempty remainder.
All five diagnostic fields must match exactly, including spaces in the message.

Use printable ASCII with LF or CRLF, up to 256 bytes per line excluding the
terminator. The final newline is optional. Input storage allows 273 lines of
258 bytes each plus a byte to detect overflow. Task sets use the low 16 bits
of an unsigned integer. Attempts, diagnostics and queue entries are bounded
by the event count. A full snapshot per event can repeat output quadratically.

- A task waits until its first start. Both start and retry require every direct
  prerequisite to have succeeded. Start can replace any current attempt.
  Retry additionally requires a current failure. Replacement clears all prior
  status, diagnostics and acknowledgement for that task. Other tasks keep their
  current attempts.
- IDs are decimal integers from 1 to 1,000,000,000. A task can use each ID once.
  Other tasks may use the same ID. Exit takes a decimal status from 0 to 255.
  Zero means success. Lines and exits without a matching running attempt count
  as late, including repeats after an exit.
- Inspect reads all states. Next acknowledges one unacknowledged failure.
  [Ranking](rank.vva) maximizes the number of waiting tasks that would become
  runnable if only that failure succeeded. Ties favor a longer path to a leaf
  including the failed task, then an earlier failure event, then a smaller
  declaration index. Distinct exits in this stream always have distinct indices.

## Output

Each accepted event emits an event row and all current failures in declaration
order. Each failure is followed by its groups in order of first occurrence.
Inspect appends one task row per declaration and a totals row.

```text
event NUMBER WAITING SUCCEEDED LATE_LINES LATE_EXITS PICK_NAME PICK_ID
failure NAME ID STATUS FAILED_AT SEEN PATH DOWNSTREAM BLOCKED RELEASED RELEASE_COUNT LINES GROUPS
group COUNT FILE ROW COLUMN CODE MESSAGE
task NAME ID STATE MISSING LINES GROUPS
totals WAIT_COUNT RUN_COUNT SUCCESS_COUNT FAIL_COUNT UNSEEN_COUNT RUNNABLE
error LINE REASON
```

Event and input line numbers start at 1. Late counts are cumulative. A missing
selection is `- 0`. SEEN is `true` or `false`. LINES counts duplicates.
STATE is `waiting`, `running`, `succeeded` or `failed`. Waiting tasks have ID 0.

Set fields are decimal masks with bit 0 for the first declaration. WAITING and
SUCCEEDED reflect current state. DOWNSTREAM includes every transitive dependent.
BLOCKED follows paths through waiting tasks only, stopping at any task already
started. RELEASED includes direct dependents missing only this failure.
MISSING lists unmet prerequisites for waiting tasks and is zero otherwise.
RUNNABLE lists waiting tasks with no missing prerequisites.

The [parser](protocol.vva) checks the complete history before emitting events.
A bad declaration, event syntax or task reference yields only an error row.
A lifecycle error stops replay after earlier snapshots. LINE is 0 for an
oversized input or invalid UTF-8.

## Verification

Run the [oracle](check.py) with Python 3.10 or newer, sequentially.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/buildinbox/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/buildinbox/check.py native
```

The model rebuilds each prefix, counts diagnostic tuples, enumerates paths and
tries one success at a time. It compares all output bytes. A scratch edit gives
every failure credit for every descendant and must select A at demo event 7.
The [handle control](cases/brand.vva) checks slot reuse and a legal lookup.
Changing the ticket source to a scratch registry must give `E_BRAND` at the
lookup. Both registries use the same declared kind. Ordinary Rust or C handles
of a shared type do not by themselves identify the allocating instance.
The [arena rules](../../../docs/language.md#branded-arena-handles) describe
which flows get static checks. External event IDs are checked separately.

The [registry](registry.vva) adapts nextfail's lazy queue from `434acceca`.
[Grouping](log.vva) borrows fields as in foldlog at `af0795830`.
The [graph](graph.vva) extends buildslack's reverse path pass from `37d2a7fad`
with transitive sets and computes immediate releases from live prerequisites.
