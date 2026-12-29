# Trace Cost

Read a synthetic CPU trace on stdin. The first line selects a report. Separate
requests with a line containing only `%%`. Each response ends with `%%`.
A parse error replaces the entire report with `error LINE FIELD REASON`.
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
beside its library. Only stdin and stdout are granted. Checks require Python
3 and a Rust compiler with edition 2024 support.

~~~sh
V=$VALVALIA_COMPILER
T=examples/programs/tracecost
"$V" run "$T/main.vva" --no-store --library-dir "${V%/*}/library" \
  --engine native --grant input --grant out < "$T/fixtures/read.trace"
python3 -B "$T/check.py" interpreter --through 12
python3 -B "$T/check.py" native --through 12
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
