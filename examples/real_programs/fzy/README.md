# fzy filter

This is a translation of the non-interactive filter in John Hawthorn's
[fzy](https://github.com/jhawthorn/fzy/tree/34b88869d022e861da4846c4463aea3ddfb3ff30)
([MIT](LICENSE)). From the repository root, run

```sh
target/valvalia build examples/real_programs/fzy/main.vva -o target/fzy \
    --grant args --grant input --grant out --grant status --grant threads=4
printf 'az\nab\na\n' | target/fzy -s -e a
```

```text
inf	a
0.895000	az
0.895000	ab
```

`-e QUERY` prints all matches in rank order. Add `-s` for scores and `-0`
for NUL-delimited input. Output always uses newlines. The corresponding
long options are `--show-matches`, `--show-scores` and `--read-null`.
The scope is ASCII input and these filter options. There is no terminal picker.

[Scoring](scoring.vva) follows the default C weights. An empty query
matches everything. Empty input records are skipped. Matching candidates
longer than 1,024 bytes stay in the list with score `-inf`.
[Workers](choices.vva) borrow one input buffer, compute scores with private
scratch space and return slices across recursive joins. For equal scores
the original input index takes the place of C's pointer comparison.
Only the caller writes the ranked lines.

## Compare with C

The [check](check.py) needs Python 3, Git, make, a C compiler and a local
fzy repository containing the linked revision. It reads that commit directly,
builds the original filter with its default settings in a temporary directory
and runs both implementations in the C locale.

```sh
git clone https://github.com/jhawthorn/fzy.git target/fzy-source
python3 examples/real_programs/fzy/check.py target/valvalia target/fzy-source
```

The check compares stdout bytes and successful exit status on both engines,
with thread ceilings 1 and 4 and chunk sizes 512 and 1. A ceiling bounds
concurrency. The interpreter runs the arms in order. [Another entry](positions.vva)
compares the borrowed hits to a serial sort of indices and prints each
match's score and positions for comparison with [C](positions.c).

Replacing the index comparison with lexical order must reverse the two
tied lines in the example. The compiler must also reject [writing to the
input while a hit is live](live.vva) and [passing stdout to a worker](output.vva).
