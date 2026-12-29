# Order Match

An offline exchange replay with integer ticks and units. Symbols are independent.
The only external data comes from standard input. From the repository root,
with `VALVALIA_COMPILER` pointing at a compiler beside its matching `library`
and Rust and Python 3 on PATH, these commands run the examples and checks
on Linux.

```sh
V=$VALVALIA_COMPILER
D=examples/programs/ordermatch
"$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" \
  --engine interpreter --grant input --grant out < "$D/fixtures/why.txt"
mkdir -p target
rustc --edition=2021 "$D/model.rs" -o target/order-model
target/order-model < "$D/fixtures/why.txt"
for e in interpreter native; do
  python3 -B "$D/check.py" "$e" --through 13 || exit 1
done
```

Use any stage from 1 through 13 for a cumulative check. The driver writes
inputs, expected bytes, scratch variants, binaries and results under
`target/ordermatch`. Run the two engines in sequence. The stage numbers
govern the checks. The mode in each header selects the transcript and
dispatch rules for a replay.

## Feed

Each line starts a fresh replay. Separate records with a vertical bar and
fields with spaces. A final newline is optional.

```text
5 XY 1 4 0 0 XA|1 N X A B 10 1|2 N X B B 10 1|3 U X A 10 2|4 N X C S 10 1
```

The header contains mode, declared symbols in report order, slot count (1–4),
commands per round (1–128), reverse delivery flag (0 or 1), fault selector
(0 for ordinary input) and an optional symbol and ID together. With no query
the final explanations cover every accepted ID in declaration then entry order.
A query with no matching order gives no explanation.

* `n N X A B 10 1` submits a buy on X with ID A, limit 10 and size 1.
  Use S for a sell. The limit is 1–10000 and the size is 1–1000.
* `n C X A` cancels the entire remainder.
* `n U X A 12 3` sets price 12 and **remaining** size 3. Any price change or
  increase loses priority and may execute at once. A reduction or equal size
  at the same price keeps priority.

Use 1–4 distinct upper-case ASCII letters for symbols and one upper-case
letter per ID. Each ID may be submitted once per symbol. Number commands
consecutively from one. Reject malformed lines before replay with
`error position reason`, where zero denotes the header or line and other
positions count commands. A duplicate, absent or closed ID instead gets a
refused step with unchanged queues. Input uses printable ASCII and LF.
Limits are 4096 bytes per line, 128 commands and 2048 lines. Submitted
quantity including every replacement is bounded by 128000 per replay.
The live total cannot exceed 104000 (26 IDs per symbol). The batch stops
before a reply would take output over 16 MiB, with a final error line.
A dot on its own ends each complete reply.

## Transcript

Mode 1 prints decoded symbols and commands. Modes 2–4 print steps,
trades and all books after each command. Mode 5 adds the order histories.
Every replay mode uses the same matching rule. A buy takes the cheapest
eligible ask, a sell the highest eligible bid. Earlier priority wins a tie.
A partial resting fill keeps its place. The resting limit sets the trade price.

* `trade` gives command.fill, symbol, buyer, seller, resting side, price,
  size, buyer remainder and seller remainder.
* `book` gives symbol, side, best price (zero for empty) and levels from
  best to worst as `price=total/ID:remaining@priority/…`.
* `why` identifies the symbol, order and side. Each `action` gives command,
  operation, requested price, previous remainder, requested size, old and new
  priorities and the effect. A cancellation requests zero. Each `fill` gives
  command.fill, buyer, seller, price, size, winner, winner's priority and
  next eligible resting ID immediately before the fill, or `-`.
* `end` gives state, price, remainder, priority, quantity ahead at better
  prices and quantity ahead at the same price. Closed orders have zero ahead.

An explicit query adds the following evidence after `end`, reconstructed
from the symbol's history even if the book moved.

* `place` gives the change number, reason (grow, reduce, same or reprice),
  then better-price and earlier same-price quantities before and after
  the request. These compare the same side before any immediate execution.
* `lost` and `gained` list each order that overtook or was overtaken by the
  requested ID, with change number, other ID, price, priority and size.
* `contest` gives command.fill, then the winner and next eligible resting
  order just before that fill. Each gets ID, price, priority and size.
  The last word gives the deciding rule, `price`, `time`, or `only` with
  `- 0 0 0` for no competitor. Include fills where the query came second
  as well as fills where it traded.
* `ahead` lists each remaining predecessor in queue order with ID, price,
  priority, size and deciding rule. See [the query feeds](fixtures/places.txt).

In the example, B wins the last sale. A's priority moved from 1 to 3.
A's query includes `lost 3 B 10 2 1` and `contest 4.1 B 10 2 1 A 10 3 2 time`.
The test driver also replaces the increase rule in a scratch copy under
`target/ordermatch`. It requires exactly the wrong trade and book, and an
unchanged result when A keeps size one. Rust scans a flat live list. Python
matches individual units and groups consecutive fills for the same parties.
The small exhaustive set uses the eight side, price and quantity combinations
on each of three IDs and three possible endings, giving 1536 histories.

Mode 6 adds two `receipt` lines per trade giving command.fill, symbol, side,
ID, price and size. The owner issues resting then incoming, passes both
linear values through a sealed generic pair and consumes buyer then seller.
The compiler checks consumption on every normal path. The program checks
cardinality, order, parties and every trade field after consumption.
Faults 1, 2 and 3 remove a record, change size or duplicate the buyer in
that audit. Each affected command reports `invalid receipts`.

On compiler 68b1964e6 the [generic forwarding](ownership/forward.vva)
and [linear swap](ownership/swap.vva) probes give E_OBLIGATION. Calling
unpack and pack from a concrete function works. So do
[destructuring in the generic](ownership/forward_ok.vva) and
[a local temporary](ownership/swap_ok.vva). The linear swap limit is
[documented](../../../docs/language.md#ownership-storage-and-views).

Mode 7 prints one `account` per accepted ID, independently of the explanation
filter. Fields after symbol and ID are submitted, increases, decreases, filled,
cancelled and remaining. A change adjusts the settled balance by the difference
between the request and the remainder immediately before that change.
Submitted plus increases equals decreases plus fills plus cancellations plus
remainder. After each command, a second pass through that symbol's history
scans balances for the best two eligible orders and checks every execution
and both remainders. The queue check covers strict level and priority order,
membership, live status and absence of crossed prices. Other symbols did
not change, so their previous checks still hold.

Mode 8 partitions symbols by declaration index modulo slot count and
processes numbered rounds serially. A slot holds the complete books of its
assigned symbols between rounds. Empty slots return an empty reply. Every
command produces a step, including refusals and no-trade commands. The
owner advances one cursor per slot in feed order, replaces the changed
symbol's depth and prints the whole exchange. Thus a round containing
fills on X, Y, X cannot print both X fills before Y. The delivery flag
reverses the reply vector without reversing commands in any one reply.
The expected transcript is identical to mode 7.

## Acceptance and retry

In every batched mode proposals are private. The owner checks run, round,
assignment epoch, one reply per slot, command coverage and order, refusal
status, every trade, each depth image and the final proposed books. The
owner [starts from flat balances](review.vva) and sorts eligible orders
once per incoming order. A sweep must consume a prefix of that ranking.
A separate [depth check](positions.vva) compares every position with the
updated balance and proves membership, totals and queue order. The owner
checks the proposed books against all prior and newly accepted history,
including idle books and unused ID slots. A [sealed approval](accept.vva)
keeps the precise replies with the plan for publishing their steps. Its
consuming method issues receipts, installs the books and advances the round.

The owner retains a [journal](journal.vva) for the current replay, one record
per command. It records the issuing slot, run, round and assignment epoch and
the actual postings left by the two linear receipts. At the end it replays
the route changes and checks those stamps, refusals, accepted histories,
per-ID balances and both sides' totals in units and ticks times units.
Selectors 1–3 deliberately break the receipt audit and skip this final check.
A [scratch mutation](mutation.py) substitutes an older pair with the same
price and size from before a move. The count still matches but reconciliation
rejects the trade identity. See [the passing control](fixtures/journal.txt).

From mode 9 the owner can inject faults into the first round. Use
[the acceptance feed](fixtures/accept.txt) and replace the zero selector.
Selector 24 needs tied bids. Selector 25 targets the second round and needs
prior history. See [the generated cases](parallel.py). Each applicable fault
produces `reject round reason` followed by a retry from the same committed
books. When the chosen round occurs but the fault cannot be applied, the
owner prints `fault not applicable` and stops that replay.

| Selector | Injected change | Expected reason |
| --- | --- | --- |
| 4 | Restart and deliver the previous run's replies | run |
| 5 | Duplicate a trade | trade-count |
| 6 | Remove a step without a trade | coverage |
| 7 | Alter seller ID | seller |
| 8 | Wrong round | batch |
| 9 | Wrong symbol in a depth image | symbol |
| 10 | Reverse two trades | trade-order |
| 12 | Drop a whole reply | slots |
| 13 | Alter bid total | depth |
| 14 | Increase trade quantity | terms |
| 15 | Remove accepted history | state |
| 16 | Alter command price | command |
| 17 | Replace one slot reply with another | repeated-slot |
| 18 | Remove the runner-up | runner-up |
| 19 | Alter buyer remainder | remainder |
| 20 | Link an unused ID to a real order | directory |
| 21 | Change refusal status | status |
| 22 | Repeat a depth position | membership |
| 23 | Change a depth priority | priority |
| 24 | Swap tied bids | queue-order |
| 25 | Edit history retained from round one | past |

The two external witnesses supply expected fault labels for the applicable
test feeds and independently compute the clean retry transcript. Only
valvalia mutates and validates these reply objects.

## Moving symbols

From mode 10, insert `M X 1` after a full round and before the next command
to move X to slot 1 (slots start at zero). This record takes no command
number. Each of up to 128 moves must change the owner. An entire book moves
by value, including its order table, queues and history. Successive moves
at one boundary are allowed. The owner checks that exactly one slot holds
each symbol and that the routing table agrees.

Fault 11 saves actual replies for the coming round before each boundary
with moves. Those replies first pass verification. After all moves the
same replies must give `reject round assignment`, even when X has already
returned to the same slot. The owner retries with the new assignment.
[Examples](fixtures/moves.txt) also run without the injected reply,
without any moves and against the direct serial engine.

## Scoped workers

Mode 13 sends an owned batch to each slot in each round. With two slots
[`std::task::update`](../../../docs/language.md#scoped-tasks) gives both
arms a shared view of the same starting books. Each arm clones only its
own slot to produce its proposal. Both finish before the commit callback
receives the two results in argument order. The owner reverses delivery
when requested and checks the whole round in the callback. For one, three
or four slots [the dispatcher](workers.vva) uses `std::slice::par_for_each`
over private job records. No worker does I/O. The persistent state belongs
to the slot regardless of which system thread executes the next batch.
Modes 10–12 on the main entry use the serial dispatcher.

```sh
for engine in interpreter native; do
  for width in 1 2 4; do
    "$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" \
      --engine "$engine" --grant input --grant out --grant "threads=$width" \
      < "$D/fixtures/threads.txt" || exit 1
  done
done
target/order-model < "$D/fixtures/threads.txt"
```

The [stage 13 check](parallel.py) compares full replies with mode 10,
[Rust scoped workers](scoped.rs) and the unit oracle. It verifies paired
calls in emitted valvalia IR and samples Linux `/proc/PID/task` on repeated
[two- and four-slot runs](fixtures/busy.txt), including the main thread.
A sample can span worker starts and exits. Slot count, permitted parallel
work and observed task count are distinct. The grant does not guarantee a
particular schedule or speedup. The scratch priority mutation must fail
the owner check before any step or receipt appears.

On `cw-3230e6f51d9e4388b92118f0` the stage 13 run sampled each
configuration over 512 histories. Every repeated reply also matched.

| Grant | Peak Linux tasks with 2 slots | Peak Linux tasks with 4 slots |
| ---: | ---: | ---: |
| 1 | 1 | 1 |
| 2 | 2 | 2 |
| 4 | 2 | 4 |

An earlier four-slot probe with grant 4 sampled five tasks. These counts
include threads in transition. They cannot establish a bound on the
number of tasks visible to the kernel at every instant.

### Comparing protocols

The pinned library at 68b1964e6 has no phase, pool or stream calls. The
following comparisons describe alternatives to the tested scoped calls.

* A phase could collect each slot's ordered steps and its final proposed
  book group. Sends stay ordered within a producer and the results group
  producers in input order. In the four-slot example X has fills 5 and 9,
  W has 6 and 11. Concatenating producers would put 9 before 6. The
  owner still needs command coverage and a merge by command then fill.
* A pool could keep the slots, live queues, closed IDs, history and ownership
  mapping between rounds. Rejecting an outdated pool reply by identity or
  version would leave worker mutations in place. Keep changes private
  until acceptance, check the exchange assignment epoch separately and
  shut each pool down exactly once on normal completion.
* A stream could send one owned step per active slot per turn. `None` ends
  that producer for the stream. An idle slot that must return in a later
  round needs an explicit empty message or a fresh stream for each round.
  A completed step still needs the same identity and trade checks.

## Matching cost

Stage 11 adds a timing entry with `--grant clock` alongside input and out.
It reads at most 16 one-symbol mode 11 histories in 65536 bytes. The
driver writes the four measured feeds, repeated three times, under
`target/ordermatch`. After running the check, reproduce a sample with

```sh
"$V" run "$D/profile.vva" --no-store --library-dir "${V%/*}/library" \
  --engine native --grant input --grant out --grant clock < target/ordermatch/timing.in
target/ordermatch/model --bench < target/ordermatch/timing.in
"$V" run "$D/reduced.vva" --no-store --library-dir "${V%/*}/library" --engine interpreter
```

The reduced two-best scan gives 768. The timing driver compares these paths.

* `scan` inspects all order records to find the best and runner-up.
* `linear` uses price queues and searches the order table twice for an accepted
  ID, at dispatch and when saving history. This is the pre-index strategy.
* `queue` uses price queues with a 26-entry ID table, also used by `scan`.
  An ID maps to its stable order index plus one, so zero means never entered.

The two ranking implementations share a trait with an associated answer type.
The scan builds depth after timing. The timer covers the matching loop,
changes to history, book copies at round boundaries, and receipt auditing.
It excludes compilation, parsing, formatting, final reconstruction and I/O.
The Rust timing entry is limited to these accepted new/cancel feeds and has
ordinary records in place of linear obligations. The Rust and valvalia
timers measure the same workloads with different record layouts and
allocation costs. The full Rust witness always uses flat live lists.

Counters report order records inspected for ID lookups, candidates for
best/runner-up selection, queue position insertions and removals, logical
bytes copied in explicit book snapshots, and receipts. An indexed lookup
miss reads no order record. Logical bytes count occupied fields at one
byte per ID, symbol, side, operation, status or ID index and eight per other
number. Each order costs 26, each history entry 53 and each trade 61.
Add symbol, active ID table, level prices and positions. Vector capacity,
headers, allocator traffic and measurement state are excluded.
The driver checks steps, trades and counters across implementations and
compares every valvalia trial's final book, explanations and accounts with
Python before printing medians.

### One observation

On host `cw-3230e6f51d9e4388b92118f0` with compiler 68b1964e6 and Rust
1.101.0 -O, the stage 11 run gave these median times. The ratio divides
interpreter time by native time. Shared-host microsecond samples vary.

| Feed | Strategy | Rust µs | Interpreter ms | Native µs | Ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| equal | scan | 2.926 | 72.730 | 12.523 | 5808 |
| equal | linear | 3.426 | 125.101 | 14.056 | 8900 |
| equal | queue | 2.454 | 50.049 | 9.348 | 5354 |
| distinct | scan | 2.445 | 79.373 | 12.724 | 6238 |
| distinct | linear | 4.157 | 111.849 | 15.419 | 7254 |
| distinct | queue | 3.387 | 60.625 | 10.490 | 5779 |
| cancel | scan | 3.647 | 96.788 | 14.918 | 6488 |
| cancel | linear | 4.829 | 162.840 | 25.548 | 6374 |
| cancel | queue | 3.266 | 95.927 | 15.830 | 6060 |
| sweep | scan | 2.384 | 173.940 | 21.600 | 8053 |
| sweep | linear | 4.989 | 117.523 | 19.296 | 6090 |
| sweep | queue | 4.438 | 81.421 | 14.557 | 5593 |

On the cancellation stream indexing cut ID inspections from 1378 to 78
and native time from 25.548 to 15.830 µs. The flat scan still had the
lowest native time on that feed. Scanning the sweep inspected 1001
candidates against 49 with queues and took the most interpreter time.

## Ownership controls

Stage 12 runs every [passing example](ownership/) and makes one edit in a
scratch copy using [mistakes.py](mistakes.py). It checks the exact site and
diagnostic, and checks both forms with Rust where there is a counterpart.
The jobs control needs a Threads grant of two. Rust uses scoped threads.

| Mistake | valvalia | Rust |
| --- | --- | --- |
| Settle the buyer twice | E_MOVE | E0382 |
| Return before settling the seller | E_OBLIGATION | accepted |
| Use a pair after unpacking | E_MOVE | E0382 |
| Construct a sealed pair outside its module | E_SEAL | accepted with public fields |
| Grow a queue with its head borrowed | E_BORROW | E0502 |
| Move a book to two jobs | E_MOVE | E0382 |

Rust has no corresponding mandatory settlement or sealing with public
fields. A separate Rust control with private fields gives E0451. Each
accepted Rust control runs an assertion. The two generic/linear limits
are tested separately and excluded from the six mistakes.
