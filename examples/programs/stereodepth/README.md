# Stereo depth

Run from the repository root with a valvalia compiler and its adjacent library.

```sh
P=examples/programs/stereodepth
"$VALVALIA_COMPILER" run "$P/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out < "$P/fixtures/pair.txt"
python3 -B "$P/check.py" interpreter --through 1
python3 -B "$P/check.py" native --through 1
```

One line per request, unsigned decimals separated by spaces. Start with
`mode id width height D radius margin`. Mode 1 reads a left row then a right
row for each y, and prints the two decoded arrays. A single shape applies to
both arrays. Errors give a one-based field number, or zero for the entire
line. A dot on its own ends each reply.
