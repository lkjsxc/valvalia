# Finite family checks

Run from the repository root with a current compiler.

```sh
target/valvalia test tests/conformance/across --no-library --jobs 1 --also-default --inline-limit 64
bash tools/const-functions-test.sh target/valvalia
```

The [jig](jig.vva) reads `X.X` and `.X.X`. A world is `3 * a + b`
for starting positions `a` and `b` on a row of six. Each strip already
contains two nicks. The limit of two forces the same pair of nicks on
both strips, so `a = b + 1`. Worlds 3, 7 and 11 put the plain contacts
at 2, 3 and 4 respectively. The linear reading can be used at the other
contact. Raising the limit to three also admits world 1, in which the
contacts are at 1 and 3. The shell test checks this edit on a warm build.

The [album](album.vva) reads `..` and `.X.` on a row of four. The
second strip locates the only nick. The first must avoid it, leaving
exactly two possibilities. In both, five serials cover four slots.

| World | Row | Slots in serial order | Removable indices |
| --- | --- | --- | --- |
| 1 | `..X.` | 0, 1, 1, 2, 3 | 1, 2 |
| 4 | `.X..` | 2, 3, 0, 1, 2 | 0, 4 |

The two low bits of the book's const parameter identify possible origins
of the longer strip. Exhibiting `Book<3>` returns the book and evidence
that all four slots are covered. Observing a right margin leaves `Book<2>`.
Its sale selects item 1 and returns the actual four remaining serials.
The shell test removes `.with_right_margin()` and checks a conflicting
world for **each** candidate. It also tries dropping the exhibited book
and selling twice. The [minimal refusal](no_sale.vva) uses the sets directly.

The [identity test](identity.vva) uses two equal columns for `read` and
a different one for `b`. The shell test checks the emitted IR, changes
only the type number of the parameter of `read` to that of `b`, and
expects `E_TYPE` at the call. Field types and layout still agree.

For an exhaustive check on a small domain, run the following with a fresh
output directory. The [generator](../../../tools/across-cases.py) enumerates
all 81 pairs of two-world columns over absent, zero and one, all nine
consensus questions and all 64 combinations of domain and choice table.
Every equality compares distinct input numbers, including on the diagonal.

```sh
python3 tools/across-cases.py target/across-cases
target/valvalia test target/across-cases --no-library --jobs 1 --also-default --inline-limit 64
```

The same generator also checks 158 variations of the complete programs.
It matches literal strips against possible boards and places the common
flash at each possible time. For the jig it tests all 49 pairs of
contacts under each nick limit. For the [clocks](../../../examples/synchronise.vva)
it pairs every voltage sample with every current sample. For the album
it tries every subset of origins, asking both for any sale and for each
of the five particular items.

```sh
python3 tools/across-cases.py --programs target/across-programs
target/valvalia test target/across-programs --no-library --jobs 1 --also-default --inline-limit 64
```
