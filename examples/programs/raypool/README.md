# Ray Pool

A numerical ray tracer with a line protocol. Every input and output is text.
Run from the repository root with a built compiler and Rust 1.97 on PATH.

```sh
export VALVALIA_COMPILER=/path/to/valvalia
D=examples/programs/raypool
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$D/main.vva" --engine native \
    --grant input --grant out --grant clock < "$D/fixtures/shadow.txt"
```

The program reads stdin, writes stdout and uses the monotonic clock for
`bench`. The input is a sequence of whitespace-separated commands, one per
line. The final newline is optional. A bad line prints `error LINE REASON`
with a one-based line number. Lines over 512 bytes are discarded through the
next newline. Use UTF-8 and decimal numbers. Each floating input must be finite
with magnitude at most 1,000,000. Positions, directions, colours and offsets
below use separate fields for each component. Indices start at zero.

## Scene

| Record | Meaning |
| --- | --- |
| `reset` | Clear geometry, lights, materials and sky. Keep the camera. |
| `camera W H EYE TARGET UP SCALE` | Each vector has three components. The vertical half-extent at unit distance is SCALE. Dimensions are 1 through 128. |
| `material M R G B MIRROR` | Set one of 64 slots. Each component is in [0,1]. Defaults are white with no reflection. |
| `sky R G B` | Set the miss colour in [0,1], initially black. |
| `light POSITION R G B` | Add a point light with channel strengths in [0,1], up to eight lights. |
| `sphere ID M CENTER RADIUS` | Add a ball of radius at least 0.000001. |
| `triangle ID M A B C` | Add a two-sided triangle with vertex triples A, B and C. |

At most 64 objects share a scene. IDs are unique integers from 1 through
65535. Materials can change after an object is added. The initial camera has
one pixel, eye at the origin, forward +Z, up +Y and scale 1. Right is up
cross forward. Rows increase downwards. Scale must be positive. Direction,
camera side vector and triangle cross product lengths must reach 0.000001.

## Queries

A RAY consists of ORIGIN DIRECTION LOW HIGH. The program normalizes the
direction, then tests distances in the closed interval [LOW,HIGH], LOW ≥ 0.
The lower ID wins at equal distance. Parallel triangle determinants have
magnitude below 1e-12. Barycentric edges allow 1e-12 rounding error. Boxes
expand by 1e-8. These are floating-point conventions for synthetic scenes.
Precision close to tangencies or at extreme coordinates is limited.

| Record | Output |
| --- | --- |
| `vectors` | Owned and borrowed sums, scaled vectors, dot products and unit vectors for three probes. |
| `ray X Y` | Unit direction through the cell centre. |
| `hit RAY` | `hit ID DISTANCE` or `miss`. |
| `scan N SEED` | N seeded beams from z=0, N ≤ 4096, seed ≤ 2147483646. Each prints `beam ID NANOUNITS` or `miss`. |
| `diffuse RAY` | One `light ID BLOCKER R G B` per lamp on a hit, otherwise `miss`. Blocker zero means no obstruction. |
| `trace DEPTH RAY` | `path R G B COUNT IDS...` with up to four reflections after the primary hit. |
| `sample X Y DEPTH SAMPLES SEED` | One `offset PIXEL INDEX U V` per sample, then `sample PIXEL R G B`. |
| `render SIDE DEPTH SAMPLES SEED` | A tiled frame with visit and completion counts. |
| `bench SIDE DEPTH SAMPLES SEED` | Same frame preceded by `elapsed NS` for allocation, tracing and merging. |

All secondary rays start at a distance of 0.000001. The upper limit is the
light distance for shadows and 100,000,000 for reflected and camera rays.
Lights use the positive cosine times the material and lamp colours, without
distance falloff. Direct light receives weight 1 minus the mirror fraction.
The rest follows the reflection until a miss or depth exhaustion. Exhausted
rays contribute no further light. Channels are clamped to [0,1] and rounded
half up to bytes after averaging in linear space.

DEPTH is 0 through 4, SAMPLES is 1, 4 or 16, SEED fits u32, and SIDE is 1
through 128. Each offset component becomes (value + 0.5) / 65536. Job and
pixel numbers are row-major. A frame starts with `frame W H SIDE JOBS`,
then `job ID COMPLETIONS` in ID order and `pixel ID JOB VISITS R G B` in
pixel order. Each job and pixel must have count one.

## Queue script

`queue CAPACITY SIDE DEPTH SAMPLES SEED N ACTIONS...` runs N actions, at
most 64, against the current scene. Capacity is 1 through 32. Each
`offer ID` reports accepted, full or closed. ID selects a tile in the current
grid. `take` reports empty, drained after closure, or
`done ID PIXELS SUM_R SUM_G SUM_B`. `close` reports pending count. End of
script closes and drains, then prints accepted and removed counts. Submitting
the same rectangle twice creates two distinct jobs. Each job captures its
camera and settings in an owned one-shot closure. The scene and output tile
are borrowed for the call only.

## Timing check

The three 32×24 frames in [speed.txt](fixtures/speed.txt) stress misses,
shadow rays and four reflections respectively. On one shared Linux x86-64
host the reflection frame took 23.38 s interpreted and 4.55 ms native before
skipping zero-weight local lighting and scanning scenes of one or two
objects directly. The corresponding times were 10.30 s and 2.06 ms after
the change. These are single observations under load. The miss frame was
slower interpreted and the shadow frame slower native in the second run.

## Ownership checks

[Five pairs](ownership/) use the same source with Rust and valvalia.
The driver enables the `good` or `bad` lines separately. It runs the passing
twins on the selected valvalia engine, checks Rust acceptance and matches
both compilers' refusal codes plus the valvalia source locations. The
queue guard is a user-defined exclusive borrow and the sender owns a
vector. These cases test move and loan rules without requiring host locks
or a channel library.

## Worker batches

`pool SIDE DEPTH SAMPLES N W H SEED ...` supplies N triples. Each triple
uses the current camera pose and scale. Supply 1 through 8 frames totalling
at most 16,384 pixels. Each dimension is at most 128. A 0×0 frame emits a
frame header with no jobs. Following the frames,
`joined N EVEN ODD TOTAL PIXELS` counts the jobs removed by the two lanes
and the completed pixels. See [pool.txt](fixtures/pool.txt).

One scoped `par` spans every frame in a batch. The two calls share the
scene and request slice. The first processes even tile IDs and the second
processes odd IDs. Each owns a capacity-one queue reused across frames.
Both close admission and drain pending work before returning. The caller
groups borrowed tiles by frame after the join, checks every rectangle,
completion count and visit count, and emits rows in frame order.

The compiler rejects `std::sync::Mutex` and calls through erased interfaces
inside `par`. Consequently each lane admits its own jobs. The batch has
two pending slots in total and no work stealing. Its captured jobs have
concrete closure types. The standalone queue script exercises boxed
`FnOnce`. A new batch starts a new fork. Native width two permits the
runtime to start a sibling. Width one and the interpreter execute the arms
in order. No grant above two can increase this program's concurrency.

## Reproduction

The checks need Python 3.10 or later and `rustc`. Scratch files go under
the checkout's `target/`. The compiler must use its embedded library.

```sh
D=examples/programs/raypool
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$D/check.py" "$engine" --through 13
    nice -n 19 ionice -c 3 python3 -B "$D/check.py" "$engine" --through 6 --mutant
done
nice -n 19 ionice -c 3 python3 -B "$D/check.py" native --through 13 --observe-threads
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$D/main.vva" --engine native \
    --grant input --grant out --grant clock --grant threads=2 < "$D/fixtures/pool.txt"
```

`--through N` runs the cumulative cases through stage N, from vectors (1)
to workers (13). The [Rust oracle](oracle.rs) scans all shapes by ID,
traces recursively and evaluates frames sequentially. Python checks
camera geometry, sphere intervals and tile coverage separately. Finite
floats use 1e-9 absolute or relative tolerance in scene units. IDs,
offsets, colour channels and job counts are exact. Elapsed times are
checked for positive values and reported separately.

`--mutant` runs only the [shadow case](fixtures/shadow.txt) and replaces the
upper bound with infinity in a temporary copy. The first sample must change
from unblocked RGB 204 102 51 to a black sample blocked by object 4.
The second sample must remain blocked by object 8.

`--observe-threads` builds native executables at widths one and two. It
samples the Linux process's task directory while tracing a larger batch and
checks all output against Rust. This extra observation needs a readable
`/proc` and a host that actually launches the sibling. A scheduling fallback
or missed observation can fail this check even when all numerical results
agree.
