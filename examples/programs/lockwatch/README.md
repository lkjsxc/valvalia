# Lock Watch

Read invented transactions from standard input. Run from the repository root
with VALVALIA_COMPILER set to the compiler beside its library.

~~~sh
P=examples/programs/lockwatch
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --engine interpreter --grant input --grant out < "$P/fixtures/trace.txt"
mkdir -p target
rustc --edition=2021 "$P/model.rs" -o target/watch
target/watch < "$P/fixtures/trace.txt"
python3 -B "$P/check.py" interpreter --through 10
python3 -B "$P/check.py" native --through 10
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
