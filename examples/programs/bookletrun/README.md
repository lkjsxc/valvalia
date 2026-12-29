# Booklet Run

Plan and check the two passes of a manual duplex print job. This program
only reads a batch from stdin and writes plain text to stdout. No printer
is contacted.

From the repository root, set `VALVALIA_COMPILER` to a compiler with a
sibling `library` directory.

```sh
D=examples/programs/bookletrun
V="$VALVALIA_COMPILER"
"$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" --engine native \
    --grant input --grant out < "$D/fixtures/duplex.in"
python3 -B "$D/check.py" interpreter --through 13
python3 -B "$D/check.py" native --through 13
mkdir -p target
rustc --edition=2021 -O "$D/reference.rs" -o target/booklet-reference
target/booklet-reference < "$D/fixtures/duplex.in"
```

## Job lines

One UTF-8 line per independent job. Separate words with whitespace.

```text
MODE JOB PAGES COPIES SECTION TRAY
```

Numbers are positive decimal with maxima 1000000000, 1024, 8, 64 and 128
respectively. SECTION and TRAY count physical sheets. The ceiling of
PAGES/4 times COPIES must fit in 512 sheets. This bounds the padded page
count at 2048. Numbers and keys start at one, except zero is a blank page.
The batch limit is 1 MiB and 2048 lines. A byte or UTF-8 failure rejects
the batch. A line limit stops after the first 2048. An input error names
the one-based line and word, then a reason. No partial job is printed
for a malformed line.

* `sections` shows each section's copy, section number, first page, page
  count, sheets and blanks. The key lines associate a zero-based storage
  index with the copy, section and depth from the outside.
* `proof` prints each key followed by front left and right, back left and
  right. `inspect` takes those four numbers per key after the six header
  fields in key order. Both report the pages after folding including blanks.
* `plan` assumes every feed succeeds. A job header repeats the parameters
  and gives the key count. Each `ok` line gives the sheet serial, three key
  fields, F or B, then the left and right page. Follow these lines in order.
  The last front on a tray is the first back. Keep each pair in its
  printed orientation. A new front batch starts after the last back.
* `replay` takes zero or more acknowledgements after the header, each
  `ok JOB SERIAL SIDE`. Use F or B for SIDE. Both numbers must be
  between 1 and 1000000000. The limit is 4096 events including cancel.
  Replay always starts at the beginning. A refused record gives its
  one-based event index and reason. Only an acknowledgement for the
  expected job, serial and side advances the run. A `next` line has the
  same fields as `ok` and describes an uncharged proposal. Append another
  record to the line and run again to continue.

For example the second job in [duplex.in](fixtures/duplex.in) uses one
tray. Feeding the backs in the order of the fronts would print page 4
after page 1. [duplex.out](fixtures/duplex.out) shows both capacities.
The check makes that one change in a scratch copy and requires the exact
wrong reading order. Python builds the pages by turning blank leaves and
tracks physical serials on a separate stack. The Rust comparison uses
scoped threads for independent sections and its own physical stack.
It checks job headers and clean plans. It accepts a replay header
alone for the parser comparison. Python checks the replay event protocol.

## Jams and retry order

Use `jam JOB SERIAL SIDE` in place of an `ok` record. The serial is
spoiled, including a good front if the back jammed. Finish the chosen
tray without adding work, skipping the backs of front jams. On the
next tray start again at the lowest unfinished key, including a fresh
front with a new serial for every retry. Three attempts at a key are
allowed. If the third fails, finish the tray and stop. The
`unfinished` lines list keys and their attempt counts.

```text
replay 6 8 1 2 2 ok 6 1 F ok 6 2 F jam 6 2 B ok 6 1 B
```

The next front is serial 3 for depth 2. Repeating the back acknowledgement
for serial 2 cannot complete that sheet.

## Stopping and counting

End a replay line with `cancel` to spoil all sheets currently waiting for
backs and list unfinished keys. Cancellation after a terminal result has
no further effect. With no cancel a short log pauses the job. The
`paper` line reports fed, pending, complete and spoiled, in that order.
Fed always equals the sum of the remaining columns. A completed job checks
each key has a distinct filed serial and reads all copies. Completed sheets
survive cancellation.

## Linear tickets

A front proposal has no ticket. On the recorded outcome the owner issues
a ticket with the serial, destination and front pair. Every successful
front pushes the ticket and destination together. Filing a ticket
recovers the actual front. Spoiling and pausing extract separate records.
Even a stopped loop drains the linear stack. The local vector needs an
observed empty pop before a normal return.

The [tuple pop](probes/pop.vva) returns 7 on the tested compiler. The
[holder](probes/holder.vva) and [mixed branch](probes/branch.vva) probes
both report E_OBLIGATION. Their passing twins move the ticket to a local
and put extraction inside a second consuming method. Ownership alone
cannot prove which serial went on top, whether a reply belongs to that
serial or how the pages will read.

For shorter local checks use `--suite core` for the job, folding,
two-pass, wrong version and replay fixtures, then `--suite one` and
`--suite two` for 512 clean plans per copy count. Omitting the option
runs the combined cases. Each suite compares the complete output.

## Worker assignment

Prefix a job with `serial N` to use one to four persistent worker slots,
for example `serial 3 plan 9 17 2 2 4`. The default is one. Assign
successive sections to slots cyclically across copies. Each worker keeps
its own sheets, attempt counters, outstanding fronts and completed
serials. An owner round sends typed orders or outcomes to each worker.
A preparation reply has no effect on paper counts. The owner merges
batches in feed order and closes every slot when the job stops.

If the two-copy suite takes too long in one process, split it into
`--suite two-odd` and `--suite two-even` by page count. Separate suites
change case order and start fresh processes. Jobs carry no state across
input lines.

## Delivery rehearsal

Insert `inject NAME` before the job mode, after any worker prefix. The
owner checks a damaged copy, reports a refusal, then accepts the original
complete delivery under the same request. This changes no feed or charge.
The names `missing`, `duplicate`, `job`, `key`, `side`, `request`, `worker`
and `position` each change the first back delivery. `stale` waits for a
spoiled back and uses its actual pair and old serial when the same key
returns. A job with no such retry cannot exercise that fault.

The owner checks every batch identity and source, then associates each
reply with an outstanding position and checks the job, key, serial and
side there. Only a complete unique set can feed the stack. At each tray
boundary the accepted event counts are compared with the ticket ledger.

## Comparing recovery policies

The benchmark reads `retain` or `rebuild` and a complete replay line.
It grants a clock only to the timing entry. The Rust timing twin takes
the same generated input and assumes complete four-page sheets, successful
fronts and no discarded acknowledgements. To run a single size use one of

```sh
python3 -B "$D/check.py" interpreter --through 11 --suite speed-small
python3 -B "$D/check.py" native --through 11 --suite speed-large
"$V" run "$D/probes/rebuild.vva" --engine native --no-store \
    --library-dir "${V%/*}/library" --grant out --grant clock
```

The valvalia interval includes planning, log replay, ticket settlement,
building the trace and folding. It excludes parsing the input, compiling
and writing stdout. The Rust timing twin reconstructs the same physical
paper trace with a local stack. It splits the words before timing
and converts the serials as it reads them inside the interval. It has
no linear tickets or worker protocol.
The separate Rust planner uses scoped threads. No timings establish
parallel speedup. A single run on a shared host can vary.

Three copies of 256 pages, eight sheets per section and a tray of 4 or 64
use a single serial slot. Clean logs succeed throughout. In the other logs
the first back of every fifth key jams. Both variants preserve physical
paper and retry history. Rebuilding replaces every worker's imposed pairs
after each jam. Retaining keeps that work. The checker compares every feed,
all three copies and all five counters before accepting the timings.
Each timing row gives nanoseconds, then pairs computed, sheets fed,
spoiled sheets, passes and logical message bytes.

Each direction has a 24-byte header per worker and round. Preparation uses
58 bytes per order, replies 65 bytes per pair, and printed outcomes 59
bytes per record. These are field sizes at eight bytes per number and
one per flag or tag. The program never serializes them. Allocator
overhead and layout padding are excluded.

### One set of observations

One sample per cell including the worker shutdown audit. Shared x86-64
Linux, Rust 1.97.0 with `-O` and valvalia 8b827a09f. These are elapsed
nanoseconds. Small means 4 sheets
and large means 64. See [the timing harness](speed.py) for the complete
logs and work counters.

| Tray | Log | Policy | Pairs | Fed | Spoiled | Passes | Bytes | Rust ns | Native ns | Interpreter ns | I/N |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| small | clean | retain | 384 | 192 | 0 | 96 | 79104 | 63008 | 502502 | 2113647078 | 4206.2 |
| small | clean | rebuild | 384 | 192 | 0 | 96 | 79104 | 59201 | 603331 | 1748033686 | 2897.3 |
| small | fifth | retain | 384 | 230 | 38 | 116 | 94856 | 61775 | 459652 | 2765513229 | 6016.5 |
| small | fifth | rebuild | 14976 | 230 | 38 | 116 | 94856 | 80602 | 631574 | 3557584706 | 5632.9 |
| large | clean | retain | 384 | 192 | 0 | 6 | 70464 | 53210 | 366537 | 1804747132 | 4923.8 |
| large | clean | rebuild | 384 | 192 | 0 | 6 | 70464 | 44163 | 304821 | 1492416263 | 4896.0 |
| large | fifth | retain | 384 | 230 | 38 | 10 | 84680 | 50415 | 361197 | 1941676497 | 5375.7 |
| large | fifth | rebuild | 14976 | 230 | 38 | 10 | 84680 | 74280 | 523371 | 3448529781 | 6589.1 |

One avoidable cost was outside those timing intervals. Building
a vector of all borrowed words and passing it to the number helper made
the interpreter slow on long logs. Reading one event at a time avoids
that cost. On the same 2500 bytes, [the reduced case](probes/words.vva)
took 3.295 s collecting and measuring all words versus 0.697 s measuring
as they arrived on the interpreter. Native times were 58670 ns and
50885 ns. The other [reduced case](probes/rebuild.vva) isolates
recomputation after 38 jams.

```sh
python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import speed; print(("retain " + speed.workload(4, True)[0])[:2500], end="")' "$D" |
    "$V" run "$D/probes/words.vva" --engine interpreter --no-store \
    --library-dir "${V%/*}/library" --grant input --grant clock --grant out
```

## Ownership controls

Run `--through 12 --suite ownership` on either engine to materialize
[the paired examples](ownership.py) under `target/bookletrun/ownership`.
Each pair changes one expression. The harness checks the successful
value, the refusal code and the line of the mistake, then runs the
corresponding Rust comparison with an ordinary non-Copy ticket.

| Mistake | valvalia | Rust 1.97 |
|---|---|---|
| File a ticket twice | E_MOVE | E0382 |
| Abandon a ticket on cancel | E_OBLIGATION | accepts |
| Reuse a ticket after pushing it | E_MOVE | E0382 |
| Push under a live view of the top | E_BORROW | E0502 |
| Deliver one batch twice | E_MOVE | E0382 |
| Give two workers the same mutable section | E_BORROW | E0499 |

A token constrains normal exits after issue. It cannot prove that a
physical feed was reported, that the printer loaded the proposed pages,
or that the program issued the right ticket. The log, destination and
fold checks address distinct parts of that problem.

## Parallel preparation and delivery

Add a scheduling prefix before a plan or replay. For example,

```sh
printf '%s\n' 'parallel 4 reverse rotate plan 13 17 2 1 4' |
    "$V" run "$D/main.vva" --engine native --no-store \
    --library-dir "${V%/*}/library" --grant input --grant out --grant threads=4
```

```text
parallel N ASSIGNMENT DELIVERY
```

N is the number of logical slots, from 1 to 4. With `normal` assignment
successive sections cycle through 0 to N−1. With `reverse` they cycle
down from N−1. Each copy continues that cycle. All depths and retries
of a section stay together. Replies reach the owner in `forward` or
`reverse` slot order, or `rotate` starts each round at its request
number modulo N and cycles forward.

Only the entry takes Threads. The grant limits concurrency including
the caller. It defaults to one. The owner does all input, output and
ticket handling. For each nonempty preparation or outcome round, a call
to `std::slice::par_for_each` gives each worker exclusive access to its
persistent slot. The command list belongs to the slot. Even an idle
worker must acknowledge the next request. A worker stores an owned reply
in its slot and returns. After the join the owner takes the replies in
the selected order and checks their request numbers and senders. One
job has one set of slots and no replies survive into another job.

Prefix the whole line with `trace` to append a worker log, for example
`trace parallel 3 normal reverse replay 11 9 1 1 3 ok 11 1 F ok 11 2 F cancel`.
These extra lines use zero-based worker and local indices.

* `assign COPY SECTION DEPTH WORKER LOCAL` records the initial placement.
* `deliver REQUEST WORKER KIND SIDE COUNT` records a reply in delivery
  order. KIND is `prepare` or `printed`. COUNT counts returned pairs.
* `close WORKER REQUEST KEYS ATTEMPTS FILED WAITING` records the final
  state after draining every mailbox. WAITING counts good fronts for
  which the worker never received a back outcome. The owner separately
  records those tickets as paused or spoiled on cancellation.

Every stop consumes all slots, including idle ones. The owner checks
every original key, worker offset, attempt count, final serial and
outstanding serial against the accepted log. It also checks that the
pause records, spoiled tickets and filed sheets partition the serials.
The close checks apply to normal returns. A host failure or trap gives
no persistent recovery record. To resume, replay the supplied log.

A future ordered phase could handle collecting messages and delivering
them after a join. A Pool could manage persistent state, identity,
versions and shutdown. A stream could return at most one proposed pair
per worker per step. This library version supplies the paired slice
operation. None of those other APIs is used here. A complete back pass
still needs all its matches before the first feed. Job and sheet identity,
the physical stack, charging, jams and folding stay with the application.

### Checking schedules

The combined `--through 13` runs include all earlier cases. The native
sample reads the Linux process status file. Run one grant or the sample
separately with

```sh
python3 -B "$D/check.py" interpreter --through 13 --suite threads-2
python3 -B "$D/check.py" native --through 13 --suite threads-4
python3 -B "$D/check.py" native --through 13 --suite sample
```

For each grant of 1, 2 and 4, [the harness](parallel.py) emits fresh
valvalia IR and requires a paired call followed by two direct calls in
the slice visitor. It compares 182 serial and parallel jobs on each
engine, checking all bytes against the physical model. They include
pauses, refusals, cancellations, retries, exhaustion, a shared tray,
idle workers and all 24 combinations of slot count, assignment and
delivery. Four traced jobs also check the complete worker log. The
`threads-N` suites split further with `-stops`, `-retries` and `-orders`.
The earlier job matrix and controls together are `--suite jobs`.
Separate suites restart the process and change the order of independent
jobs. Run the combined command for a single batch of all 1220 base jobs.

The sample builds a native program for each grant, checks the output
of 64 two-copy, 256-page jobs and samples the Threads row of
`/proc/PID/status` for that program. One Linux x86-64 run observed
peaks of 1, 3 and 4 including the caller at grants of 1, 2 and 4. The
grant limits concurrent work. A process count can also include a thread
in the course of exiting. The sample cannot distinguish that possibility
from extra active work. [A two-slot loop](probes/width.vva) isolates
the sequence of joins. Four slots do not promise four active threads.
