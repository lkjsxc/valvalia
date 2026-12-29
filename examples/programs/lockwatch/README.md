# Lock Watch

Read invented transactions from standard input. Run from the repository root
with VALVALIA_COMPILER set to the compiler beside its library.

~~~sh
P=examples/programs/lockwatch
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --engine interpreter --grant input --grant out < "$P/fixtures/trace.txt"
mkdir -p target
rustc --edition=2021 "$P/model.rs" -o target/watch
target/watch < "$P/fixtures/trace.txt"
python3 -B "$P/check.py" interpreter --through 12
python3 -B "$P/check.py" native --through 12
~~~

Separate runs by a line containing two hyphens. Start with the header
~~~text
trace
begin 87
request 87 Stock R
finish 87
begin 1
cancel 1
resolve
~~~

Trace mode decodes each command. Begins get a start ordinal. Requests show
both spelling and folded key. The first command is line 1. Errors take a
line, and each output run ends with two hyphens.

Use LF, UTF-8, ASCII whitespace within commands, decimal IDs 1 to 999999,
one to twenty ASCII letters per resource and R or W for mode. Each run
allows 96 commands of up to 128 bytes and 24 distinct starts. Exceeding
the command limit stops the run. Input over 256 KiB, invalid UTF-8 or
output over 8 MiB replaces the whole batch with one error.

Use the replay header for stateful checks. A new ID starts once, including
after retirement. A transaction can hold multiple resources and can have
one outstanding wait. Finish requires a live transaction with no wait.
Cancel also removes waits. A rejected command leaves all state unchanged.
There are 32 distinct keys per run, 16 requests per key including holders.

A ticket such as 8R@23 identifies the ID, mode and request line.
After each replay command the grant lines list newly admitted requests by
folded key then arrival. Each nonempty queue follows in that order, with
+ for holders and - for waiters. Never skip the first incompatible request.

Each edge names the original resource, waiting ticket, blocker status and
blocking ticket. A read can depend on a queued writer even when it conflicts
with no holder. With at most 24 waiters and 15 predecessors per request the
graph has at most 360 edges. Labels are borrowed from the trace by folded key
for the duration of each explanation.

A group lists all mutually reachable IDs in increasing order. The cycle
starts and ends at the least ID. Among shortest routes, the least ID at
the first difference wins. The via lines identify the exact dependencies.
A waiter with only a path into a group is excluded.

Resolve cancels only the newest start across all cyclic groups and reports
victim ID, or none. The following state is after that single removal.
Append resolve to fixtures/reader.txt to see the waiter behind a queued
writer take a read lock when that writer is chosen.

## Why a reader waits

~~~sh
{ cat "$P/fixtures/reader.txt"; echo resolve; } |
  "$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --engine native --grant input --grant out
~~~

Transaction 1 holds X for reading. Writer 3 has priority over the later read
from 2. Transaction 2 already owns Y, which 1 wants. The path back to 1
therefore goes through 2 and 3. Cancel 3 and the read from 2 can join 1.

The Python oracle enumerates simple cycles on the tiny test graphs. Rust
uses mutual reachability. Both reconstruct the holder prefix independently
of the program. Stage 6 checks all 384 shuffles of two two-request traces
over X and Y, counting key orders and mode choices. It also edits a scratch
copy in target/lockwatch to remove dependencies on waiting requests. The
test requires the missing cycle and lost grant above, then checks the
control in which 3 asks to read. In that control 2 never waits for X.

With the verify header, replay also rebuilds all edges independently of
the saved per-resource lists and checks every incoming count, including
zeros. Incoming lines are ordered numerically. Canceling a request that
never acquired its lock can still change other transactions' blockers.

Use slots N with 1 through 4 for serial batches. Each folded key selects
one slot by folding its bytes with (31 × slot + byte) modulo N from zero.
The accepted rows stay in the owner's table. A slot keeps its keys and
revision across rounds. A job includes its run, command, slot and revision
plus a prior version for each changed key. Even an idle slot replies.
The program records grants in key order regardless of slot order.

## One committed instant

The header capture K saves the two owned replies at command K for later
testing in this input batch. Use probe K in a following run. On a valid
command the owner withholds a reply, duplicates one, substitutes an old
one and alters fields and payloads one at a time. The reject line lists
the checks exercised. Missing prior evidence reports error prior.
Finally the owner inspects the real pair in reverse order, then commits.
For example, concatenate fixtures/old.txt and fixtures/opposite.txt with
a separator between them. One has 2 waiting for 1 and the other has 1
waiting for 2. No instant contains both edges.

Tags alone cannot establish this. The owner checks all slots once, the
exact key list and previous versions, surviving requests in order, the
compatible prefix, grant times, newly admitted requests and every conflict.
Only then does it install the rows and search the graph. No proposal writes
through a shared reference. A failed check therefore leaves no writes to undo.

## Transaction history

Use audit ID K to follow one transaction and replay its explanation at
command K. Watch lines give queue positions (one-based), releases and
withdrawals. Member lines give rank in the sorted group and step in the
chosen cycle (zero if off that path). Behind names the first queued writer
and every reader it needs. See fixtures/history.txt. At line 9 transaction
2 is fourth on Shelf. Writer 3 needs readers 1 and 9 to leave. At line
11 resolution removes 3, so 2 joins them. The final replay starts from
an empty table and checks its observation against the original one.

## Graph maintenance measurements

The separate profile entry has a clock grant. Feed only the fixed, valid
workloads below, in the given order. It expects at most 8 KiB of input,
no resolve and at most 96 commands per case. A malformed workload may
trap. The cumulative check compares every decision, ordered dependency
(ticket positions and holder status), live count, group, path and work
counter with Python before reporting times.

~~~sh
{ cat "$P/fixtures/hot.txt"; echo --; cat "$P/fixtures/sparse.txt"; echo --; cat "$P/fixtures/churn.txt"; } > target/watch.input
rustc -O --edition=2021 "$P/model.rs" -o target/watch
target/watch --profile < target/watch.input
for engine in interpreter native; do
  "$VALVALIA_COMPILER" run "$P/profile.vva" --engine "$engine" --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --grant input --grant out --grant clock < target/watch.input
done
~~~

The harness first produces a common post-command state outside the timed
region. Each strategy maintains a separate graph from those states.

* Rebuild refreshes all lists and counts from scratch.
* Replace copies only touched queues and replaces their whole edge lists.
* Prefix is the program's update. It also skips equal leading edges when
  subtracting old and adding new incoming counts.

The three work numbers count inspected tickets (one waiter and all its
predecessors per scan), edge removals plus insertions charged to counts,
and copied queue entries. The two ns fields sum elapsed nanoseconds for
maintenance including the queue copies, then for group and cycle search.
Compilation, parsing, the common replay, verification and printing are
outside both intervals. Rust uses ordered maps and a reachability search.
These are single short runs on a shared machine. Clock overhead, allocation
and scheduling can dominate, especially for the smallest native intervals.

### Example measurement

One run on a shared Linux x86-64 AMD Ryzen 9 9955HX with rustc 1.97.0
and valvalia at 68b1964e6. Each time is maintenance / search in microseconds.
The final column divides total interpreter time by total native time.
The Rust times come from the interpreter comparison run.

| Workload | Method | Visits / changes / copies | Interpreter | Native | Rust | Ratio |
| --- | --- | --- | --- | --- | --- | --- |
| hot | rebuild | 352 / 506 / 78 | 537,034.7 / 672,891.9 | 50.4 / 104.6 | 25.4 / 152.1 | 7,805× |
| hot | replace | 352 / 506 / 78 | 432,433.4 / 560,966.8 | 34.6 / 93.0 | 13.2 / 132.1 | 7,784× |
| hot | prefix | 352 / 66 / 78 | 170,020.8 / 654,706.6 | 19.0 / 92.4 | 34.3 / 126.7 | 7,402× |
| sparse | rebuild | 13 / 10 / 300 | 262,572.8 / 72,627.4 | 56.1 / 13.6 | 27.3 / 7.2 | 4,807× |
| sparse | replace | 9 / 6 / 28 | 89,098.7 / 68,230.5 | 13.7 / 11.8 | 6.1 / 4.5 | 6,151× |
| sparse | prefix | 9 / 4 / 28 | 61,915.7 / 49,842.2 | 13.4 / 11.3 | 5.8 / 3.9 | 4,513× |
| churn | rebuild | 60 / 68 / 81 | 167,820.5 / 129,466.4 | 21.1 / 27.4 | 6.4 / 10.6 | 6,129× |
| churn | replace | 46 / 48 / 57 | 90,951.4 / 101,453.0 | 12.8 / 26.2 | 5.2 / 7.3 | 4,924× |
| churn | prefix | 46 / 28 / 57 | 87,154.0 / 134,882.5 | 11.7 / 25.7 | 5.9 / 6.8 | 5,937× |

On the long queue, replacing the unchanged prefix used to remove then
restore incoming counts for the same dependencies. Skipping that prefix
reduced maintenance from 432 to 170 ms in the interpreter and from 34.6
to 19.0 µs natively. Rust took longer with the prefix check on that input.
The longest single interval was the interpreter's 673 ms group search
on the long queue after rebuilding. That queue has no cycle and reaches
66 dependencies. The [25-line input](fixtures/hot.txt) reproduces the case.

## Ownership controls

The six sources in mistakes are intentionally invalid. The check generates
a neighboring valid use for each under target/lockwatch/controls. It checks
the first diagnostic code, reason and location and executes each valid
program for the value 1. Rust gets a printing entry and, for the shared
table test, a scoped implementation of the same read and commit boundary.

| Use | valvalia | Rust | Passing change |
| --- | --- | --- | --- |
| Clear map holding entry | E_BORROW 5:5 | E0499 | Remove clear |
| Lend queue twice | E_BORROW 9:26 | E0499 | Lend a second queue |
| Return local name | E_BORROW 1:1 | E0515 | Return caller's view |
| Replace borrowed row | E_BORROW 4:5 | E0502 | Keep an owned copy |
| Read moved batch | E_MOVE 5:5 | E0382 | Use returned count |
| Mutate shared table | E_BORROW 4:9 | E0596 | Read in the worker |
