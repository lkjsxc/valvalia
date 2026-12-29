# Tile Pack

From the repository root set VALVALIA_COMPILER to the valvalia executable
with its sibling library directory. Each stage checks all earlier stages too.

```sh
python3 -B examples/programs/tilepack/check.py interpreter --through 3
python3 -B examples/programs/tilepack/check.py native --through 3
"$VALVALIA_COMPILER" run examples/programs/tilepack/main.vva --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out < examples/programs/tilepack/fixtures/grid.txt
```

One request per line. Use `grid SIDE COLS ROWS SLOTS FRAMES` followed by
the full pixel rows of all frames, one word of digits 0–3 per row.
Dimensions count tiles. Output lists their pixels in row order.
