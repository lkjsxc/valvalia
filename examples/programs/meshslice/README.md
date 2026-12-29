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

Use edges for all repeated triangles and edges of incidence other than two,
with the first incident line and the vertex pair. Use closed to stop at the
first such problem (duplicates first). Either winding is allowed. All slicing
assumes closed shells without self-intersection, contact or mutual intersection.
Edge incidence alone cannot establish these geometric conditions.

The segments mode prints each k (meaning z = k + 1/2) and the number of
intersected mesh edges, then each cut face number (one-based) and its two x,y
points in side order. Signed fractions are reduced with positive denominators.
Each edge is interpolated once per layer. Its homogeneous denominator D is
twice the z span and at most 256. X and Y are weighted sums with nonnegative
weights adding to D, hence at most 16384 in absolute value. A triangle's
integer cross product components have magnitude at most 32768. All use i64.

The chains diagnostic takes pairs of mesh-edge IDs (0 through 1023) in place
of OBJ, one segment per line, up to 1024. It prints paths with an implicit
closing edge or reports the offending segment line.

The loops mode starts each layer with its k even if no face crosses it.
Each loop line lists the least x,y sequence among all rotations and both
directions, followed by the first point once more. Ordering is numeric.
Collinear points mark triangle boundaries. Loops appear in sequence order.
