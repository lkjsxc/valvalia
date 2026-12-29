# Basket Price

A four-lane checkout prices a script in whole cents. It reserves store coupons,
prints receipts and reconciles the tills. Payments are outside the example.

## Run

From the repository root, set `VALVALIA_COMPILER` to the absolute path of
a valvalia binary with a sibling `library/` directory. The following example
assumes both are in `target/`. The comparisons require Python 3.10+ and rustc
with scoped threads. Native thread sampling uses Linux procfs.

```sh
export VALVALIA_COMPILER="$PWD/target/valvalia"
B=examples/programs/basketprice
"$VALVALIA_COMPILER" run "$B/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out --grant threads=4 < "$B/fixtures/13.txt"
mkdir -p target
rustc --edition=2021 "$B/comparison.rs" -o target/basketprice-rust
target/basketprice-rust < "$B/fixtures/13.txt"
python3 -B "$B/check.py" interpreter --through 13
python3 -B "$B/check.py" native --through 13
```

In [the two-apple script](fixtures/13.txt) each lane scans a 100-cent apple.
Lane 1 answers first. Lane 2 requested first, so it gets A and owes 60.
Lane 1 must search again. It takes B and owes 75. Both coupons end up sold.
The last sales summary is `closed 2 0 2 200 65 135`.

## Script

Supply up to 65536 UTF-8 bytes, one command per line, at most 128 bytes per
line. Separate fields with ASCII whitespace. Blank lines are ignored. Names
use 1 to 16 ASCII letters or digits. Numbers are unsigned decimal. Lanes
range from 1 to 4. Scan, hold, batch and attempt numbers in commands range
from 1 to 65536. A revision can also be zero. Errors print the one-based
line, field and reason. Zero in a location means whole file or whole line.
A rejected command changes nothing. Use `reset` to close and start over.

* `product CODE CENTS` adds a unique product, up to 64, priced 1 to 1000000.
* `scan LANE CODE` assigns the next serial number in that lane to one unit.
  A lane can have up to ten active units. `void LANE SERIAL` removes one.
  Successful edits increment the revision. Serial numbers are never reused
  within a session, even after a sale.
* `list LANE` prints units in scan order, quantities and extended prices
  in code order, then the sum.
* `single NAME CODE OFF [COUNT]` and `pair NAME CODE CODE OFF [COUNT]` add
  up to eight uniquely named offers. OFF ranges from one cent through the
  combined price. COUNT is the initial stock, from zero to 1000000, default
  one. A pair with identical codes still requires two distinct scans.
* `eligible LANE` counts unordered product pairs and lists every matching
  set of scans in offer declaration order, irrespective of stock.
* `price LANE` previews an unlocked basket without spending stock. Each
  offer and each scan can be used at most once. The highest saving wins.
  A tie favors the lexicographically first sorted sequence of (offer name,
  increasing scan numbers).
* `hold LANE` prices and locks a basket, reserving the whole plan under a
  new number. A full-price plan can also be held. `sell NUMBER` consumes
  the hold, prints a receipt and clears the basket. `cancel NUMBER` returns
  its coupons and keeps the scans. `receipt NUMBER` replays a sale by
  hold number even after later edits.
* `stock` prints initial, free, held and sold counts. The same report follows
  every command, including errors. `coupons` lists issued serials by offer,
  with state `free`, `held NUMBER` or `sold NUMBER`, and prints the remaining
  inclusive range as `unused NAME FIRST LAST`. The last coupon returned to
  each offer goes back into circulation first.

A quote lists each use with scan numbers and discount, then gross, saved
and due cents. Each receipt line shows serial, code, original cents, offer
(or `-`), saving and net. The earlier member of a pair absorbs as many cents
as possible. Both lines carry the name even if one share is zero.

## Award order and delivery

`batch 2 1 3 4` requests holds for one to four distinct unlocked lanes.
All initial proposals use the same stock snapshot. The owner awards holds
in argument order. A conflict forces the losing lane to search again with
current availability before the next award. Stock stays fixed during that
retry. No other stock changes are allowed during a batch.

`begin LANES...` separates pricing from delivery. Each `proposal` prints
batch, lane, basket revision, attempt, saving and due. Before the first valid
delivery, `withdraw LANE` removes a request and allows edits on that lane.
`deliver LANE` releases the waiting reply, or use
`answer DEST BATCH LANE REVISION ATTEMPT` to test delivery tags. A stale or
repeated tag cannot release a plan. `finish` delivers remaining replies in
request order. At reset or end of input the owner aborts outstanding requests,
cancels open holds, reports cache sizes and prints sales, cancellations, units
sold, gross, savings and net. It checks each settlement against issued tickets
and each sold coupon against an archived receipt.

## Search and threads

`cached` (default) keeps matching scans and optimal suffixes across searches
on a lane. `fresh` clears both before each search. Both memoize nonterminal
states within a search. Each key combines eight remaining-offer bits and
ten unused-scan bits, at most 262144 keys per lane. A decision stores its
score and first move. Only the winning path becomes a complete plan. Offer
IDs are stable and append-only. Edits and sales invalidate the lane's table.
`stats` prints lane, searches, new states, hits, retries, peak size and size.

An optional first line ending in LF selects `workers serial`, `workers parallel`
(default) or `workers reverse`. The header is excluded from line numbering.
Each logical lane owns one persistent vector slot. Reverse changes only the
physical slot order. With `std::slice::par_for_each` each step borrows baskets,
catalogue, offers and stock. Each slot keeps its own request, cache and owned
numeric reply. Only requested slots price a basket. After the join the owner
moves replies out in request order, checks their IDs and controls delivery,
all reservations and both streams. A slot may run on different threads over
time. A thread grant is a maximum.

A future `phase` could replace the hand-written dispatch, join and collection
step. A `Pool` could manage persistent slots and shutdown. The store would still
need to check revisions, withdrawals, award priority, retries and settlement.
This example uses neither API. The tested library has no `std::task`.

## Checks

`check.py ENGINE --through N` includes stages 1 through N. Python writes the
expected transcript before running either program. It enumerates assignments
including skipped offers on small baskets and branches on the oldest
unassigned scan for six or more units. It prices surviving requests one at
a time, reconstructs free counts from holds and sales, and tests all six
orders of three replies with sale and cancellation. The Rust witness shares
the common source, owns rule names and uses scoped threads and a conventional
ticket.

Stage 13 checks paired calls in freshly emitted valvalia IR, compares the
serial run with both slot orders at grants 1, 2 and 4, and samples native
task counts on 120 contested batches. It also changes a scratch copy to drop
only the lost discount. The same oracle must detect lane 1 paying 100 instead
of 75 and B staying free, with lane 2 still paying 60. A trap, unrelated
difference or compiler refusal fails the check.

Run the byte boundary cases separately. The 65536-byte example reaches
eight offers, ten active units and the last scan bit. It closes with a live
hold and a partially delivered batch. Two more inputs exercise an extra
byte and malformed UTF-8.

```sh
python3 -B "$B/limits.py" interpreter
python3 -B "$B/limits.py" native
```

## Measuring search

```sh
python3 -B "$B/speed.py" interpreter
python3 -B "$B/speed.py" native
```

Each run prices 12 serial batches of four six-unit baskets against five
offers and cancels all holds between batches. Contested lanes repeat three
products. Disjoint lanes share no codes. The comparison times complete
scripts, including printing and accounting. It runs fresh IR through the
interpreter once (including IR loading and checking), and takes the median
of seven launches of prebuilt native and optimized Rust binaries. It checks
the full output of every run. The sum of per-lane peaks can exceed the number
of plans live at the same instant. The cumulative suite uses two batches per
combination. [The reduced case](fixtures/11.txt) also adds an offer after
populating the cache.

## What the checker can reject

The [contract cases](contracts/) each have an `_ok` twin. The check pins
the first error's location and code on compiler 5f793c0e2. rustc checks the
same text where possible, with scoped thread equivalents for paired calls
and an ordinary Rust struct for the ticket.

| Mistake | valvalia | Rust |
| --- | --- | --- |
| Drop rules while the receipt still uses a name | E_BORROW | E0505 |
| Edit under a live scan view | E_BORROW | E0502 |
| Send the same plan twice | E_MOVE | E0382 |
| Return with an unsettled ticket | E_OBLIGATION | allowed |
| Lend one mutable balance to both workers | E_BORROW | E0499 |
| Give a pricing arm stdout | E_AUTHORITY | allowed |

The linear type requires discharge on every normal path. The program still
checks ticket identity, reply freshness, reservations, balances and prices.
The compiler cannot guarantee progress through a trap or exhausted host.
