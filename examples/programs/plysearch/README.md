# Ply Search

Ply Search reads a terminal script one command per line. It starts at
the ordinary opening position. The owner writes a line after each
completed depth, so the next command can arrive while stdin stays open.

From the repository root, set `VALVALIA_COMPILER` to the valvalia binary
beside its `library` directory. This example counts legal paths, searches
two depths and prints worker statistics.

```sh
p=examples/programs/plysearch
v="$VALVALIA_COMPILER"
"$v" run "$p/main.vva" --no-store --library-dir "${v%/*}/library" \
  --engine native --grant input --grant out --grant threads=2 <<'END'
position 7k/8/8/8/8/8/8/K7 w - - 0 1
legal
count 2
go 2
workers
END
```

The same command supports `--engine interpreter`. Input and output are
the only I/O grants. Omitting the thread grant runs the arms in order.
The program reads UTF-8, accepts LF or CRLF and processes an unterminated
final command at EOF. A parse failure prints `error BYTE REASON` with a
zero-based byte offset into the argument. An encoding error uses the
offset in the whole line. A failed position change leaves the old search
intact.

## Positions and moves

* `position FEN` checks and echoes all six fields and replaces the position.
  Use single spaces, maximal empty runs, one king per side, canonical
  KQkq order, and target rank six for White to move or three for Black.
  Counters are unsigned decimal through 4294967295, full move at least one.
  The parser checks syntax and king counts without proving reachability.
* `move COORD` echoes a coordinate move such as e2e4 or a7a8q. Use distinct
  squares and an optional lower-case b, n, q or r. This checks notation.
* `attacks w` and `attacks b` list controlled squares including defended
  pieces and attacks by pinned pieces.
* `candidates` lists ordinary moves, promotions and en passant before king
  safety checks. `legal` also considers castling and rejects self-check,
  including exposed rays after en passant. Lists use spaces and lexical
  order. An empty list prints a blank line.
* `trace COORD ...` follows up to 64 space-separated legal moves and undoes
  them. It prints a FEN for the starting position, each step (`>`) and each
  undo (`<`). An illegal suffix prints `invalid` after unwinding.
* `count N` prints one `MOVE PATHS` per legal root move and a final
  `total PATHS`. Depth zero has one empty path. A position with no legal
  moves at positive depth contributes zero.

All depths count half-moves. Supply one digit from 0 to 5, with at
least 1 for `go` and `hold`. Even a loose bound of 64 pieces with 32 moves
each fits the u64 path count at this limit. Large trees can still be
expensive. There is no clock.

## Search

`go N` runs consecutive depths 1 through N. Each line reads
`depth N best MOVE score S line MOVES...`. The line starts with the best
move. A terminal position or depth zero gives an empty line and best
`-`. Scores are from the side to move. Checkmate scores -100000 and
stalemate zero even at the horizon. Only stalemate counts as a draw.
Equal scores choose the first coordinate in lexical order at each ply.

`material` lists friendly square values and the static balance. Pawns,
knights, bishops, rooks and queens are worth 100, 320, 330, 500 and 900.
Three single-depth commands support comparisons.

| Command | Search |
| --- | --- |
| `reference N` | Exhaustive negamax. |
| `prune N` | Alpha-beta with lexical ordering. |
| `cached N` | Alpha-beta with a persistent table. |

`table S` replaces the single-depth table with S empty slots (default
128, maximum 4096, zero disables storage). A hit requires all pieces,
side, rights, en passant target and remaining depth to match. The move
counters do not affect these draw rules. A stored line is copied on use.
Only scores strictly inside the original search window are stored. A
score on or beyond either edge might be a bound.

## Rounds and publication

A script starts on search 1. Each successful `position` and each `go`
starts a new search, even on an unchanged board. Depth one is expected
first. Only a complete batch for the active search and next depth
advances this cursor. The owner checks that every expected root move
appears once, then selects by score and root index. The depth rows
from `go` record immediate publication after each join.

To control the interval between join and collection use these commands.

| Command | Result |
| --- | --- |
| `hold D` | Compute one depth and print `held HANDLE ID D`. |
| `submit HANDLE` | Print `publish ID D` and the selected line or `discard ID D REASON`. |
| `release HANDLE` | Drop the retained batch and print `released HANDLE`. |
| `cancel` | Print `cancel ID` and stop accepting replies and computing holds for this ID. |

Handles start at 0 and stay valid until release. Redelivery of an
accepted depth is a duplicate. Early submissions can be retried after
intervening depths arrive. Search IDs and handles never wrap or get
reused within a session. Exhaustion returns an error. Storage grows
with the longest command and the retained batches. Release old handles
in long scripts. Rejection never rolls back private table writes.

For a small example, feed `fixtures/replacement.in` to the command above.
Submitting handle 0 must print `discard 2 1 obsolete` before handle 1
publishes h7h8q. The harness removes only the search ID guard from a
copy under `target/`. It requires the exact wrong transcript, including
a7a8q on the board with no a7 pawn.

## Workers

`dispatch paired` (default) visits two worker records with
`std::slice::par_for_each`. `dispatch serial` calls them in sequence.
`schedule normal` assigns even root indices to worker 0 and odd to worker
1. `schedule reverse` swaps the assignments. Each worker borrows the
same position, searches its own board using linear undo records and
keeps its own 128-slot table across depths and replacements. A worker
with no moves returns an empty proposal. Only the owner uses I/O.

`stats` prints nodes including the root, cutoffs, table hits and collisions
for the latest computation. `workers` prints these costs for each depth
of the latest `go` or the single round of the latest `hold`, followed by
the two worker rows in worker order. Each round includes one root visit
in addition to both workers' visits. These rows contain no proposed moves
or scores. The opposite-corner kings have 13 visits at depth two by
exhaustive search and 9 with two cutoffs using `prune`. Both choose
a1a2 h8g7.

A grant is a ceiling. The interpreter can run serially. The program
relies on the join and stable worker indices, never on Linux thread
identity. A future pool with ordered replies could replace the dispatch
and reply collection in `rounds.vva`. The owner's search and depth
checks would still be needed after a position change.

## Reproduce

Use Linux, Python 3 with assertions enabled and rustc supporting edition
2021. All temporary sources and executables go under `target/`.

```sh
p=examples/programs/plysearch
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
python3 -B "$p/check.py" interpreter --speed-only
python3 -B "$p/check.py" native --speed-only
```

`--through N` runs the cumulative checks for 1 through N. The harness
emits fresh valvalia IR with `--no-store`. It builds a Rust witness from
the same modules with standard I/O, ordinary structs for linear records
and scoped threads for the paired worker loop. Python independently
walks attacks outward, copies a dictionary of occupied squares per
child, searches exhaustively, predicts publication and replays lines.
The initial counts also have fixed totals 1, 20, 400 and 8902.

Stage 12 runs five passing programs from `fixtures/ownership` and checks
each deliberate mistake against a diagnostic and location. Both languages
reject a second undo, a write while a board iterator is live, two arms
writing one slot and use of a transferred line. Valvalia also rejects a
cutoff that skips undo. Rust allows dropping the ordinary record. Linear
consumption alone cannot prove correct restoration, pairing with the
right board or freshness of a worker's answer.

Stage 13 checks the adjacent pair of calls in the emitted worker loop,
compares both assignments with serial dispatch at grants 1 and 2,
samples the built native program through Linux `/proc` and tests replies
before EOF. `--threads-only` runs these checks separately.

The speed cases time the opening count at depth three and ten depth-three
table searches with cold and warm tables. Cold clears the table before
each search. Warm primes two endgames then requires ten root hits.
Elapsed times include priming, startup, IR loading, native emission when
selected and script I/O. They exclude compilation to IR, rustc -O and
Python verification. Small Rust times include substantial process
overhead. The cumulative check verifies the answers without a speed
threshold.
