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

The fill mode adds span j left right for y = j + 1/2. Include lower
endpoints, exclude upper ones and skip horizontal edges. Pair all loops'
crossings together, drop zero lengths and merge touching intervals. The
crossings diagnostic takes up to 1024 sorted integer x values in [-64,64]
instead of OBJ, using the first k as j. An odd count is an error.

For homogeneous endpoints A,B ordered by y and r = 2j+1, the intersection
numerator is 2(Xa Yb - Xb Ya) + r(Xb Da - Xa Db), denominator
2(Yb Da - Ya Db). With |r| <= 127 these magnitudes are at most 2^31 and
2^24, respectively. The denominator is positive on a crossing. Even a
difference of two cross products in a ratio comparison fits in 2^56.

The route mode prints the loops followed by the ordered path within each
layer. A fill line joins two exact x,y endpoints. A travel line is the
jump from the end of one run to the start of the next, including across a
hole. Such a jump never deposits material. On odd j (including negative odd
rows), print the rightmost interval first and fill towards decreasing x.
Layers are independent. There is no movement between layers in this format.

The sweep and scan modes print the sorted active face numbers before
each layer of contours. Scan visits every triangle at every height. Sweep
keeps a dense unsorted prefix, with one reverse index per face and two
sorted event lists. Entry is inclusive and exit exclusive. The caller checks
the prefix length before passing the slice through two length contracts.
The event cursors and face indices are still checked during execution.

The steps diagnostic partitions consecutive heights into four contiguous
bands. It shows each serial round before reordering. Each live worker sends
one worker line and a layer, even for an empty layer, or one end record
giving worker index, layer count, active face visits, final active count
and peak active count at a cut. The first workers take any extra heights.
All positions in the worker vector persist until the final join.

## Ordered output

Use serial for a single sweep, bands for four contiguous bands or interleave
for four ascending sequences of stride four. An optional fourth header field
sets the per-layer segment limit, from 0 through 1024 (the default).
Each join produces at most one message per live worker. The owner consumes
these in worker order, writes the consecutive prefix in height order and retains
later pages until their predecessors arrive. Interleaving needs at most
four pending results. Bands can retain up to the request length, at most 64.

The first failed layer in height order gets an error with k and its reason.
Earlier complete layers stay written. The owner drains later work, checking
the message order and each worker's final state. Its end records are followed
by buffer, giving peak pending results and peak payload bytes (layer text
alone, including newlines), visits to active faces, maximum sum of live
prefix lengths after a step (including retired states), and rounds including
the last end. The final complete or incomplete marker counts layers written.
These counts exclude allocation overhead, scratch, index and input storage.

## Measuring the two algorithms

The full and incremental modes print every routed layer and give the number
of height tests, active triangle visits, layers and payload bytes. Full
counts a triangle range test once per layer. Incremental counts one
non-horizontal check per triangle during setup plus every comparison of an
entry or exit height with k, even the first future event on each list.
Sorting and interpolation work are excluded from the test count and
included in the elapsed time.

Stage 11 builds 16 disjoint boxes at varying heights and requests 32 layers.
Expect 6144 full tests or 509 incremental tests, 248 active visits and 4110
bytes of identical layer text. The harness times each whole invocation with
a monotonic host clock. valvalia starts with freshly emitted IR, so the
timings include loading, checking and any native emission. Rust starts with
an optimized executable. These are one-shot application timings, sensitive
to scheduling and startup cost. They cannot isolate kernel speed.

## Ownership controls

Stage 12 checks the six failing fixtures under fixtures/ownership and runs
each matching _ok file. These cover aliasing the same endpoint, removing a
path while its endpoint is in use, growing the vertex table under a borrowed
face, escaping local scratch, reusing a moved layer and writing to the mesh
while a parallel arm reads it. Rust checks the same function bodies as
library functions. Only the parallel syntax is translated to two calls
joined by std::thread::scope. The harness checks diagnostic codes on both
sides and the source locations and reasons on valvalia.
