# Basket Price

Run from the repository root with a valvalia executable beside its library.
Python 3.10+ and rustc are needed for the comparison.

```sh
export VALVALIA_COMPILER=$PWD/target/valvalia
B=examples/programs/basketprice
"$VALVALIA_COMPILER" run "$B/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$B/fixtures/01.txt"
python3 -B "$B/check.py" interpreter --through 1
python3 -B "$B/check.py" native --through 1
rustc --edition=2021 "$B/comparison.rs" -o target/comparison
target/comparison < "$B/fixtures/01.txt"
```

The only streams are standard input and output. Supply up to 65536 UTF-8 bytes,
one command per line, at most 128 bytes per line. Separate fields with ASCII
whitespace. Blank lines are ignored. Names contain 1 to 16 ASCII letters or
digits. Numbers are unsigned decimal. Errors print the one-based line, field
and reason. Zero means whole file or whole line. A rejected command changes
nothing. Use `reset` to start an independent example.

* `product CODE CENTS` adds a unique product, at most 64, priced 1 to 1000000.
* `scan 1 CODE` assigns a serial number to one unit, up to ten active units.
* `list 1` prints units in scan order followed by the sum in cents.

Rust compiles the shared modules with a different entry point. Python builds
the expected transcript independently before running either executable.

Successful edits increment the revision. `void 1 SERIAL` removes an active
scan permanently. Lists include quantities and extended prices in code order.

Add up to eight unique offers with `single NAME CODE OFF` or
`pair NAME CODE CODE OFF`. OFF ranges from one cent to the combined price.
`eligible 1` counts unordered product pairs and lists each matching set of
distinct scans in declaration order. Only the Rust comparison owns rule names.

`price 1` tries skipping and taking each rule, printing winning uses and
gross, saved and due cents. Rules and scans are exclusive. A tie favors the
lexicographically first sorted sequence of (name, increasing scan numbers).

A receipt prints serial, code, original cents, offer (or `-`), share and
net for every active unit. The earlier member of a pair absorbs as many
cents as possible. Both lines carry its name even if one share is zero.

An optional final count on each offer sets stock from zero to 1000000.
The default is one. `stock` shows initial, free, held and sold counts.
`hold 1` prices and locks the basket, reserving the entire plan under a
new number. `sell NUMBER` consumes it, prints a receipt and clears the
basket. `cancel NUMBER` unlocks without clearing. End of input and reset
cancel remaining holds. The owner transfers a linear token for every
hold. The ledger checks which token to settle and how to move the stock.

The lane argument now ranges from 1 through 4. `batch 2 1 3 4` accepts
one to four distinct unlocked lanes. All proposals use the same snapshot.
The owner awards holds in argument order. A conflict forces a complete
new search with current availability before the next award. A zero-saving
plan also locks the basket.

`begin LANES...` separates pricing from delivery. The four numbers on a
proposal identify batch, lane, revision and attempt. Its last number is the
saving. Until the first valid delivery, `withdraw LANE` removes a request
and allows edits. `deliver LANE` releases its waiting reply, or use
`answer DEST BATCH LANE REVISION ATTEMPT` to test delivery tags. A wrong
or repeated tag cannot release a plan. Once awards start, the front lane
must be awarded or retried before later lanes can take stock. `finish`
delivers outstanding replies in request order. Ending a script aborts
undelivered requests before cancelling reservations.

`cached` (default) keeps optimal suffixes across searches on a lane.
`fresh` empties that table before each search. Both memoize nonterminal
states within a search. Keys combine an eight-bit set of remaining rules
and ten-bit set of unused positions. Rule IDs are stable and append-only.
Edits and sales clear the lane's table, even for an identical replacement.
`stats` prints lane, searches, new states, hits, retries, peak table size
and current size. The theoretical key space is 262144 per lane.

The owner prints stock after each command including errors. `receipt NUMBER`
replays a sale by hold number even after subsequent edits. Closing prints
sales, cancellations, units sold, gross, savings and net. It checks all
settlements against issued tickets and sold coupons against archived receipts.
The Python comparison rebuilds available stock after each event and prices
surviving requests one at a time. The suite includes all six permutations
of three replies for both sale and cancellation.

## Measuring search

```sh
python3 -B "$B/speed.py" interpreter
python3 -B "$B/speed.py" native
```

Each run prices 12 batches of four six-unit baskets against five offers and
cancels all holds between batches. Contested lanes repeat three products.
Disjoint lanes share no codes. The comparison times complete scripts, including
printing and accounting. It runs fresh IR through the interpreter once
(including IR loading and checking), and takes the median of seven launches
of prebuilt native and optimized Rust binaries. It checks the full output
of every run. Sum of per-lane peaks can exceed the number of plans live at
the same instant. The cumulative suite uses two batches per combination.
[The reduced case](fixtures/11.txt) also adds an offer after populating the
cache. Python branches on the oldest unassigned scan for six or more units.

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
