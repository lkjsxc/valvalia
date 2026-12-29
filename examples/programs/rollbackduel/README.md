# Rollback Duel

Two players can move and score before the other player's move arrives.
Each client repeats the other player's latest known move in tick order,
starting with idle. Only consecutive ticks with both real moves can reach
the official feed. A guard arriving late can cancel a predicted hit.

## Run

From the repository root, set `VALVALIA_COMPILER` to the absolute path of a
valvalia binary with its accompanying `library` directory. Put rustc on PATH.

```sh
python3 -B examples/programs/rollbackduel/check.py interpreter --through 13
python3 -B examples/programs/rollbackduel/check.py native --through 13
```

The checks use Python 3, rustc with scoped threads, and Linux for task
sampling. They build temporary files under the repository's `target/`.
The two commands run every stage. Use a lower `--through` number for
earlier fixtures. To split a long run into separate commands, add each
of `--functional --half 1`, `--functional --half 2`, `--mutation`,
`--timings`, `--safety`, `--limits` and `--threads` in turn.

## Script and trace

The arena table prints the resulting A and B cells for every initial
0 ≤ A < B ≤ 6 and both actions, nested in A cell, B cell, A action, B action
order. Actions are idle, left, right, hit and guard. Movement stops at the
edges. Meeting and crossing cancel both moves.

Run a UTF-8 script from stdin, at most 262144 bytes, 512 bytes per line
and 256 ticks per match. Use `arena` for the table. `exact` starts a fresh
match at cells 2 and 3. This is also the default. Each `play ACTION ACTION`
prints tick, positions, cumulative scores and scorers in AB order (- for none).
A hit scores after movement at distance one unless guarded. Refusals give
one-based line, field and reason without advancing time. Whole-input errors use 0 0.

```sh
d=examples/programs/rollbackduel
"$VALVALIA_COMPILER" run "$d/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$d/fixtures/exact.txt"
```

`history` starts two clients from scratch. `deliver B 2` gives A the real B
move at tick 2. Each view row starts with client, tick, A and B actions
(+ known or ? predicted and the initial of the action), then the same
positions, scores and events as an exact tick. See [history](fixtures/history.txt).

`saved` uses checkpoints. `replay CLIENT FIRST LAST` shows the inclusive
changed suffix in either mode. A matching or repeated delivery has no
replay. The reference may also simulate unchanged ticks.

Only `point TICK PLAYER` lines are official events. `official THROUGH A B`
lists the consecutive confirmed prefix and cumulative score. A tick needs
both deliveries. Each new confirmed row must agree in both clients on the
starting state, actions, resulting state and points before publication.

An optional width after `saved` or `history` is 1 to 256 (default 256).
A full window blocks play until a prefix retires. Views include the
confirming ticks just before retirement. The saved client uses two
circular buffers indexed by (tick − 1) modulo width. It keeps a base state
and the last confirmed pair for the next prediction. The owner keeps
its bounded original log. The full-history comparison retains all inputs.
Add `--mutation` to either check command to run the last-arrival counterexample.

`issue`, `cancel`, `pending` and `settled` give a ticket number, tick and
scorer. The owner tracks the points in A's view and keeps the same ticket
while a point survives. A returning point gets a fresh number. `tickets`
lists issued, pending, cancelled and published counts. Changing matches
or ending input cancels all outstanding tickets.
Fields use ASCII spaces. The exhaustive check covers all 16 two-tick hit/guard scripts in all 24 delivery orders at width two.

`batch B 1 A 2 B 2` delivers any nonempty list of player and tick pairs.
Validation covers the whole line before either worker runs. Each client
replays at most once from its earliest changed tick. `reply ID accepted`
identifies the pair of owned snapshots used for that update. Both snapshots
include every unconfirmed row, even when only one worker learned a move.

The two halves cover 192 exhaustive schedules each and repeat the smaller
functional fixtures. The [Python oracle](check.py) keeps the entire original
script and a set of delivered keys. It finds the greatest known earlier
tick for each prediction and replays from the opening positions. Ticket
changes come from differences of predicted point sets before retirement.

`old-first N ...` and `new-first N ...` split the same list after N items,
requiring two nonempty parts. Each request has its own join. The two pairs
reach the owner only after both joins. The older pair gets `stale` and its
snapshot follows `held` for inspection. Only the pair matching the current
request ID reaches the ticket queue and feed.

In [split](fixtures/split.txt), B's guard at tick 1 removes A's first
point. Request 4 teaches A this fact. Request 5 only delivers A's inputs
to B. Its reply must still include the guard in A's window. Discarding the
state along with reply 4 would incorrectly publish A's first point.

`finish` requires every move. `missing PLAYER TICK` lists the remaining
deliveries in tick and player order, then `open` leaves the match playable.
`abort`, EOF and a new match cancel pending tickets in reverse order.
`finished` and `aborted` report the last confirmed tick and official scores.
The owner clears the workers and replays the original confirmed prefix
from the initial state against each published point and the final state.
After explicit shutdown use a match header to begin another game.

## Joined workers

Use `saved W parallel` or `history W parallel` for joined workers. Replace
`parallel` with `reversed` to give the first physical slot to B. The default
is `serial`. These commands use only stdin, stdout and the thread grant.

```sh
d=examples/programs/rollbackduel
for engine in interpreter native
do
    for width in 1 2 4
    do
        "$VALVALIA_COMPILER" run "$d/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine "$engine" --grant input --grant out --grant threads="$width" < "$d/fixtures/threads.txt"
    done
done
```

[Workers](worker.vva) owns two slots across calls to
`std::slice::par_for_each`. Each slot has a private client, one request
and one answer. A play sends the player's own action. Delivery sends
only released moves of the other player. The owner moves both answers
out after the join and orders them by player. No worker has I/O authority.
The [owner's delivery log](deliveries.vva) checks every known flag and
released move in the accepted snapshots before the feed advances.

The grant is a ceiling. A two-slot join can use at most two workers.
`--threads` compares both slot orders at all three widths to the same
serial trace and the oracle. It checks for paired calls in emitted IR
and samples Linux tasks in a separate repeated native run. Polling can
miss short-lived workers.

A future phase operation could own the private output slots and collect
messages in order. A pool could also retain client state, version
requests and close the slots. The duel would still choose the private
inputs, group deliveries, validate both views against the log, compare
newly confirmed outcomes and reconcile tickets. It uses no task library.

## Measuring replay

`bench MODE SCHEDULE` runs 96 ticks at W=8. MODE is `history` or `saved`.
In `immediate`, both alternate hit and idle with delivery every tick.
`burst` delivers eight ticks of idle together. `wrong` alternates windows
of hit/guard and idle/hit. Both guesses are wrong on the first tick of
every window. The benchmark uses the same workers, validates the joined
windows and checks each confirmed state against the original. It omits
per-tick printing and ticket reconciliation.

The `speed` row gives simulated client ticks, combined peak pre-tick states,
client corrections, reply bytes, request pairs, then official A and B
scores. Byte counts use the actual [fixed projection](snapshot.vva) of
each owned reply. A 13-byte header holds a little-endian u64 ID, u8 side,
u16 correction start and u16 length. Each 18-byte row has a u16 tick,
six bytes for each of two states (two u8 cells and two u16 scores), two
action bytes, one known flag and the two-bit event mask in one byte.
This measures snapshot data volume. In-memory object and allocator sizes
are implementation dependent.

Use `--timings` for the six measurements alone, or `--functional` for the
script fixtures. The driver times process launch through stdout collection
with a monotonic host clock. Interpreter times include loading and checking
fresh IR. Native and Rust times exclude compilation. The Rust witness
creates two scoped workers for each request and retains their owned
histories. Its benchmark uses adjacent positions since none of the
schedules contains movement. Timings are observations on a shared machine.

## Ownership controls

`--safety` checks the exact source sites and error codes of the six
[negative programs](fixtures/safety/) and runs each passing variant.
[safety.py](safety.py) gives the single repair per case. Rust checks
the same bodies with an ordinary ticket and scoped threads for the two
parallel arms. Both reject overwriting a borrowed tick, returning a
reference into a local buffer, reusing a consumed ticket or sent reply,
and mutating one history from both workers. Rust permits implicit drop
on early return. A valvalia linear ticket requires explicit settlement.

The Rust comparison can also run independently.

```sh
mkdir -p target
rustc --edition=2021 -O examples/programs/rollbackduel/witness.rs -o target/duel-witness
target/duel-witness
target/duel-witness saved wrong
```

The first invocation prints the 525 arena rows. The second accepts the same
mode and schedule as `bench`. The Rust driver uses separate owned client
histories and reports the same seven quantities.
