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
python3 -B "$D/check.py" interpreter --through 12
python3 -B "$D/check.py" native --through 12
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

The timed interval includes planning, log replay, ticket settlement,
building the trace and folding. It excludes parsing the input, compiling
and writing stdout. The Rust timing twin reconstructs the same physical
paper trace with a local stack. It has no linear tickets or worker protocol.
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

One sample per cell on shared x86-64 Linux, Rust 1.97.0 with `-O`, valvalia
8b827a09f. These are elapsed nanoseconds. Small means 4 sheets and
large means 64. See [the timing harness](speed.py) for the complete
logs and work counters.

| Tray | Log | Policy | Pairs | Fed | Spoiled | Passes | Bytes | Rust ns | Native ns | Interpreter ns | I/N |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| small | clean | retain | 384 | 192 | 0 | 96 | 79104 | 209293 | 406522 | 2065499374 | 5080.9 |
| small | clean | rebuild | 384 | 192 | 0 | 96 | 79104 | 289553 | 374412 | 1841491534 | 4918.4 |
| small | fifth | retain | 384 | 230 | 38 | 116 | 94856 | 65523 | 438944 | 2581275163 | 5880.6 |
| small | fifth | rebuild | 14976 | 230 | 38 | 116 | 94856 | 81643 | 613160 | 4223293374 | 6887.8 |
| large | clean | retain | 384 | 192 | 0 | 6 | 70464 | 48601 | 328326 | 1892030753 | 5762.7 |
| large | clean | rebuild | 384 | 192 | 0 | 6 | 70464 | 58038 | 316634 | 2101766320 | 6637.8 |
| large | fifth | retain | 384 | 230 | 38 | 10 | 84680 | 71925 | 377658 | 2087421702 | 5527.3 |
| large | fifth | rebuild | 14976 | 230 | 38 | 10 | 84680 | 80952 | 556574 | 4184940967 | 7519.1 |

The biggest avoidable cost was outside those timing intervals. Building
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
