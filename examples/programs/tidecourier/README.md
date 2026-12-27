# Tide Courier

Carry one parcel at a time to the dock. Every move or wait advances the tide
by one tick. The [demo](demo.txt) crosses two tidal channels, attempts a blocked
wait, delivers a parcel and undoes the delivery.

From the repository root, set `VALVALIA_COMPILER` to the valvalia executable.
The only grants are standard input and standard output.

```sh
p=examples/programs/tidecourier
"$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter --grant input --grant out < "$p/demo.txt"
{ cat "$p/levels/delta.txt"; printf '\nhint\nsolve\n'; } |
  "$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out
```

Try [Inlet](levels/inlet.txt), [Ferry](levels/ferry.txt) and
[Delta](levels/delta.txt) for one, two and three parcels respectively.

## Replay format

Send a rectangular map, a blank line and up to 96 command lines. Use LF
and UTF-8. The program reads a batch through EOF, up to 65,536 bytes.
A line containing only `--` separates games. Each game starts at tick 0
with empty hands. Coordinates and command numbers start at 1.

| Tile | Meaning |
| --- | --- |
| `S`, `D` | One start and one dock |
| `.`, `#` | Permanent floor and wall |
| `a` through `z` | One to three distinct parcels |
| `0`, `1`, `2` | Arrival tick modulo 3 must equal this digit, even for a wait |

The grid has at most six rows and six columns. Arrival with empty hands
picks up an unclaimed parcel. Crossing another parcel while carrying one
leaves it there. Docking delivers the parcel in hand. The last delivery
wins and blocks further movement until undone.

| Command | Result field |
| --- | --- |
| `north`, `east`, `south`, `west`, `wait` | `move` or `blocked` |
| `undo` | `undo` restores the snapshot before the last successful action, or `empty` |
| `hint` | `hint ACTION LENGTH` includes the first action in the remaining length |
| `solve`, `solve N` | `path ACTIONS` gives a shortest solution |
| Other input | `invalid COMMAND_NUMBER` |

Output contains a `start` record followed by one record per command.
Blocked moves, errors and queries leave the entire game unchanged.

```text
TICK ROW COLUMN HAND DELIVERED WON RESULT
```

Hand and delivered parcels use their map letters. Delivered letters follow
map reading order. Won is 0 or 1. Actions use `N E S W T` in tie-breaking
order, with `T` for wait. A dash denotes an empty field, including the
path and hint action after winning. For example, solving `S2aD` gives
`0 1 1 - - 0 path TEEE`.

The search counts distinct states including the start and winning state.
The default ceiling is 12,000. An unsigned decimal N from 0 to 12,000
sets a per-query ceiling. `budget COMMAND_NUMBER COUNT` means admitting
a new state would exceed it. `unreachable COMMAND_NUMBER COUNT` means the
queue emptied. The [solver](search.vva) visits each position, tide phase,
hand and delivered set once. Its table has 36 × 3 × 4 × 8 slots including
impossible combinations, so only a reduced budget can bind. Predecessor
indices reconstruct the path. Neither absolute time nor undo history
affects the legal futures of a state.

A malformed map yields `level ROW COLUMN CODE` in place of game records.
A missing tile points to column 1 after the last row. Excess commands
reject the game with `commands 97`. Batch input failures use `input`
followed by `size`, `encoding` or `read`.

## Independent turns

Prefix two games with a separate `@pair` line to interleave them.
`@cancel N` instead drops the first game after N commands (0 through its
script length). Records are grouped by game in input order. The cancelled
game includes its start and completed prefix. A malformed pair yields
the first input error, `pair count` or `pair index`.

[Replay](replay.vva) borrows the board and asks a provider for each
command, moving the previous observation into the request. The
[driver](driver.vva) either calls that same generic function directly or
stores two suspended calls in a vector and resumes them in turn. A plain
Rust or C call alone supplies no continuation of this kind.

## Checks

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/tidecourier/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/tidecourier/check.py native
```

The [oracle](check.py) tracks actual parcel locations and keeps complete
paths in its queue. It compares whole transcripts, including interleaving
and cancellation against direct controls. A temporary copy under `target/`
drops tide phase from the search key. The check requires that copy to
report `unreachable 1 1` on `S2aD` while still finding `EEE` on `S1aD`.
