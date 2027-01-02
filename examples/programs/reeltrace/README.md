# Reel Trace

Reel Trace follows a faulty stretch of labels through cuts, rewinds,
splices, packing and scrap. Each log describes one in-memory shop.
The [reversed fixture](fixtures/reversed.txt) cuts eight labels at 3
and packs the rewound right half in box B. Its labels are 7, 6, 5, 4, 3.
The query `?find A 4 6` returns `box:B@2-4=A@4-6-` and a box total of 2.
The inverse `?back box B 2 4` identifies the same two labels.

## Run and check

Run from the repository root with `VALVALIA_COMPILER` pointing at the selected
binary next to its `library` directory.

```sh
p=examples/programs/reeltrace
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out --grant threads=1 < "$p/fixtures/reversed.txt"
mkdir -p target/reeltrace
rustc --edition 2024 -O "$p/witness.rs" -o target/reeltrace/witness
python3 -B "$p/check.py" rust --through 13
for engine in interpreter native; do
    for grant in 1 2 4; do
        python3 -B "$p/check.py" "$engine" --through 13 --threads "$grant"
    done
done
```

The checker takes a cumulative stage from 1 to 13. Stages 1–12 only
need input and output. The last stage also selects a thread grant.
Python 3.10+ expands small rolls into individual labels, preserving the
direction even for singletons. It tries all nine single operations on
masters A of length two and B of length one, with fixed fresh names,
then repeats each with a rejected change before all nonempty subranges.
It uses hand-computed answers for trillion-label rolls. The [Rust
comparison](witness.rs) follows edges backwards through a history of
rolls and runs scoped workers for paired rounds. The valvalia program
stores only intervals, with one sorted source index and one vector of
offsets per destination. Inserting into a vector can shift later entries.

## Log format

Each log ends with a line containing a period. An optional leading line
containing a plus sign selects owned lines. The default borrows lines.
Separate words by spaces. `new NAME LENGTH` starts a master.
`?master NAME` asks for its original length. Each reply starts with the
one-based input record number. A successful change reports its revision.
Names are one to sixteen ASCII letters, digits or underscores. Numbers use
decimal digits through 10^12 inclusive. Destination coordinates and cut
points can reach 128 × 10^12. Lengths are positive. Limit a log to
256 changes, 2,048 queries and 128 runs. A request fits in a million bytes of
printable ASCII and LF. Exceeding either record limit stops that log
at the first excess record. Input and output byte limits apply across
all logs in one invocation. Oversize output is replaced by `error output`
above four million bytes. A 64-bit position holds the sum of all possible
master lengths. Every created master retains at least one of the 128 runs,
even when all its material has been packed or scrapped.

`cut INPUT AT LEFT RIGHT` consumes a live roll. Its two output names must be new.
`?ends NAME` prints length and the master and zero-based position of each end.
Use `rewind INPUT NEW` to reverse a roll, including each run.
`splice LEFT RIGHT NEW` joins distinct rolls. `?runs ROLL` counts merged runs.

`pack ROLL BOX` appends to a box. `scrap ROLL REASON` records waste by
one-based record number. `?account` totals all three categories and
`?size KIND ID` selects a roll, box or scrap record.

`?back KIND ID START END` traces a nonempty half-open interval. A piece
such as `box:Q@1-3=A@4-6-` puts A's labels 5 and 4 in positions 1 and 2.
Bounds increase on both sides. The final sign gives direction.

`?find MASTER START END` lists hits in increasing master order. The tail
totals stock and scrap, then affected boxes in order of first hit.

For each valvalia engine run `python3 -B "$p/mutant.py" "$engine" right`
and again with `wrong`. The second check edits a scratch copy and requires
the exact wrong interval on the forward query with all other bytes unchanged.

`?audit` checks both indexes against a full scan, each master partition
and inverse lookups. It reports the run and label counts. Normal queries
seek into the sorted source intervals or a destination's offsets.

Between `begin` and `commit` submit changes only. The first failure
discards the group, later lines are skipped until commit and rollback
identifies the failed record and unchanged revision. An uncommitted draft
dies at the end of its log.

`?open SLOT WIDTH find MASTER START END` or
`?open SLOT WIDTH back KIND ID START END` returns the first 1–32 runs.
The reply shows `SLOT/OPEN_LINE@REVISION:FROM->NEXT`. Use
`?next SLOT OPEN_LINE NEXT` or `?cancel SLOT OPEN_LINE NEXT` exactly once.
Coordinates follow the query's direction of lookup and increase even for
reversed runs. `end` closes the slot. Slots 0 and 1 can share one saved
revision while the working copy changes. A second distinct saved revision
is refused until the last pin goes away. `?pins` lists retained counts.

## Reader rounds

Use `?round paired normal serve` to advance both slots by at most one page
each. Replace `paired` with `serial` for the control. Replace `normal` with
`reverse` to check slot 1 first after the join. Both orders publish slot 0
then slot 1, followed by remaining pins. Each round receives a fresh number,
including rejected attempts. Idle slots return an explicit acknowledgement.

To exercise failures, replace `serve` with `hold` to save the second reply
without advancing either slot. Use `late` in a later round to submit the
saved reply. The actions `request`, `slot`, `reader`, `revision`, `position`,
`advance`, `direction` and `omit` each change one part of the second reply.
The owner checks the tags, expected cursor, width, continuity, advances,
and every hit against the index. Both proposals must pass before either
cursor changes. Workers have no I/O.

The [paired call](rounds.vva) uses `std::task::update` over the owner.
Two owned [requests](message.vva) read the same saved inventory. Reader
identity, revision and progress stay with the slot even if it runs on a
different thread next time. A commit can replace the working inventory
immediately. The last reader finishing or cancelling releases the saved
copy after rendering. A delayed reply holds coordinates only. In
[rounds](fixtures/rounds.txt) both slots pin revision 5 through the
commit and rejections, then the second accepted round releases it.
In [reuse](fixtures/reuse.txt) cancellation already releases revision 6
before a new reader opens on the same slot.

Inspect paired calls in valvalia IR and sample Linux tasks as follows.

```sh
"$VALVALIA_COMPILER" ir "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" -o target/reeltrace/main.vvair
grep -nE '^@[^ ]+ par$' target/reeltrace/main.vvair
for grant in 1 2 4; do
    python3 -B "$p/sample.py" "$grant"
done
```

The sampler checks all replies from 256 repetitions. It enumerates
`/proc` task entries in the native child of the compiler. Observations
can span thread starts and exits and can miss short lifetimes. The two
slots are independent of the grant and the observed task count.

### Other scheduling designs

The following are design notes. The tested library has no phase, pool
or stream API.

* A phase would group sends in producer input order, keeping each
  producer's send order. Tag each page with request, slot and position.
  Gather complete pairs by request before publishing in slot order.
* A pool would check its identity and version on acceptance. A rejected
  reply can still leave worker writes in place. Keep accepted cursors
  at the owner, send a copy on every request and let workers retain
  only disposable scratch space and attempt counts. A single shutdown
  returns those two worker states in original slot order. The program
  still checks the reader, revision, query, boundaries, hits and pins.
* A stream would deliver one step in slot order. Buffer the step for
  joint validation. An idle producer sends `Some(empty batch)`, keeping
  its slot available for later work. `None` retires it for the stream,
  so a later use of a retired slot needs a new stream.

## Cost comparison

`?compare MASTER START END WIDTH` reports runs examined by a scan, matching
runs read after a binary search, bytes retained by two copies or one shared
copy, and pages delivered to two readers. The counters omit binary-search
key comparisons. Bytes measure the same packed payload on all three paths,
excluding the working inventory, capacities, vector headers, manifest,
reader state, temporaries and allocator overhead. Each numeric column takes
eight bytes. Kind and direction take one. Each master costs 16 bytes. A bin
costs 25, plus 8 for a scrap reason. Consumed names still cost a bin. A run
and its two index entries cost 82.

```sh
rustc --edition 2024 -O "$p/bench.rs" -o target/reeltrace/bench
for engine in interpreter native rust; do
    python3 -B "$p/speed.py" "$engine"
done
```

The separate [benchmark](bench.vva) takes only `--grant out --grant clock`.
It splits one 32-label roll into singletons and also constructs 32 uncut
trillion-label rolls. Each version probes 64 intervals then opens two
readers four times, with a page width of four. Construction of the working
inventory, compilation, formatting, output and the initial scan comparisons
fall outside the elapsed nanoseconds. Retention includes copying and
releasing snapshots. [Rust](bench.rs) builds the same tables directly.
Python checks every count and the fold of the ordered answers before
printing a single timing sample per variant. Small intervals are sensitive
to scheduling and timer overhead.

For larger stress inputs append `--pressure` to the check command. These
separate cases reach the record and material bounds and show that at the
run limit one may still cut on a seam. Use the default checks for cumulative
stages. The harness saves requests, expected answers and observed output in
`target/reeltrace/`. Run engines one at a time.

## Compiler and runtime boundaries

Run `python3 -B "$p/probes.py" "$engine"` separately for interpreter,
native and Rust (`rust`). This generates six mistakes and six working
controls under target. To check one example append its name and
`good` or `bad`. Each passing twin must execute and return its own
answer. Each mistake must receive its designated diagnostic.

| Case | Compiler responsibility |
| --- | --- |
| seal | Restrict construction to destination methods. Rust uses a private representation. |
| escape | Keep manifest storage alive while the box view is used. |
| inventory | Keep a saved inventory alive through the last borrowed run use. |
| splice | Consume each owned roll once. |
| page | Transfer an owned page to one consumer. |
| join | Consume the worker answer exactly once on a normal return. |

Names live in a manifest owned for the whole log. The parser accepts
owned and borrowed lines through a named `T: AsRef<str>` item bound.
The temporary token vectors die before the saved names are used. A
sealed destination stores an integer name ID. The sheet keeps the
borrowed names and maps them back to the same source text. A generic
`Iterator<Item = &'a Run>` helper in [run.vva](run.vva) can advance
while an earlier returned view remains live.

The compiler can reject reuse of a moved value. The shop must check
consumed names in text, distinct live inputs, nonempty intervals, matching
cursor IDs and positions, coverage and the last reader of a revision.
