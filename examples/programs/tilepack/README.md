# Tile Pack

From the repository root set VALVALIA_COMPILER to the valvalia executable
with its sibling library directory. Each stage checks all earlier stages too.

```sh
python3 -B examples/programs/tilepack/check.py interpreter --through 6
python3 -B examples/programs/tilepack/check.py native --through 6
"$VALVALIA_COMPILER" run examples/programs/tilepack/main.vva --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out < examples/programs/tilepack/fixtures/grid.txt
```

One request per line. Use `grid SIDE COLS ROWS SLOTS FRAMES` followed by
the full pixel rows of all frames, one word of digits 0–3 per row.
Dimensions count tiles. Output lists their pixels in row order.

## Why look ahead works

At a miss, pin every current hit and each tile just loaded. Compare a plan
that evicts A with one that evicts B, where B's next use is later or absent.
Until A or B is needed again, mirror all other choices. If the first plan
drops B, the second drops A and their contents agree. Otherwise the first
demand among the pair includes A. The second plan already holds A and can
spend the saved load on B if necessary, even if both occur together.
Equivalently, give the second plan a virtual copy of the first plan's cache
after that frame, deferring any speculative load until its first demand.
This never adds a load and never touches a current pin. Repeating the exchange
fixes the entire eviction order. Equal next uses allow the lowest slot.
