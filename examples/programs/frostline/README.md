# Frost Line

How far can frost travel around a wall in seven ticks? From the repository
root, with `VALVALIA_COMPILER` set to the valvalia executable, run

```sh
dir=examples/programs/frostline
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$dir/main.vva" \
  --engine interpreter --grant input --grant out --grant threads=1 \
  < "$dir/cases/detour.in"
```

The [input](cases/detour.in) gives height and width (each 1–16), ticks
(0–20), then one row per line. A seed (`F`) is frozen at tick 0.
Each tick freezes every open cell (`.`) with a frozen neighbor above,
below, left or right at the start of the tick. Edges never wrap.

```text
3 5 7
F.#..
..#..
.....
```

The output gives the first frozen tick at each position. Walls (`#`) stay
at −2. The top right cell needs eight ticks, so it is still open (−1).

```text
0 1 -2 7 -1
1 2 -2 6 7
2 3 4 5 6
```

## One tick at a time

[main.vva](main.vva) uses `std::slice::par_chunks_mut_with` to lend each
worker one output row and share the entire previous grid and tick. The
buffers swap only after all rows finish. A left-to-right update in place
would freeze all of `F...` in one tick. The [corridor](cases/corridor.in)
must give `0 1 -1 -1`.

valvalia checks both arms of a `par` together. With
`fn freeze(row: &mut [i32]) { row[0] = 1; }` and a mutable array named
`output`, the compiler rejects
`par { freeze(&mut output), freeze(&mut output) };` with `E_BORROW` at
the second loan. The [parallel call rules](../../../docs/language.md#paired-calls)
also exclude host effects through calls inside the workers. All stream
access stays in `main`.

## Check both engines

[check.py](check.py) starts a breadth-first search at all seeds and stops
at the tick limit. It compares complete output rows for each fixture under
both `threads=1` and `threads=2`, one invocation at a time.

```sh
export VALVALIA_COMPILER
nice -n 19 ionice -c 3 python3 examples/programs/frostline/check.py interpreter
nice -n 19 ionice -c 3 python3 examples/programs/frostline/check.py native
```
