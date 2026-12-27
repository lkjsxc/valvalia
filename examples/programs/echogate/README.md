# Echo Gate

Record a ghost that opens two gates just as you reach them. Both tracks
run from 0 to 5. Start at 0 and finish the last tick at 5 to win.

From the repository root, run with a built valvalia compiler.

```sh
export VALVALIA_COMPILER=${VALVALIA_COMPILER:-target/valvalia}
p=examples/programs/echogate
"$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter --grant input --grant out
```

Enter 5 to 12 moves for the ghost, then the same number for yourself.
Use `L` for left, `R` for right and `.` to wait. On each tick the ghost
moves first and ignores gates. You can cross between 2 and 3 in either
direction while the ghost is at 1, and between 4 and 5 while it is at 3.
A closed gate or the end of the track costs a tick and leaves you in place.

Try these two lines.

```text
...RRR
RR.RRR
```

Each row gives the ghost position followed by yours. Waiting on tick three
puts your next move through the first gate just as it opens.

```text
0 1
0 2
0 2
1 3
2 4
3 5
win
```

Enter another pair to restart at 0. End input with Ctrl-D on an empty line.
A malformed or incomplete pair produces `invalid`. For three rounds at once,
redirect input from [demo.in](demo.in) and compare with [demo.out](demo.out).

## One round, two drivers

In [main.vva](main.vva), `round` calls `Moves::play` for a move and
`Moves::show` for the resulting positions. The default entry uses
[`suspend`](../../../docs/language.md#suspended-functions) to pause at each
call. The driver replies with the corresponding input byte or writes the row
and resumes with `()`. Add `--entry direct` to call the same function with a
`Tape` that implements both operations. Only the drivers handle the streams.

## Check

With the variables above and Python 3.10 or later, run each engine in turn.

```sh
for engine in interpreter native; do
    python3 "$p/check.py" "$engine" || exit 1
    python3 "$p/check.py" "$engine" --wrong-order || exit 1
done
```

[The check](check.py) compares every row and verdict with a Python model
for both entries. It tries all 243 five-move replies to `..RRR`, including
`RRRL.` where the reverse crossing is blocked. It also checks waiting,
leaving 5, track limits, replay and invalid input.

`--wrong-order` swaps the two moves in a temporary copy. For `..RRR` and
`RRRRR`, the live positions must change from `1 2 3 4 5` to `1 2 2 3 4`
and the verdict from `win` to `loss`. The check also compares the whole
batch against the model using the previous ghost position.
