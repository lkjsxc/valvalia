# Defect Scan

Read a roll one line at a time. A `#` is a marked pixel and a dot is clean.
The program reports each connected defect as soon as no later row can
reach it. Memory use depends on the width of the roll.

## Run

From the repository root, export `VALVALIA_COMPILER` as the absolute path
of valvalia with its library alongside. The scanner needs input and output.
A positive thread grant sets the maximum concurrency of joined calls.
Omitting it has the same scheduling effect as granting one.

```sh
V=$VALVALIA_COMPILER
D=examples/programs/defectscan
printf '2 4 1 joined\n##\n##\nend\n' |
    "$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" \
    --engine native --grant input --grant out --grant threads=2
```

The two columns are separate strips. The second horizontal contact still
removes two sides even though the two vertical contacts have already put
the last two pixels in the same group.

```text
row 0 0
row 1 0
group 0 0 4 0 0 2 2 8
end 1 4 8
```

## Stream

Use ASCII, LF after each line and one space between fields. Start each roll
with one header, then send zero or more rows of exactly W pixels each.
Send a separate `end` line even at width one. A new header after `end`
starts with fresh workers, row numbers and totals. EOF between rolls is fine.

```text
W runs
W [RULE [CUTS] [MODE] [trace] [stats]]
```

- W is a decimal width from 1 to 4096. A header can contain up to 80
  bytes before LF. A roll can contain up to 1,000,000,000 rows.
- `runs` selects a simpler reply, such as `runs 0 1-3 4-5` for `.##.#`.
  A blank row gives only the row number after `runs`. The roll ends with `end`.
- RULE is `4` for shared sides (default) or `8` to include corners.
  Corners never shorten an outline.
- CUTS is `-` for one strip (default) or one to three strictly increasing
  internal column numbers separated by commas. A cut at x starts the next
  strip at x. For example, `10 8 2,5,8 shuffle trace stats` has four strips.
- MODE is `serial` (default), `joined`, `reverse` or `shuffle`.
  All modes have the same component and key replies.

All coordinates, strip IDs and local numbers start at zero. Each interval
includes its start and excludes its end.

```text
key Y STRIP LOCAL LEFT RIGHT FIRST_Y FIRST_X
group FIRST_Y FIRST_X AREA TOP LEFT BOTTOM RIGHT PERIMETER
row Y NUMBER_CLOSED
end COUNT TOTAL_AREA TOTAL_PERIMETER
error Y COLUMN REASON
```

With `trace`, each installed run gives a key line in strip and local order.
Its key is the first pixel in row then column order in the prefix seen so
far. A later bridge may change a key. Newly closed groups appear in key
order, then a row line even when none closed. Area counts marked pixels.
The box includes the top and left edges. Perimeter counts exposed unit
sides, including those around holes and on the roll boundary. At `end`,
any remaining groups appear once in key order before the totals for the
whole roll.

The owner publishes each row before parsing the next. The reader can
retain unread bytes from a 4096-byte read. A malformed row or premature
EOF terminates the stream. Published rows stand and remaining live groups
are abandoned without a flush. Reasons are `width`, `byte`, `limit`,
`eof` or `read`. A missing byte is located where it was expected.
Header faults use row zero, with `header` or `cut` for bad fields.
Errors are protocol replies on standard output.

## How a row advances

1. Each [worker](worker.vva) retains the previous runs and finds maximal
   marked intervals in its strip. It keeps the staged runs and sends spans,
   local contacts and both edge labels for each row. An old label is a
   group number. A new one names a run in this strip and row. A spanning
   run supplies both edges through one mutable loan.
2. The owner adds one node per new run to a [forest](forest.vva) containing
   one node per old group. Each length n starts with area n and perimeter
   2n+2. Union by size chooses a storage location. The earlier key chooses
   the public name even when its original strip has become empty.
3. Resolve all vertical contacts first. Each overlap removes twice its
   length. Across each [cut](boundary.vva), two new edge pixels remove two
   sides. Under rule 8 check both possible diagonals from the previous row
   across the cut. Each pair is charged once, including redundant unions.
4. Walk new runs in logical strip order and number each surviving root
   once. Every other root closes because a future row can reach the past
   only through the current row. Discard the old forest after resolution.
5. Send one mapping per run. [Check](delivery.vva) the envelope and each
   assignment against the row, strip, local number and target group.
   Reject stale, missing or repeated entries across the whole set before
   filling any inbox. Only after installation can a strip reuse a number.

### Joined calls

The [two passes](round.vva) use `std::slice::par_for_each` over the same
vector. The input row is shared read-only. Each callback owns access to
one worker slot for the duration of its call. All I/O stays with the owner.
The first join leaves a typed batch in every slot, including idle strips.
The owner moves those batches out, records delivery order and resolves
contacts. The second join leaves [receipts](receipt.vva) in the slots.
The owner takes them and checks the row, strip, installed numbers, lengths
and edge labels before publishing. State belongs to the slot across calls.

`joined` visits slots in logical order at collection. `reverse` reverses
the physical vector and the reply order. `shuffle` reverses the vector,
rotates the collection start each row, swaps reply destinations in the
delivery sequence and reverses alternate assignment lists. A stored
closure captures the width in strips for the rotation. Logical order
still controls cuts, compact numbering and trace lines.

With `trace` or `stats` in joined modes, [inspect](inspect.vva) walks
columns to check the gathered contacts independently of the interval
sweep. [Conservation checks](conservation.vva) follow each old key to a
single successor or closure, verify the earliest surviving keys and
compare combined area and perimeter against pixel increments. These
checks need only the current marks, old keys and two rows of column IDs.

A future phase collector could replace the manual slots and ordered
gather. A pool could keep worker state, associate replies with a request
and enforce shutdown. This version uses the available slice library.
Neither abstraction would decide which run a mapping names, whether a
row is complete, how to join across cuts or when to close a group. Each
roll owns all its messages. None can survive into a new roll.

## Storage and counters

`stats` inserts three lines before the final groups and totals. On an
input error it gives only the balance line before the error.

```text
cost TESTS CONTACTS IN_BYTES OUT_BYTES MAX_ROW_BYTES MAX_LIVE
peaks RUNS LINKS SUMMARY_SLOTS
balance CREATED MERGES EMITTED ABANDONED
```

- Tests count candidate run pairs in each strip sweep and one horizontal
  pair per cut plus both diagonal pairs under rule 8. Contacts count the
  pairs that touch. MAX_LIVE counts groups after compaction.
- [Logical traffic](account.vva) uses eight bytes per field. Incoming
  batches use nine fields, two per run and three per local contact.
  Joined modes add a five-field receipt per strip. Outgoing replies use
  three fields and four per assignment. MAX_ROW_BYTES is the greatest
  sum of both directions on a row. These counts exclude spare capacity,
  allocator overhead and physical copying within the shared address space.
- For width W there are at most W runs per row and W previous groups.
  Peaks count the two rows of runs (at most 2W), forest parent links (2W)
  and forest plus result summary slots (4W). A new run looks at most one
  column beyond either end for corners. Since runs are disjoint, the
  total lengths of these windows are at most 3W and each local contact
  occupies at least one column of a window. Messages, audit data and the
  reply buffer are all bounded by width. Counters use 64-bit words.
  At most 4,096,000,000,000 pixels contribute up to four sides each.
  Even charging 16 incoming and outgoing words per column per row plus
  17 fixed words per strip over the whole roll fits in a word.
- CREATED counts strip runs and MERGES counts successful unions. Their
  difference equals emitted, live and abandoned groups together, checked
  at every row and at shutdown. No live group remains at either exit.

## Reproduce the checks

Use Python 3.10 or newer, rustc on PATH and Linux procfs for the native
thread sample. Run from the repository root with the compiler exported.
The driver uses fresh valvalia IR and builds scratch binaries under
`target/`. The full interpreter pass can take several minutes.

```sh
D=examples/programs/defectscan
for engine in interpreter native; do
    python3 -B "$D/check.py" "$engine" --through 13
done
mkdir -p target
rustc --edition=2021 -O "$D/reference.rs" -o target/defect-runs
printf '5 runs\n.##.#\nend\n' | target/defect-runs
rustc --edition=2021 -O "$D/scoped.rs" -o target/defect-scoped
target/defect-scoped < "$D/fixtures/square.in"
```

The Rust comparisons accept valid rolls. The second uses scoped threads
to label strips and columns to find neighbours. Give it a rule, cuts and
optional `trace`. Pass `--serial` for the timing path. Only reference
tests keep a whole roll. The [Python pixel walk](oracle.py) counts
exposed sides directly. It uses each component's final occupied row to
predict closure and walks each prefix again for the installed keys.

[The exhaustive check](cross_check.py) covers all 512 three-by-three masks
under both rules and four layouts, plus eight wider rolls. It also checks
a [two-column square](fixtures/square.in) against a scratch version that
only subtracts the horizontal sides on a successful union. The correct
group and end lines both give perimeter 8. The changed version must run
successfully and give 10 in both places with every other byte unchanged.

[Joined tests](thread_check.py) compare every trace and reply to serial
output and the pixel walk at grants 1, 2 and 4. One scratch keeps key
(0,7) through local numbers 0, 1, 2, 3, 1 and 0, then crosses three cuts.
The tests also cover idle strips, delayed assignments, corrupted contact
batches, an old receipt, a perimeter error and normal and abnormal exits.
A [native pipe test](pipe_test.py) waits for every reply before sending
the next row. The counter boundary fixture starts at the final permitted
row. It does not process a billion lines.

The emitted IR must contain a paired call in each of two distinct
specializations of `std::slice::visit_chunks`. On Linux the native test
samples the task directory and the Threads field of process status on
96 rolls of 1,024 columns, each with 16 striped rows and a bridge. Both
counters peaked at 1, 2 and 4 in the final run on devmain. Earlier samples
occasionally reached 3 at grant 2 and 5 at grant 4. These snapshots include
the main thread, can span worker turnover and give no exact measure of
how many callbacks were executing concurrently.

## Measurements

[The workloads](speed.py) have 64 columns and 96 rows under rule 4.
They use a solid roll, a checkerboard and single-column scratches four
columns apart with solid bridges in rows 28, 62 and 94. The two layouts
are one full-width worker and four serial workers cut at columns 16, 32
and 48. A separate stats run checks every counter with [Python](metrics.py).
Use `check.py ENGINE --through 11` to repeat.

The timer covers a process from launch through output capture. The native
and Rust images are already built. The interpreter loads fresh checked IR.
These are single runs on a shared machine. The checkerboard closes 32
groups per row. The [small reproduction](fixtures/reduced.vva) emits just
the 3,072 group lines with a separate format and write per line. The program
now builds one reply per row in a reusable buffer, skips sorting groups
already in key order and excludes corners from the four-neighbour sweep.

The final stage 13 run on devmain with compiler af337a960 and Rust 1.97.0
gave these wall times in milliseconds. Rust used the serial strip path next to the native
run. The ratio is interpreter time divided by native time.

| Pattern | Strips | Interpreter | Native | Rust | Ratio |
|---|---:|---:|---:|---:|---:|
| solid | 1 | 1673.271 | 0.577 | 0.941 | 2899.9 |
| solid | 4 | 2964.068 | 0.640 | 0.723 | 4631.4 |
| checker | 1 | 12552.192 | 1.380 | 1.247 | 9095.8 |
| checker | 4 | 13424.946 | 1.479 | 1.257 | 9077.0 |
| scratches | 1 | 3814.916 | 0.856 | 0.801 | 4456.7 |
| scratches | 4 | 4496.766 | 1.979 | 1.090 | 2272.2 |

Before those changes the full-width checkerboard took 20,734.514 ms in
the interpreter and 3.720 ms natively. The four-strip checkerboard took
21,249.776 ms and 3.599 ms. The reduced output loop alone took 10,883.241 ms
and 2.231 ms. Treat the ratios as observations on this machine.

## Ownership controls

[Six edits](mistakes.py) alter passing fixtures that return 6. Both engines
must reject the altered source at the checked site, before producing output.
The Rust comparison uses scoped threads for the paired call and ordinary
non-Copy values in place of linear tokens.

| Mistake | valvalia | Rust |
|---|---|---|
| Give both edge loans the same run | E_BORROW | E0499 |
| Grow the vector under an edge loan | E_BORROW | E0499 |
| Emit a group again after consuming it | E_MOVE | E0382 |
| Leave a live summary on the error exit | E_OBLIGATION | Drop allowed |
| Install a moved mapping a second time | E_MOVE | E0382 |
| Lend the same strip to both workers | E_BORROW | E0499 |

The compiler accepts two optional mutable loans as a tuple from
`split_at_mut`. It refused a returned array of these loans and consecutive
back then front yields from a custom mutable iterator. It also refused
moving a pair of linear tokens whole on one branch and by fields on the
other. Both branches in [the merge](ownership.vva) now transfer the fields.

Each pending summary is linear between rows. A merge consumes two tokens
and returns one. The forest uses ordinary optional records for indexing
and verifies that it drains every slot. The checker refused a loan from a
linear vector by index and refused the vector as a field of a sealed
struct. Pushing and popping a local vector and returning it in a tuple
with a [linear session](session.vva) worked. The session moves by value
because a loan of its payload through the helper returning writable edges
was refused. A separate [shutdown check](fixtures/shutdown.vva) removes
the abort of a newly started scan with zero rows. That omission must give
`E_OBLIGATION` even though there is no outstanding summary.
