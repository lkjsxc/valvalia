# Seam Cut

Shrink a grayscale picture by removing connected, low-contrast paths.
A mask keeps every marked pixel. A resize produces a plain PGM whose
comments hold the removal log. Keep the original output for undo because
photo editors can discard comments.

## Try it

Run from the repository root with `VALVALIA_COMPILER` set to the absolute
path of the compiler and its library in the adjacent `library` directory.
The shell opens files. The program needs only standard input and output.

```sh
set -eu
V=$VALVALIA_COMPILER
D=examples/programs/seamcut
mkdir -p target
"$V" build "$D/main.vva" --no-store --library-dir "${V%/*}/library" \
  --grant input --grant out -o target/seamcut
{ echo 'resize 2+'; cat "$D/fixtures/subject.pgm" "$D/fixtures/mask.pgm"; } |
  target/seamcut >target/narrow.pgm
{ echo 'resume 3'; cat target/narrow.pgm; } | target/seamcut >target/restored.pgm
{ echo copy; cat target/restored.pgm; } | target/seamcut >target/samples.pgm
{ echo copy; cat "$D/fixtures/subject.pgm"; } | target/seamcut | cmp - target/samples.pgm
{ echo cost; cat "$D/fixtures/cross.pgm"; } | target/seamcut
```

The 5 by 4 picture becomes 2 by 4. The two protected samples, 255 and
240, retain their original coordinates (2,1) and (2,2). The last command
prints the contrast grid for the three-column example.

```text
0 1 1
3 1 1
4 2 1
```

## Requests

The first line is a command. Its payload follows the newline. For several
independent requests separate them with one NUL byte. Responses use the
same delimiter. Each request is validated before its answer is written.
Input errors are ordinary text replies `error KIND POSITION` with normal
process status. Stream failures can trap. Use a separate output file.

Plain PGM input starts with P2, two positive dimensions, 255 and exactly
one unsigned decimal sample in 0 through 255 per pixel in row order.
Space, ASCII bytes 9 through 13 and comments from # to CR or LF separate
tokens. Output uses one sample per line. Append `+` to the end of a
picture command to read a second PGM as a mask. Use 0 for free and 255 for
protected. For example, `resize 4 h3 2+` requests width 4, then height 3,
then width 2 with the supplied mask. Targets cannot enlarge an image.

| Command | Answer |
| --- | --- |
| `copy` | Canonical PGM without comments |
| `cost` | Current grid of contrast values, including protected pixels |
| `path` | Total and zero-based columns, or `impossible` |
| `cut` | Single vertical cut, PGM and one comment per survivor giving original x, y, mask and new contrast. If blocked, `impossible` followed by the unchanged picture |
| `twice` | The same inspection after two transposes |
| `resize PLAN` | PGM with journal, including the completed prefix when blocked |
| `resume N [PLAN]` | Read a journaled PGM, reverse N cuts, then optionally cut again |
| `audit full PLAN`, `audit local PLAN` | Costs after each cut, work totals and journal |
| `audit strips PLAN` | Include messages counted and every accumulated cost and predecessor |
| `measure full PLAN`, `measure local PLAN` | Serial strips with work totals and journal, without intermediate grids |

Input diagnostics count bytes from zero after the command. A missing
number points to EOF, a bad digit or overflow to the offending byte and a
range error to the first byte of the token. Other positions are the
zero-based target index, mask sample index, restored pixel index or
one-based journal line. A command or shape error uses zero.

## Paths and records

At each pixel sum the absolute left-right and above-below differences in
wide integers, clamping at borders. Charge the top row too. On each later
row choose the cheapest reachable predecessor within one column, breaking
ties leftward. Choose the leftmost cheapest bottom endpoint. For horizontal
paths read left to right with ties upward. Pixel records travel with their
original coordinates through every transpose. A cut erases one pixel in
each oriented row. Local updating revisits exactly the surviving columns
on either side of each gap. Adjacent gaps differ by at most one, so no
other pixel can gain a different vertical neighbor. An axis change rebuilds
all costs.

The journal starts immediately after the final PGM sample. Each record
below occupies a separate comment line. Coordinates are zero based.

```text
# seamcut 1 ORIGINAL_WIDTH ORIGINAL_HEIGHT CUT_COUNT STATUS
# cut WIDTH HEIGHT COST LENGTH AXIS
# drop COLUMN ORIGINAL_X ORIGINAL_Y VALUE
# keep ORIGINAL_X ORIGINAL_Y MASK
```

Status is `ok` or `impossible`. Each cut has LENGTH drops, one per oriented
row. For axis H, WIDTH is the old height and HEIGHT the old width. Axis V
uses ordinary dimensions. LENGTH equals HEIGHT. A drop always has mask 0.
All cuts precede the keep records, one per final sample in ordinary row
order. Undo checks dimensions, counts, sums within 0 through 510 times
LENGTH, adjacency, bounds, sample and mask ranges, and exact original
coordinate order after reverse insertion. It cannot authenticate samples
or establish optimality. A structurally valid history with an altered,
in-range cost can pass.

## Strip protocol

Four slots divide the width, distributing extra columns from the left.
Each nonempty strip sends a tagged pair after each row, including the
last. Unreachable costs use the maximum usize. A single-column strip
sends its value twice. The owner accepts exactly one pair per active
strip, then forwards the immediately adjacent edges for the next row.
`edges` replays one such acceptance step. Supply decimal words
`WIDTH CUT ROW COUNT` followed by COUNT batches of
`CUT ROW STRIP FIRST_COLUMN FIRST_COST LAST_COLUMN LAST_COST`.
The replay checks tags, uniqueness, coverage and column geometry. It
does not recompute the supplied costs.

The table uses a dash for unreachable, a bare total for the first row,
and `total/predecessor` thereafter. The edges line reports values sent
and forwarded, strip rows held at the final join and messages still
pending. A grid heading gives axis, current dimensions in that orientation
and number of recomputed cells. The work line counts complete contrast
evaluations including initial scans, path cells including blocked ones,
and boundary values sent to the owner.

## Limits and checks

Each side is at most 4096 and area at most 262144 pixels. The product is
checked by division before allocation. Path totals cannot exceed 2088960.
Input including comments and batched requests is held in memory. Storage
for picture, path tables and recovery is linear in original area. Verbose
audit output can grow with area times cut count. Use ordinary resize for
large histories. Host memory, stack and compiler limits still apply.

```sh
rustc -O --edition=2021 "$D/model.rs" -o target/seam-model
{ echo path; cat "$D/fixtures/cross.pgm"; } | target/seam-model
python3 -B "$D/check.py" interpreter --through 12
python3 -B "$D/check.py" native --through 12
```

The comparison reads identical packets in Rust. It uses fresh output rows
and a whole grid. Python enumerates allowed paths for images up to 5 by 5,
then retains complete reversed prefixes per endpoint for larger ones. It
checks every survivor, dropped pixel and sample byte, enumerates horizontal
paths directly, and compares neighbor identities. The mutation check runs
a scratch copy missing the predecessor at column 0 across the first strip
boundary. The correct crossing path costs 2 and visits columns 0, 1, 2.
The changed path costs 3 and visits 1, 1, 2. The sample bytes are identical.

Timing covers one fresh process per case, input and complete output,
using freshly emitted IR in the interpreter, a prebuilt native executable
and a Rust executable compiled with optimization. Interpretation includes
IR loading and checking. Each of the three 32 by 24 scenes loses eight
columns with both cost policies. Timings have no pass threshold.

Stage 12 checks six rejections with executable twins. Returning a row
from a dropped image, compacting with a live row, double-lending a pixel,
reading a moved log and sharing a writable cost row also have Rust
comparisons. The last uses scoped Rust threads in place of a valvalia
paired call. Giving a worker the output capability is specific to valvalia.
