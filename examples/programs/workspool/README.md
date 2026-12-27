# Work Spool

A single-process TCP work queue for a trusted local test farm. Up to four
clients share 32 live jobs. A client can submit work while holding one lease.
An expired or disconnected worker may still be doing the work when another
worker claims it. There is no exactly-once guarantee, job execution, storage
on disk or peer authentication.

## Run a binary round trip

Set `VALVALIA_COMPILER` to a valvalia executable. From the repository root
start a fresh server with the four grants shown here.

```sh
"$VALVALIA_COMPILER" run examples/programs/workspool/main.vva --engine native \
  --grant listener=127.0.0.1:0 --grant clock --grant ready --grant out
```

In a second terminal replace `PORT` with the printed decimal port and run
the [demo](demo.py) within 30 seconds. It pipelines a submission containing
a newline, NUL and byte 255, claims it under lease 1, acknowledges it, reads
an empty snapshot and ends the run.

```sh
python3 -B examples/programs/workspool/demo.py PORT
```

## Protocol

Each [frame](wire.vva) starts with an unsigned big-endian 16-bit byte count,
excluding the count itself. Request payloads contain 1–1057 bytes. An opcode
or result letter is one ASCII byte. A name is a one-byte length followed by
1–31 arbitrary bytes. Integers below are unsigned big-endian 32-bit values.
A body is every remaining byte of its frame, including zero bytes if empty.

| Request payload in wire order | Reply payload and effect |
| --- | --- |
| `S` name body | `K` queues a new name with at most 1024 body bytes |
| `C` | `J` name lease due body takes the oldest waiting job, or `E` when empty |
| `A` name lease | `K` removes the caller's matching job and frees its name |
| `R` name lease | `K` returns the caller's matching job to the tail |
| `T` | Current snapshot |
| `D` delta | Advance the fixture clock, expire all due leases and return the resulting snapshot |
| `F` | `K` ends dispatch globally and drains replies already queued |

A snapshot starts with `T`, the current tick and a one-byte waiting count.
Waiting names follow in FIFO order. Next come a one-byte active count and
that many (name, lease, due) records in issuance order.

The tick starts at zero. Each claim issues a fresh number starting at one
and expires at tick + 3. Equality counts. [Expirations](deadlines.vva) join
the tail in lease order, including when one advance crosses several due
ticks. EOF, malformed input or connection failure returns any held job once.
A slot may then serve a new connection. Acknowledgement and release both
check the connection, name and lease. The [queue](spool.vva) returns one
of these errors without applying the requested change.

| Reply | Meaning |
| --- | --- |
| `M` | Invalid length or command shape. Drain and close that connection. Truncated frames at EOF are discarded. |
| `B` | Job capacity or body size exceeded within an otherwise valid frame |
| `U` | Name still waiting or leased |
| `L` | Already holding a lease on claim, or no matching lease on acknowledgement or release |
| `X` | Tick, due tick or next lease would overflow |

[Connections](connections.vva) buffer one input frame each and pause reads
at four queued replies per client. The largest possible reply payload is
1065 bytes. Each write attempts at most 47 bytes and resumes at the returned
offset. The [readiness loop](main.vva) uses a fixed 30-second real deadline
and a separate three-second deadline from finish for draining. Exceeding
either deadline fails the run. Only the trusted peers advance logical time.

## Check both engines

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/workspool/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/workspool/check.py native
```

The [peer model](check.py) orders jobs by tickets and compares exact reply
bytes. It exercises fragmented and pipelined requests, all four slots,
expiry, slot reuse, malformed frames, capacity, arithmetic limits and drain.
In a temporary copy it removes the ACK number check and requires the old ACK
to remove the reclaimed job and make the current ACK fail.

[Dispatch](spool.vva) and the [sink method](events.vva) both declare
`#[authority()]`. Generic checking needs the trait promise. The in-memory
sink passes, while a [scratch writer](fixtures/write_sink.vva) must produce
`E_AUTHORITY` at the trait promise with `host_write -> stdout_write` in
the diagnostic. This checks the host effects of the sink. The peer model
checks lease behavior separately. See [declared authority ceilings](../../../docs/language.md#declared-authority-ceilings).
