# Order Match

An offline exchange replay with integer ticks and units. Symbols are independent.
The only external data comes from standard input. From the repository root,
with `VALVALIA_COMPILER` pointing at a compiler beside its matching `library`
and Rust and Python 3 on PATH, run

```sh
V=$VALVALIA_COMPILER
D=examples/programs/ordermatch
"$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" \
  --engine interpreter --grant input --grant out < "$D/fixtures/why.txt"
mkdir -p target
rustc --edition=2021 "$D/model.rs" -o target/order-model
target/order-model < "$D/fixtures/why.txt"
for e in interpreter native; do
  python3 -B "$D/check.py" "$e" --through 10 || exit 1
done
```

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

In the example, B wins the last sale. A's priority moved from 1 to 3.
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
status, every trade, each depth image and the final proposed books. An
owner-side replay on private copies uses the same matching code, plus the
account scan. It catches transmission changes but cannot expose every
systematic matching bug. The external models provide separate comparisons.
Only a validated set can publish steps, issue receipts or advance the round.

Mode 9 enables test faults in the first nonempty round. Use
[the acceptance feed](fixtures/accept.txt) and replace the zero selector.
Each applicable fault produces `reject round reason` followed by a retry
from the same committed books. An unsuitable workload gives
`fault not applicable` and stops that replay.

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
