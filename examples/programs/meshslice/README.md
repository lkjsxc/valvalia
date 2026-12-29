# Mesh Slice

Slice a small integer OBJ model offline. The output describes exact contours,
straight fill runs and travel between runs. It contains no machine commands.

From the repository root, set `VALVALIA_COMPILER` to the path of a valvalia
binary with a sibling `library` directory. To inspect the tube fixture and
then produce two layers with four worker records, run

```sh
p=examples/programs/meshslice
{ echo 'inspect -1 4 4'; cat "$p/fixtures/tube.obj"; } |
  "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out
{ echo 'parallel 0 2'; cat "$p/fixtures/tube.obj"; } |
  "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant threads=4
```

At k = 0 the inspector finds an outer contour and a hole. Its row at
y = 9/2 shows the bore between the solid intervals.

```text
row 4 y 9/2
solid 0 3 region 1
gap 3 7 region 2
solid 7 10 region 1
```

## Requests

Input is UTF-8, at most 1 MiB for the whole batch.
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

## Inspecting damage and empty space

Use `inspect first count [j]` to group faces by connected mesh edges. The
surface numbers follow first face order. Each summary includes its first
OBJ line, face and edge counts, z extent, open and branching edge counts.
After the summaries come duplicate face lines, then one record per height.

- `empty` means no triangle intersects this plane. This includes gaps between parts.
- `broken` lists each open or branching edge crossing the plane, its vertex
  indices, exact crossing point and all incident face lines.
- `skipped` means the plane intersects an invalid mesh without crossing a
  defective edge. A missing horizontal cap can produce this result.
- `closed` includes the number of segments per surface, canonical ring
  numbers, parent and nesting depth, bounds, counts of occupied rows,
  split rows and spans. Depth zero is an outer contour. Odd depths mark
  holes and positive even depths mark islands.

For a closed layer, the optional j from -64 through 63 requests a detailed
row at y = j + 1/2. Each solid and intervening gap names its innermost
ring. Region 0 is outside all rings, as between two disjoint boxes. A row
without spans reads `clear`. The final summary counts the four layer states
and gives the first empty and broken k when present. Meshes that fail the
edge or duplicate checks never produce fill. A detected contour contact
is an error. The inspector only samples one vertex per ring for nesting
and cannot rule out all contacts or intersections.

## Geometry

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

Inspection checks one interior sample per reported row interval against
ring parity. It uses the mediant of the left endpoint and the first vertex
on the row strictly inside the interval. If no such vertex exists, it uses
the right endpoint instead.
At horizontal boundaries the same half-open rule applies. Adding these
two numerators and denominators gives magnitudes at most 2^32 and 2^25.
The homogeneous sample has |X| and |Y| at most 2^33 and D at most 2^26.
In its orientation determinant with two contour points, the three signed
terms are bounded by 2^55, 2^56 and 2^56. Their sum fits in i64.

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

Use `serial` for a single sweep, `bands` for four contiguous bands or
`interleave` for four ascending sequences of stride four. These three
schedules run serially. Use `parallel` for the interleaved schedule with
`std::slice::par_for_each` or `reverse` to reverse the assignment of those
sequences to the same four positions. Each worker keeps its own sweep
between calls and borrows the shared mesh, edge table and event lists.
Only the owner reads input and writes joined results. Grant input and out for all
modes. Use `--grant threads=N` to set a ceiling on threads for parallel work.
The four worker records persist independently of the number of threads.

An optional fourth header field in these five modes
sets the per-layer segment limit, from 0 through 1024 (the default).
Each join produces at most one message per live worker. The owner consumes
these in worker order, writes the consecutive prefix in height order and retains
later pages until their predecessors arrive. Interleaving needs at most
four pending results. Bands can retain up to the request length, at most 64.

The first failed layer in height order gets an error with k and its reason.
Earlier complete layers stay written. The owner drains later work, checking
the message order and each worker's final state. Its end records are followed
by buffer, giving peak pending results and peak payload bytes (layer text
alone, including newlines), visits to active faces, peak sum of all workers'
active prefix lengths after a step (including retired workers), and rounds
including the last end. The final complete or incomplete marker counts layers written.
These counts exclude allocation overhead, scratch, index and input storage.

## Checks

Use Python 3 with assertions enabled, rustc on PATH and Linux /proc for the
native thread samples. Run one engine at a time. Use any stage from 1 to 13
to stop after that cumulative set of checks.

```sh
p=examples/programs/meshslice
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
```

Python rescans faces with Fraction, walks the graph of exact positions and
classifies the midpoint of each interval between distinct row crossings.
Hand-computed spans cover boxes and the tube. A scratch copy pairs each
ring separately. The checks require this change to preserve the contours
while producing [0,10] and [3,7] at z = 1/2 and y = 9/2, in place of
[0,3] and [7,10]. Rust uses integer ratios and scoped threads.

Stage 13 follows direct calls from the worker round in fresh valvalia IR to
the pair of recursive calls under `par`. It compares serial, parallel and
reversed streams at thread ceilings 1, 2 and 4, including ordered errors,
the end of each worker and the final marker. The native check samples the
process thread count while verifying twelve repetitions of a 32-layer tube.
Sampling can miss short-lived threads.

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
