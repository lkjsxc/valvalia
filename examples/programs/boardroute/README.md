# Board Route

From the repository root with a compiler and its sibling library, Rust 1.97
and Python 3.11 on PATH, run the cumulative checks.

```sh
export VALVALIA_COMPILER=/home/coder/workspace/vva-compilers/main-68b1964e6/valvalia
for engine in interpreter native; do
    python3 -B examples/programs/boardroute/check.py "$engine" --through 11
done
```

One request per line on standard input. `board TOP BOTTOM` expands slash-separated
rows of dots and hashes. A dash denotes an empty row and a tilde no rows.
`cell TOP BOTTOM LAYER ROW COLUMN` prints the zero-based layer-major, row-major
index and tile. Each dimension is at most 16, each layer at most 64 cells.
Input is bounded at 64 KiB per run and 4096 bytes per line. Replies share
a 1 MiB budget plus a final error line. Only input and out are granted.
