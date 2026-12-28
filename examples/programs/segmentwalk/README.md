# Segment Walk

Run from the repository root with rustc on PATH and VALVALIA_COMPILER set.
The program reads commands from standard input and writes a text trace to standard output.

```sh
"$VALVALIA_COMPILER" run examples/programs/segmentwalk/main.vva --engine interpreter --grant input --grant out < examples/programs/segmentwalk/fixtures/01.sw
python3 -B examples/programs/segmentwalk/check.py interpreter --through 13
python3 -B examples/programs/segmentwalk/check.py native --through 13
```

The header command prints one encoded packet, decoded fields and an x for
each rejected single-bit mutation in byte order, least significant bit first.
The 16-byte header holds version 1 and kind (one byte each), sequence and
next expected sequence (four each), window, payload length and checksum
(two each). Integers are unsigned little endian. Sum all bytes except offsets
14 and 15 modulo 65536. This detects single-bit flips but can miss swaps.

The sequence command exercises both orders near wrap. Equal and antipodal
points compare false in both directions. Distances are forward modulo 2^32.

The ring command reports consumed, written and contiguous byte counts
and the full remaining queue after each operation on seven bytes.

## Scripts

Each line is a command. A and B listen with initial numbers 4294967292
and 17. Use `open A` or `open B` to initiate on the next tick. A second
open before that tick initiates simultaneously. `drop A 1` drops A's
first transmission, counting from one in each direction. The last rule
for an ordinal wins. `tick N` runs N rounds (at most 100000 per case).
Time starts at zero. Both inboxes are detached before either endpoint
runs. Arrivals in posting order precede timers. Normal delay is one tick,
opening retries every four ticks. `end` prints time and both states and
resets the simulation. Invalid commands print a located error and stop.

Trace lines start with event, tick, endpoint. A tx adds packet ordinal,
kind (1 data, 2 SYN, 3 SYN-ACK, 4 ACK, 5 probe, 6 FIN), sequence, ACK,
window, payload size, delay (zero for loss) and extra copy delay (zero
for none). An rx reports the same packet fields without ordinal or delays.
State lines give the new phase. Use fixtures/04.sw for three opens.

`send A word` enqueues the UTF-8 bytes of one non-whitespace token.
The transmit ring holds 65535 bytes per direction. The default maximum
segment size is four bytes. Pending data waits for open. A deliver line
gives the first sequence and bytes in hex. Nonempty runs also print both
received streams in hex after end. Acknowledgments name the next byte,
including SYN's one sequence number. Fixture 05 wraps in both data and ACK.

## Data timers

The 16-slot wheel runs after arrivals. The first interval is four ticks.
An rtt line reports the sample and new timeout. Use the last segment
of a newly acknowledged run only if none in the run was retransmitted.
Initialize mean to the sample and deviation to half of it. Blend absolute
error into deviation at 1/4 and sample into mean at 1/8, rounding down.
Clamp mean plus four deviations to 3..64. Each retry line gives sequence
and doubled interval capped at 64. Fixture 06 covers a wheel revolution
and loss of an ACK.

`delay A 3 5` sets a five-tick delay for packet three. `duplicate A 3 5`
keeps its one-tick delivery and also delivers a copy five ticks after
sending. Delays are 1..100000. A held line lists next expected and
each buffered start+length. An ignore line gives a stale, overlapping
or out-of-window start. Retransmissions preserve original segmentation.

Run `python3 -B examples/programs/segmentwalk/mutation.py interpreter`
and repeat with native after running check.py. In a temporary source copy
this removes only the gap stop in the cumulative ACK calculation. The
unchanged delivery oracle must reject AAAACCCC in place of AAAABBBBCCCC.

`window B 5` sets B's advertised receive span from the cumulative ACK
(default 16, range 0..65535). Buffered out-of-order bytes already lie
inside the span. The sender subtracts outstanding bytes before sending
new data. An open receiver sends changes in an ACK. A blocked sender
probes every four ticks, so loss of the reopening ACK is recoverable.
The receiver honors the right edge of an earlier advertisement for data
already in flight. Fixture 08 drops the reopening update and 08-shrink
cuts the window to two bytes while four-byte segments are outstanding.

`close A` stops accepting writes for A. Once all its bytes are acknowledged
A sends FIN and retries every four ticks until acknowledged. The other end
automatically drains its own queued stream and closes. A FIN consumes one
sequence number. Closed endpoints still answer duplicate FIN until end.
Use a new case for a new connection. Fixture 09 exercises active, passive,
simultaneous, dropped and in-flight closes.

`hex A 00ff80` queues three binary bytes. Use even-length hex without a
prefix. Six 10-*.sw cases mix lost, delayed and duplicated packets. The
Rust model works in absolute application offsets with a time-ordered
event map. Python independently verifies all delivery prefixes, byte
totals and the arrival schedule reconstructed from tx lines.

## Timed transfer

`bulk 400` runs an independent 20,000,000-byte connection. A supplies
one 50,000-byte block at a time, waiting for its ACK, and closes after
the last. The 65535-byte ring wraps across block boundaries. Each
direction drops one packet per full group of 50. For group g starting
at zero drop zero-based position (seed + 17g + 3g²) mod 50 with seeds
23 and 37. A partial group may also lose one. The command accepts
1..400 blocks with a 10000 tick deadline.

The application checks a little-endian block index in the first four
bytes, a final 255 and a body alternating by block between all 0 and
all 255. An exact dot product with ones checks the entire body against
its minimum or maximum possible sum. Only one byte sequence attains
each extreme. The receiver releases each checked block. The Rust model
retains both streams and checks equality. The summary gives byte count,
elapsed ticks, tx counts and loss counts A then B.

From stage 11 the harness separately times this transfer with Rust -O
and fresh valvalia IR. The wall times include startup and IR loading
and exclude compilation to IR and compilation of the model. Rust models
transport events without doing wire serialization. Use these numbers to
compare runs of each implementation on the same host.

## Ownership checks

Stage 12 requires the intended location and borrow or move diagnostic
and runs each .ok.vva twin. Rust checks the very same files as 2021
edition source. The six cases cover reused header storage, overlapping
writers, a consumed state, a returned segment iterator, an endpoint
captured by a timer and an ACK invalidating a live payload loan.

The link borrows both ring parts for the duration of send. Queued
datagrams own the encoded bytes. The ACK path can advance the ring once
send returns. Keeping a payload loan across that advance fails in both
languages. The returned iterator in send.vva needs an explicit + '_
bound in valvalia. The generic Link fixes its associated error at the
call site using static dispatch. A generic dyn Link is unsupported.

## Concurrent endpoints and snapshots

The default schedule is serial. Use `schedule AB` or `schedule BA`
before the first tick for opposite orders of the two arms of a paired
call. `schedule serial` restores sequential execution. The setting
persists across end. For example, from the repository root run

```sh
{ echo 'schedule BA'; cat examples/programs/segmentwalk/fixtures/10-binary.sw; } |
  "$VALVALIA_COMPILER" run examples/programs/segmentwalk/main.vva --engine native --grant input --grant out --grant threads=2
```

Each direction has its own message queue. Workers borrow a shared clock
and disjoint endpoints. They receive owned inboxes and post packets
to their respective output channels. The scheduler uses the join as
a barrier and merges logs in A, B order. The timer wheel retains the
boxed callbacks because erased values cannot cross a par boundary.
The scheduler hands each worker its expired tickets, processed after
arrivals, and collects new alarm requests after the join. This uses
valvalia's fork/join threads, with no persistent background workers.

Stage 13 compares the two schedules to serial execution on all six
mixed scripts. On Linux x86-64 the native check also samples the
freshly built child's /proc/PID/task during both schedules and fails
if no second task is observed. The interpreter checks logical ordering.
The program needs no filesystem, network or clock capabilities. Only
the parallel runs request threads=2. The scripts and logs reside in
memory. The harness uses temporary files under the repository's target
directory and runs one engine at a time.

`snapshot` prints both stations at the current barrier. Each snapshot
gives the tick, side and phase followed by these records.

| Record | Fields |
| --- | --- |
| sendq | Cumulative base, next data sequence, queued bytes including unacknowledged bytes, peer window, current timeout |
| pending | Start, length, latest send tick, absolute deadline |
| recvq | Next expected sequence, delivered byte count, local window |
| early | Start and length in reassembly order |
| channel | Transmissions, losses and number of queued arrivals |
| arrival | Due tick, kind, sequence, ACK and payload length in delivery order |

Trace snapshots borrow the live queues. They decode the pending wire
buffers again and verify that pending ranges partition the sent prefix.
They do not fire timers, acknowledge data or consume packets.

Scripts specify exactly how much time to simulate. Ending a case early
can leave an open connection and undelivered data. The checks supply
enough ticks for their finite fault schedules. The simulator assumes
only its two endpoints produce packets, with fixed starting numbers,
no corruption or injection by the link and no reuse of a connection
within a case. Each direction accepts at most 2147483645 application
bytes per case so SYN, data and FIN stay within half the sequence
space under the case and transfer limits.
