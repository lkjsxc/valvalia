# Bar Cut

All lengths use the same unit. Each input line contains a command, saw width,
bar count, pairs of bar number and length, piece count and pairs of name and
length. Use ASCII whitespace between fields. Names use 1–24 ASCII letters,
digits, underscores or hyphens. Bar numbers and names are unique within a job.
Numbers have one to six decimal digits. Lengths and IDs are positive. There
are at most eight bars, sixteen pieces and 100,000 search nodes per search.
Errors give the one-based token number and reason.

`stock` reports saw width, bar count, total length and piece count. An empty
order takes zero stock. Run from the repository root with Rust on PATH and
VALVALIA_COMPILER set to the compiler beside the library.

```sh
B=examples/programs/barcut
V=$VALVALIA_COMPILER
"$V" run "$B/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < "$B/stock.txt"
python3 -B "$B/check.py" interpreter --through 1
python3 -B "$B/check.py" native --through 1
rustc --edition=2021 -O "$B/witness.rs" -o target/barcut-rust
target/barcut-rust < "$B/stock.txt"
```

`one` expects one bar. Read `P name id low high` as a piece and
`K id low high` as the metal lost to one cut. `R id low high` is the new
remainder. All intervals are half-open. Exact fits consume no saw width.
An impossible step gives the one-based order index.

`replay` takes one additional bar number per piece. The first missing, extra,
unknown or impossible assignment is reported by order index. `U id` marks
an unopened bar, `T id low high` a positive offcut. Read the final three
numbers as stock taken, cuts and saw loss.
