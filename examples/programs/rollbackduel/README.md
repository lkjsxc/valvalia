# Rollback Duel

From the repository root, set `VALVALIA_COMPILER` to the absolute path of a
valvalia binary with its accompanying `library` directory. Put rustc on PATH.

```sh
python3 -B examples/programs/rollbackduel/check.py interpreter --through 12
python3 -B examples/programs/rollbackduel/check.py native --through 12
```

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
confirming ticks just before retirement. The saved client compacts and
reuses two buffers with a base state and preceding moves. The owner keeps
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

Use `--half 1` and `--half 2` separately for the first and last 192 exhaustive
schedules on hosts with short time limits. Both include all the other fixtures.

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
remaining checks. The driver times process launch through stdout collection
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
