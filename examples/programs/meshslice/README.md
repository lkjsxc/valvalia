# Mesh Slice

From the repository root with VALVALIA_COMPILER set to a valvalia binary beside its library, run

```sh
p=examples/programs/meshslice
{ echo 'model 0 1'; cat "$p/fixtures/triangle.obj"; } |
  "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out
python3 -B "$p/check.py" interpreter --through 1
python3 -B "$p/check.py" native --through 1
```

Checks need Python 3 and rustc on PATH. Input is UTF-8, at most 1 MiB.
Start a request with a mode, first integer k and count (1 through 64).
Each k must be in -64 through 63. Follow with OBJ records, one per line.
Separate requests with a line containing only %% and LF line endings.
A dot on its own line ends each response. Batch input failures return just an error.
The model mode prints the vertices and face indices with each face's OBJ line.
Errors give the first bad OBJ line (1-based, zero for request errors) and a reason.

Use integer v x y z in [-64,64] and f a b c with positive one-based indices
into earlier vertices. Whitespace and comments from # to end of line are ignored.
Limits are 512 vertices and 1024 nondegenerate triangles. At least one face is required.
