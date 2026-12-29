# Upload Pace

An offline, integer-tick planner. Feed one UTF-8 workload per line to standard
input. Each response ends with a line containing a single dot. No files or
network grants are needed.

```text
inspect T N link_capacity link_rate (id capacity rate)... (tick start id name bytes)...
```

Supply exactly N client triples numbered 0 through N−1 in order. Use unsigned
decimal integers. T is 1–128, N is 1–16 and rates and capacities are 0–1,000,000.
Up to 64 events follow in nondecreasing tick order (0 through T−1).
Use unique names of 1–24 ASCII letters, digits or underscores. Each length is
positive. At most 65,536 bytes in total bound the worst case of one trace
record per byte. The line limit is 4,096 bytes. Input is buffered as a batch,
so the caller must fit that batch and its work space in available memory.

The reply gives `valid ticks clients events bytes` or `error kind word` at
the one-based word position. Position zero covers whole input or line errors.

Use `send` in place of `inspect` to simulate sharing. At each tick, enqueue
arrivals, add one refill to both balances (initially zero), cap each and send
while both can pay. Each `send tick name offset count` is a maximal consecutive
run within a tick. Offsets start at zero. Scan clients cyclically from zero for the
first ready client. Move past each byte winner, retaining that position on
idle scans and across tick boundaries.

The remaining event forms are `tick link capacity rate`, `tick client id
capacity rate` and `tick cancel name`. Apply edits in input order before the
refill. A capacity cut discards excess credit immediately, even if a later
event restores the old capacity. Cancel removes the unsent suffix of an
open upload. All names stay reserved. Parsing and bounds checks precede
simulation. A cancellation of a closed upload stops simulation at that event.
On error, the response contains only the first error of the failing pass.

Use `ledger` for a full plan. Each tick includes the runs, the link account
(number N), each client account and its open suffixes in FIFO order, then
the next client. Final rows are in arrival order.

```text
meter tick id opening added cut overflow spent closing
queue tick client name offset remaining
next tick client
done name last_tick sent
cancelled name tick sent discarded
pending name sent remaining
total sent discarded remaining
```

The planner checks opening + added = cut + overflow + spent + closing. It
replays every run, compares spent bytes at both levels, checks the exact
remaining suffixes and partitions the input bytes into the three totals.

The sealed meter permits a temporary excess inside `install`. It repairs
the balance before lending the discarded-credit field to the caller.
[Separate controls](probes/) test the two write orders for a nested client
and its owner followed by a queue loan. On 68b1964e6 the owner-first order
works. The client-first order is refused at the method with E_CONTRACT.
Two unrepaired excesses must trap with R0009. The application keeps link
and clients separate.

The `offer` mode prints the same ledger using two serial slots, with even
clients in the first. Each slot owns its clients throughout the run. A
quote lists consecutive upload ranges up to that client's balance.
Quoting spends nothing. The owner moves a cursor over each quote, charges
the link and records a new circular position before settling the clients.

For each tick the owner sends an owned batch per slot, including empty
ones. A batch identifies the slot and tick. Each row identifies the client,
upload, offset and count. The receiver checks the whole set, the ordered
prefix of each quote and the approved total before any client pays. Only
the last approved range per client can be partial.

`retry` injects duplicate batches, damaged final rows, delayed batches and
a second delivery after settlement. Each rejection leaves the good batch
usable until the tick advances. The expected ledger is unchanged.

Use `fast` for the same ledger with whole circuits. List eligible clients
from the pointer. For width W, skip to the smaller of the shortest current
offer range and floor(link credit / W) circuits. A final partial circuit
visits only as many winners as can send. The pointer always follows the
last actual winner, including when its successor is idle.

`compact` emits only the circuit stream. Each line is
`cycle tick repeats width (name offset)...`. For each repetition j from
zero through repeats−1, read the pairs left to right and send byte offset+j.
Ticks with no sends need no records. The valvalia reader expands the typed
records before ledger checks and Python decodes the printed form separately.

The `loan` and `copy` modes run the serial ledger with a paired call
per client. While one arm counts queued bytes, the other either refills a
borrowed credit field directly or returns a bounded value to install after
the join. Both leave the link refill with the owner. The thread grant is
an upper bound and a width of one runs the calls in order.

## Parallel planning

Replace `ledger` with `team slots layout order` to plan the same workload
using persistent client groups. For example, the two-client case below
finishes A at tick 2 and B at tick 3.

```text
team 2 striped reverse 4 2 1 1 0 1 1 1 1 1 0 start 0 A 2 0 start 1 B 2
```

Choose 1–4 slots. In `striped` layout client i goes to i modulo slots. In
`block` layout it goes to floor(i × slots / N). Empty slots participate.
Use `forward` or `reverse` to select the order in which the owner receives
the joined replies in **both** passes. Delivery order has no effect on the
order of clients in a circuit.

1. The [workers](workers.vva) keep their state by slot number across calls.
   For two slots, `std::task::update` gives both jobs the same snapshot and
   delivers two owned proposals to the owner. Other widths use
   `std::slice::par_for_each` with one private result per slot. Each job
   copies only its own clients. No worker has an I/O grant.
2. The [receiver](transition.vva) checks a complete set of identities and
   ticks before reading the payloads. It checks queues by upload number,
   credit by the smallest intervening capacity, and offers by exact prefix.
   If several cancellations fail, the earliest input word wins.
3. The [owner](team.vva) tentatively refills the link and chooses winners
   over all slots. A [second pass](review.vva) replays the expanded runs
   against the queues, removing exhausted clients from a ring. It checks the
   last winner's successor, link debit and grant totals.
4. Each worker tries the previous tick's saved grant first, including empty
   batches. It must refuse it. It then spends the current grant on a copy
   of its proposed state. The owner compares each receipt with the authorized
   suffix and closing credit before installing the new state. At shutdown it
   takes back every queued suffix in arrival order and checks it against the
   final ledger, even if the link never reopened.

A malformed internal reply gives `error protocol 0`. The [protocol
checks](protocol.vva) damage replies after the join, then deliver correct
ones from the same saved state. The [parallel driver](thread_checks.py)
checks paired calls in the emitted valvalia IR. It compares serial and team
ledgers against the token oracle and Rust scoped workers for grants of 1, 2
and 4 threads. On Linux it also samples the native process's task directory
during repeated plans. Sampling can miss short-lived tasks. Slot counts
are independent of Linux thread counts.

A future worker pool could keep slot state and reject replies from stale
rounds. This program uses only the scoped and slice calls above. The owner
would still have to validate each upload prefix, award the last link credit
and move the circular pointer.

## Timing the owner

[The speed fixtures](fixtures/speed.txt) name a full link, uneven demand and
repeated stops. Replace the first word with `byte` or `rounds` for the
[measuring entry](profile.vva). Each `sample` row gives decision time in
nanoseconds, bytes sent, unsuccessful client visits, repeated circuits
skipped and ranges offered. An unsuccessful visit is one check of a client
without an available range, including a final fruitless search. Skipped
circuits count repetitions after the first of each group.

Times cover winner selection, advancing cursors, updating the owner and
building the run or circuit records. Input, offering, grant settlement,
trace expansion and ledger checks are outside the timer. The driver alternates
order over three trials, prints raw times and medians, checks Rust counters
and compares every expanded ledger with Python. Rust uses its own records
and rotating queue. Durations include clock overhead on each tick.

## Ownership controls

[Six passing programs](ownership/) each have a single failing edit in
[the driver](ownership.py). The driver runs the original, checks the
location and reason for the edited valvalia refusal, and checks Rust's
error code. Rust uses module privacy for the sealed field and a scoped
thread for the paired call.

| Mistake | valvalia | Rust |
|---|---|---|
| Write a private balance | E_PRIVACY | E0616 |
| Return a queue loan from a local | E_BORROW | E0515 |
| Cancel while the queue head is borrowed | E_BORROW | E0502 |
| Spend a moved batch | E_MOVE | E0382 |
| Lend the same meter to both workers | E_BORROW | E0499 |
| Write the pointer through a shared loan | E_BORROW | E0594 |

## Reproduce

From the repository root, with the compiler path exported, its library beside
it and Rust on PATH, run

```sh
p=examples/programs/uploadpace
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant threads=2 < "$p/fixtures/bounds.txt"
awk '{$1="byte"; print; $1="rounds"; print}' "$p/fixtures/speed.txt" |
  "$VALVALIA_COMPILER" run "$p/profile.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant clock
sed 's/^ledger /team 2 striped reverse /' "$p/fixtures/team.txt" |
  "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out --grant threads=2
mkdir -p target/uploadpace
rustc --edition=2021 -O "$p/witness.rs" -o target/uploadpace/witness
sed 's/^ledger /team 2 striped reverse /' "$p/fixtures/team.txt" | target/uploadpace/witness
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
```

Choose a cumulative stage from 1 to 13 with `--through`. The full driver
uses Python 3.10 or later, rustc and a Linux host with procfs. It runs
one engine per invocation and writes temporary files under
`target/uploadpace/`. The main entry takes only input, output and threads.
Only the timing entries need a clock.

In the first case of [pointer.txt](fixtures/pointer.txt) each meter has one
credit per tick. Both uploads arrive at tick 0 and need two bytes. The
expected output is

```text
send 0 A 0 1
send 1 B 0 1
send 2 A 1 1
send 3 B 1 1
.
```

Resetting the pointer to zero before each refill gives A, A, B, B. The test
driver makes this edit in a scratch copy and requires that exact failure.
The second case removes B and must still agree. The token oracle also covers
three ticks with capacity two, each rate from zero to two, and each initial
length from zero (absent) to three. Rust rotates a queue of client numbers.
