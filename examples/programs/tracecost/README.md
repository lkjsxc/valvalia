# Trace Cost

Compare two synthetic CPU profiles by call path. For example, the
[two-run trace](fixtures/diff.trace) moves `parse` from address 10 to 50.
The report still matches `root;parse` by name and shows `5 10 +5`.
The missing path `root;old` shows `9 0 -9`. No host symbols are consulted.

Read the trace on stdin. The first line selects a report. Separate
requests with a line containing only `%%`. Each response ends with `%%`.
A parse error replaces the report with `error LINE FIELD REASON`.
Use LF line endings. A non-UTF-8 input stream gives one `error 0 0 utf8`
without a terminator.
Lines start at 1 after the report selector. Fields start at 1 and count the
verb. Line 0 refers to the selector or an invalid UTF-8 stream.

    read
    run capture
    thread 4 main
    map + 100 110 parse
    sample 4 7 1 104

`read` emits canonical records with thread declarations first, replacing the
sample depth with its zero-based sequence number before the thread ID.
Use ASCII whitespace between fields. Names are 1–64 ASCII letters, digits,
dots, underscores or hyphens. Thread IDs are unique within a run. Declare a
thread before its samples. A sample gives thread ID, positive weight, depth
(1–256), then exactly that many decimal addresses from root to leaf. All
numbers fit unsigned 32 bits. Maximum 65,536 samples per run. A `map` carries
one or more `+ START END NAME` or `- START` edits.

Run from the repository root with `VALVALIA_COMPILER` set to the compiler
beside its library. The serial example grants stdin and stdout. Checks require
Python 3 and a Rust compiler with edition 2024 support. For the native
thread sample use Linux with `/proc` mounted.

~~~sh
V=$VALVALIA_COMPILER
T=examples/programs/tracecost
"$V" run "$T/main.vva" --no-store --library-dir "${V%/*}/library" \
  --engine native --grant input --grant out < "$T/fixtures/diff.trace"
python3 -B "$T/check.py" interpreter --through 13
python3 -B "$T/check.py" native --through 13
~~~

`maps` audits edits. Version 0 is empty. Edits run left to right, using
half-open address ranges and requiring an exact starting address on unload.
An empty or reversed range, overlap or missing unload rejects the entire
publication. This report continues after a rejection, prints the current
version and sorted ranges after every attempt, and probes each sample address.
An unknown address prints as `@` followed by its decimal value.

`frames` emits `frame SEQ VERSION THREAD WEIGHT NAME...`. It resolves samples
in event order with the version stamped at the sample. Unlike `maps`, analysis
reports stop at a rejected publication.

`folded` sums the weights of identical paths. It emits `root;caller;leaf WEIGHT`
in byte order of the whole path. Repeated frames stay in place. Neither `;`
nor `@` can appear in a declared name, so splitting and unknowns are unambiguous.

`hot` starts with `total SAMPLES WEIGHT`. Each `hot NAME SELF INCLUSIVE`
row charges the leaf once and each distinct name once per sample. Rows sort
by decreasing self weight then name. The following `edge CALLER CALLEE COUNT
WEIGHT` rows count every adjacent pair, even multiple occurrences of one
recursive edge. They sort by caller and callee. All weights accumulate in
u64, enough for 65,536 samples of maximum u32 weight and depth 256.

`diff` takes two runs separated by a line containing `---`. Line numbers
restart at each `run`. Every path in either run appears as `PATH BEFORE AFTER
SIGNED_CHANGE`. Missing paths count as zero. Sort order is largest increase
first, then path in byte order. Address moves preserve identity by name.
See [the two-run example](fixtures/diff.trace).

`select THREAD START END` produces folded output using only the indicated
thread ID (or `*` for all) and the half-open sequence interval [START, END).
Sequence numbers include every sample before filtering. Windows may be
empty or extend beyond the run. Reversed bounds are an error.

## Scheduled input

`replay` takes the usual run, thread and map lines. Introduce a group of
1–256 sample lines with `enqueue WORKER COUNT`, where WORKER is 0 or 1.
The batch gets the next ID starting at zero. `drain LEFT RIGHT` processes
at most LEFT and RIGHT FIFO batches on the respective readers. EOF flushes
both. Each `done BATCH WORKER VERSION` reports a completed batch in reader
order within the round. The frame and hot reports follow in sample order.
See [three outstanding versions](fixtures/delayed.trace).

`cancel ID` removes one pending batch and reports `cancel BATCH WORKER VERSION`.
Cancelling an unknown or settled batch fails the request. Cancelled samples
leave gaps in the sequence and do not contribute any weight. `track` adds a
`live` line with the sorted version IDs after each map, enqueue, drain and
cancel, after the automatic flush, and after closing the final map. The owner
keeps one linear claim per batch until a completion or cancellation notice
matches it. Publication retires the previous table. Its payload is freed when
retired and unclaimed. Empty ID slots stay until the request ends.

## Payload accounting

`shared` and `private` add `cost COPIED PEAK RELEASED` to the tracking
report. The shared policy stores a single table per live version. The private
policy makes a full copy on a reader's first batch of a version. It caches
that copy until the version retires and that reader has no pending batch.
The publisher always holds the current original. The private policy drops
the old original at publication.

COPIED counts the bytes in range names copied for readers, once per range,
including duplicates. PEAK is the maximum such payload held across originals
and copies at command boundaries. RELEASED counts logical versions including
empty version zero and the last version at shutdown. These figures exclude
drafts during edits, allocation overhead, spare capacity, slot metadata, trace
data and resolved records. They do not estimate process memory.

## Speed comparison

The short check includes a two-publication sample of the speed workload.
The full comparison uses 32 publications, 256 nonoverlapping ranges and
two 64-sample batches per publication. The 4,096 stacks have depth eight.
They share seven frames within each version and vary at the leaf. Each
strategy checks the complete output against Python and a Rust witness
using scoped threads and `Arc`. Time is a single observation per strategy.
Use an idle host and repeat for stable comparisons.

~~~sh
python3 -B "$T/speed.py" native
python3 -B "$T/speed.py" interpreter
~~~

`timed.vva` adds a monotonic `clock` grant. It measures parsing the schedule,
executing it through the final drain, and closing the map and constructing
the report. It excludes compilation and I/O. Rust times the request in
memory including the report, with optimization enabled. This comparison
includes the cost of creating scoped threads in Rust. The timed valvalia
schedule executes serially. The interpreter may need a long run. The
driver sets a one-hour timeout per strategy.

## Ownership checks

At stage 12 the driver runs a program containing six safe operations, then
changes one operation at a time and checks each refusal. The mistakes use
a name after its map is dropped, retain a slice across vector growth, exit a
cancellation with an outstanding claim, deliver one batch twice, change a
borrowed range name and drain one queue in both arms of a `par`. Rust checks
the same five shared operations using scoped threads for the last pair.
The linear claim is specific to valvalia.

## Joined readers

`parallel` and `reverse` produce the `shared` report with the same two reader
records across rounds. The second dispatches them in reverse order.
A reader owns its pending queue and puts resolved records and release notices
in its own replies. During `par_for_each` both readers can borrow the retained
tables. After the join the owner collects replies by reader ID, settles the
claims and releases unneeded tables. Only the owner performs I/O.

~~~sh
sed '1s/shared/parallel/' "$T/fixtures/rounds.trace" |
  "$V" run "$T/main.vva" --no-store --library-dir "${V%/*}/library" \
    --engine native --grant input --grant out --grant threads=2
~~~

The thread grant sets a maximum. Omitting it permits serial execution.
Stage 13 checks the two calls in freshly emitted valvalia IR and compares
both dispatch orders at widths 1 and 2 to the serial reports. On Linux the
native check also samples the child process's thread count across 32 runs.
Scheduling may hide a short-lived sibling from the sampler.

In [the reuse check](fixtures/wrong.trace) two weights at address 104
resolve to `parse` 7 and `draw` 3. A scratch copy resolves both in the latest
map. The check requires exactly `draw` 10 and the unchanged total from that
copy. Compiler failure or a trap fails the test.

The caller must outlive all reads of a version. Readers cannot independently
release a shared table on this library. A future `Pool` could own the vector
of readers and return ordered replies from `Replay::round`. Map versions and
their claims would still belong to the application.

The program reads a whole stream and builds each report in memory. Scheduled
input also holds decoded commands, queued batches, completed records and
one slot per publication until the request ends. Use synthetic inputs that
fit the engine's heap. The sample limit bounds the weight sums and does not
guarantee space for arbitrary map histories or reports.
