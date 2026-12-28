# Segment Walk

Run from the repository root with rustc on PATH and VALVALIA_COMPILER set.
The program reads commands from standard input and writes a text trace to standard output.

```sh
"$VALVALIA_COMPILER" run examples/programs/segmentwalk/main.vva --engine interpreter --grant input --grant out < examples/programs/segmentwalk/fixtures/01.sw
python3 -B examples/programs/segmentwalk/check.py interpreter --through 12
python3 -B examples/programs/segmentwalk/check.py native --through 12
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
An in-flight segment outside a shrunken span must wait for enough space
for that whole segment. Fixture 08 drops the reopening update.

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
