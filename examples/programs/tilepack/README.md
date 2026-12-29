# Tile Pack

From the repository root set VALVALIA_COMPILER to the valvalia executable
with its sibling library directory. Each stage checks all earlier stages too.

```sh
python3 -B examples/programs/tilepack/check.py interpreter --through 12
python3 -B examples/programs/tilepack/check.py native --through 12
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

## A late edit

In [the fixture](fixtures/edit.txt), the frames start as AB, CC, AA.
Each letter is a solid tile of value 0, 1 or 2 respectively. The two slots
first hold A and B. C replaces B so A remains free to draw. Changing AA
to BB changes that decision. C must replace A, leaving B resident.
Keeping the original middle upload costs four loads instead of three.

The editor reuses the prefix before the earlier of the first overwrite
and the edited frame, remapping IDs by bytes. This conservative bound can
restart the planner long before the edited frame. It reuses pre-upload
snapshots up to and including the first changed upload frame. Later ones
are rebuilt. An edit that only changes flips leaves all slot histories intact.
Reproduce the deliberately wrong version in an isolated temporary directory
with the same oracle and fixture.

```sh
python3 -B examples/programs/tilepack/mutant.py interpreter
python3 -B examples/programs/tilepack/mutant.py native
```

## Costs

The timing entry reads the same movie after either `full` or `changed`.
It takes an additional `--grant clock`. One monotonic interval starts after
reading pixels and stops after building the complete TP1 string. It includes
dictionary construction, planning and serialization. It excludes compilation,
input, output and oracle work. The Rust comparison uses Instant in the
equivalent interval. Every measured response must match the independent
file, pixel and counter checks before times are printed.

The repeated run ends with a new screen. The scrolling strip advances two
cells each time. The late workload uses the movie after changing its last
screen. Both strategies start from those pixels. The changed path compares
each tile against the preceding frame. Packed counts logical tiles, visits
counts demand IDs inspected by forward queries or use-list entries inspected
by cursors, including expired ones. Constructing the lists takes one insertion
per distinct frame demand in addition to those queries. Loads count writes
and bytes count ASCII without the newline. The final frame needs no future
query. Measurements are short single observations on a shared machine.

## Compiler checks

The six functions in [the passing program](cases/ownership.vva) return 32
in total. [The checker](mistakes.py) changes one line in each. It requires a
specific diagnostic at each site and the same six refusals in Rust, where
a scoped thread supplies the worker handle. A borrowed local cannot escape,
a queued box and a moved row group cannot be used again, shared dictionary
contents cannot be mutated, array lengths must match and a join consumes its
handle. These checks cannot establish that a reply refers to the right
screen or that a valid upload plan is optimal. Those are program checks.
