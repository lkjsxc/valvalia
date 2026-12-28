# Ply Search

Run a UTF-8 script from the repository root. One command per line. The program
starts at the ordinary opening position. Each failed command prints
`error BYTE REASON` with a zero-based byte offset into the argument.

```sh
p=examples/programs/plysearch
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out < "$p/fixtures/positions.in"
python3 -B "$p/check.py" interpreter --through 1
python3 -B "$p/check.py" native --through 1
```

* `position FEN` checks and echoes all six fields and replaces the position on
  success. Use single spaces, maximal empty runs, one king per side, canonical
  KQkq order, and target rank six for White to move or three for Black.
  Counters are unsigned decimal through 4294967295, full move at least one.
  The parser checks syntax and king counts without proving reachability.
* `move COORD` parses and echoes distinct squares and an optional lower-case
  b, n, q or r suffix. It leaves the position alone.

The harness builds a Rust witness from the same modules with a standard I/O
entry point and compares both tools against the written transcript.
* `attacks w` and `attacks b` list controlled squares, including defended
  pieces and attacks by pinned pieces. `candidates` lists moves before
  checking own king safety. Lists are space-separated in coordinate order.
* `trace COORD ...` follows up to 64 moves and undoes them, printing a
  FEN for the starting position, each step (`>`) and each undo (`<`).
  An invalid suffix prints `invalid` after unwinding. The linear record
  must be consumed on every normal path. Rust uses the same struct
  without the linear modifier.
* `legal` includes both castles and rejects self-check, including exposed
  rays after en passant. Candidates include promotions and en passant, and
  leave castling to the legality pass. Trace accepts legal moves only.
* `count N` prints one `MOVE PATHS` per legal root move and a final
  `total PATHS`. N is one digit from 0 to 5. Depth zero has one empty
  path. A position with no legal moves at positive depth contributes
  zero. Even 64 pieces with 32 moves each fit the u64 path count
  at this limit. Large trees can still be expensive.

`check.py` uses Rust 2021 and Python 3. The Python oracle represents a board
as a dictionary of occupied file/rank pairs, walks attacks outward, and
copies a fresh dictionary on each move. Initial counts through depth three
are also checked against 1, 20, 400 and 8902.

## Evaluation

`material` lists friendly square values and the static balance. Pawns,
knights, bishops, rooks and queens are worth 100, 320, 330, 500 and 900.
The balance is always from the side to move. `reference N` searches
every legal path. A terminal node scores -100000 in check or zero
otherwise, including at depth zero. Only stalemate counts as a draw.
Equal scores choose the first coordinate in lexical order at each ply.

A search prints `depth N best MOVE score S line MOVES...`. The line starts
with the best move, or is empty with best `-` if there is no move to
report. The oracle replays each full line and checks its endpoint.

`prune N` uses the same ordering with alpha-beta cutoffs. `stats` prints
node visits (including the root), cutoffs, table hits and collisions for
the last search separately. The opposite-corner kings fixture has 13
visits at depth two by exhaustive search and 9 with two cutoffs. Every
move ties. Both searches must return a1a2 h8g7 and restore the board.

`cached N` uses a persistent direct-mapped table. `table S` replaces it
with S empty slots (default 128, maximum 4096, zero disables storage).
The slot hash is only an index. A hit requires all pieces, side, rights,
en passant target and remaining depth to match. The move counters do not
affect these draw rules. A stored line is copied on use. Only scores
strictly inside the original search window are stored. A score on or
beyond either edge might be a bound.

`go N` (1 to 5) runs successive depths 1 through N. A pair of workers
splits the sorted root moves by even and odd index. `schedule reverse`
swaps assignments and `schedule normal` restores them. The workers have
separate boards and 128-slot tables retained across depths and position
changes. A worker with no root moves returns an empty proposal. The
owner checks that every expected index and root is represented once,
then compares by score and root index. `stats` includes one root visit
and both workers' totals for the last completed depth.

## Publication

A script starts on search 1. Each successful `position` and each `go`
starts a new search, even on an unchanged board. Depth one is expected
first. Only a complete batch for the active search and the next depth
advances this cursor. The serial `go` command publishes immediately
after each join. Its depth rows are the publication log.

To control the interval between join and collection use these commands.

| Command | Result |
| --- | --- |
| `hold D` | Compute one positive depth, then print `held HANDLE ID D`. |
| `submit HANDLE` | Print `publish ID D` followed by the selected line or `discard ID D REASON`. |
| `cancel` | Print `cancel ID` and stop accepting replies and computing holds for this ID. |

Handles start at 0 and remain addressable for the script, so duplicate
delivery and retries of early submissions are observable. Rejection
never rolls back table writes. The owner checks cancellation, identity,
depth and proposal completeness before publishing. A linear move token
cannot certify that an owned proposal still describes the current search.

For the smallest stale-result example, use `fixtures/replacement.in`.
Submitting handle 0 must print `discard 2 1 obsolete` before handle 1
publishes h7h8q. The harness removes only the identity guard from a copy
under `target/`. It requires the exact wrong transcript, including a7a8q.

## Timing

Run `python3 -B examples/programs/plysearch/check.py interpreter --speed-only`
and the same with `native` for matching Rust and valvalia process times.
The opening case counts depth three. The cold case runs ten depth-three
table searches, resetting the table before each one. The warm script
first primes two endgames, then runs ten more searches in the same
process and requires ten root hits. The times include priming, startup,
IR loading, native emission when selected, stdin and output. They exclude
source compilation to IR, rustc -O and Python verification. Small Rust
times include substantial process overhead. The cumulative check verifies
the same answers with no timing threshold.

## Ownership checks

The five programs in `fixtures/ownership` pass together. The harness changes
one use in each copy and checks the failure site and diagnostic. Both
languages reject a second undo, a write while a board iterator is live,
two arms writing one slot and use of a transferred line. Rust uses scoped
threads for the two writes. Both passing iterators are explicitly dropped.
Valvalia additionally rejects a cutoff that skips undo. In the Rust
translation the ordinary record may be dropped. Linearity alone cannot
prove correct restoration, pairing with the right board or freshness of
a worker's answer. The traces and the delivery checks cover those cases.
