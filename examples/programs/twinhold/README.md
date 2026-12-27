# Twin Hold

Stow as much weight as possible in two empty holds. Enter six weights
(`1` to `3`) on one line, then six moves on the next. Each move takes
the next crate. Use `L` or `R` to stow it on that side, or `D` to discard it.

You lose on a second discard, a load above six, or a difference above two.
A losing turn shows the loads after the move. Capacity takes precedence
if both limits fail. Survive six turns to score the sum of the loads.

## Play

From the repository root, set `VALVALIA_COMPILER` to a built valvalia binary.
Omit the input redirection to play at the terminal.

```sh
game=examples/programs/twinhold
"$VALVALIA_COMPILER" run "$game/main.vva" --engine native --grant input --grant out < "$game/demo.in"
```

The first round of [demo.in](demo.in) pairs `213222` with `LRRLLR`.
Each row gives the turn, left load, right load and outcome.

```text
1 2 0 play
2 2 1 play
3 2 4 play
4 4 4 play
5 6 4 play
6 6 6 score 12
```

The [full trace](demo.out) also shows `DDLLLL` losing on turn two and
`LRRLLL` losing on turn six. The game reads both lines before playing,
so moves after a loss issue no crates. Each new pair starts a fresh round.
Use LF line endings. A malformed or incomplete pair ends play.

## Check

```sh
python3 examples/programs/twinhold/check.py interpreter
python3 examples/programs/twinhold/check.py native
```

[The check](check.py) compares every turn against Python counters for all
729 move strings on `213222` and three rounds with other weights. It repeats
the batch with a scratch copy that loses at a difference of two. That
change makes the first demo round lose on turn one.

[Crate](cargo.vva) keeps its weight private. Stowing, discarding and
rejecting a second discard each consume a crate by value.
[An early return](early_return.vva) skips rejection and leaves the crate
live. The check requires `E_OBLIGATION` at that return. This
[linear obligation](../../../docs/language.md#linear-values-and-normal-return-obligations)
checks that every issued crate is handled on normal exit. The counter
model checks which loads and scores those choices produce.
