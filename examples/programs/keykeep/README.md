# Key Keep

The replay entry reads a binary script from stdin and writes raw replies to stdout.
Run the checks from the repository root with Python 3 and rustc on PATH.

```sh
export VALVALIA_COMPILER=/path/to/valvalia
nice -n 19 ionice -c 3 python3 -B examples/programs/keykeep/check.py interpreter --through 13 --mutation
nice -n 19 ionice -c 3 python3 -B examples/programs/keykeep/check.py native --through 13 --mutation
"$VALVALIA_COMPILER" run examples/programs/keykeep/main.vva --engine native --grant input --grant out < script.bin
```

## Replay format

Each packet consists of one channel byte, a four-byte unsigned big-endian
length and that many data bytes. The envelope is trusted fixture input.
Packets can split a client stream anywhere, even between CR and LF.
A zero-length packet marks EOF on that channel and resets its decoder.
Each packet emits the replies it completes, in order, without an outer wrapper.
The first protocol error emits `-WIRE offset\r\n` at the offending byte
(zero-based, or EOF for truncation) and skips to that channel's EOF.

* Channel 0 reads RESP-style replies. A simple line starts with + or -,
  a signed decimal integer with :, a bulk string with $ and a byte length,
  an array with * and an element count. Lines and bulk payloads end in CRLF.
  A length or count of -1 means null. Each event emits its start offset
  as an integer followed by the exact frame as a bulk string.
* Channel 9 reads requests and emits canonical bulk arrays. A request is
  a nonempty array of non-null bulk strings or a CRLF line of space-separated
  arguments. Use bulk strings for empty arguments or arbitrary bytes.

The event decoder accepts up to 16 nested levels below the root and 65,536
elements per array. Requests allow 1 to 1,024 arguments. Incoming bulk strings
are limited to 1 MiB each. Integers are signed 64-bit decimal without a plus.
The script and the reply to each packet must fit in memory. An incomplete
frame is retained and reparsed on the next packet.

Channels 1 through 8 share a store. Commands are uppercase. SET key bytes
replaces the value. GET key returns a bulk string or null. APPEND key bytes
returns the new byte count. INCR and DECR take a key, INCRBY and DECRBY
also take an amount. Missing counters start at zero. Failed parsing and
overflow leave the old bytes intact.

TIME tick sets a nonnegative logical clock, initially zero. It may jump
backwards. EXPIRE key duration sets a relative timeout, deleting immediately
for nonpositive durations. SET clears any timeout. TTL key returns the
remaining ticks, -1 for permanent or -2 for absent. DEL key removes a value.
Each keyed command first expires its key if due. SWEEP visits every slot in
first-access order. TRACE returns and clears the removal log as triples of
tick, lazy or sweep, and key. Time travel never resurrects a removed value.

LPUSH and RPUSH take a key and one element. LPOP and RPOP return one
element or null. LRANGE and LTRIM take a key and two inclusive ranks.
Negative ranks count back from the end. Empty lists disappear.

HSET key field value returns 1 for a new field, 0 for replacement.
HGET and HDEL take a key and field. HINCRBY key field amount uses checked
counter arithmetic. HGETALL key lists alternating names and values in
insertion order. Deleting and recreating a field puts it last.

ZADD key score member [score member ...] validates all pairs before updating
and counts new members. ZRANK and ZSCORE take a key and member. ZRANGE uses
inclusive ranks and ZRANGEBYSCORE takes inclusive signed integer bounds.
The index orders handles by score then unsigned member bytes. Moving a
handle costs linear time. Add `--mutation` to either check to verify the
insertion-order counterexample in a temporary source copy.

The table stores the minimum arity including the command, whether extra pairs
are accepted, access mode and a boxed function capturing the route and access
mode. An unknown name or wrong argument count fails before key lookup. A
wrong value type fails after lazy expiry. The reply is one error line.

## Transactions

WATCH key records a version, including for an absent key. Repeat WATCH for
more keys. UNWATCH clears the whole watch set. MULTI starts a queue on one
connection. EXEC first expires watched keys and compares versions. A conflict
returns a null array. Otherwise it executes the queue as one uninterrupted
batch and returns an array of replies. Syntax or arity errors while queueing
invalidate the batch. Runtime errors occupy a reply slot and later commands
still run. DISCARD cancels the batch. Both outcomes and connection EOF clear
the queue and watches.

A successful SET, increment, append, push, trim of an existing list, HSET,
HINCRBY, ZADD or timeout counts as a write even for an identical result.
Pops and deletes count only when they remove something. Version counters use
usize and share the engine's checked arithmetic limit. Only queued commands
own their input bytes. Direct requests borrow slices from the read buffer
while writing to the same connection's separate reply field.

## Append log

For a persistent run grant a dedicated directory with no other users. Use a
fresh directory for an empty store. The default log is `0.aof`.

```sh
mkdir -p target/keykeep-data
"$VALVALIA_COMPILER" run examples/programs/keykeep/durable.vva --engine native \
  --grant input --grant out --grant files=target/keykeep-data < script.bin
```

The server holds an exclusive lock on `keykeep.lock`. Each record begins with
an eight-byte big-endian unsigned body size and contains one or more canonical
bulk-array commands. One EXEC is one record. Unexecuted queues disappear on
restart. The log includes reads because even a failed operation can expire a
key or establish first-access order. Watch checks replay as TTL reads. The
clock and outstanding traces are part of the stored state.

All records completed by one packet are written and synced before its replies.
An I/O error stops processing. A failed sync leaves the outcome uncertain.
Restart reads the whole file and truncates an incomplete final header or body
before appending. It refuses malformed complete frames or unknown commands.
This handles torn suffixes. There is no checksum or protection against edits
to otherwise valid records or lengths. Logs, packets and queued requests must
fit in memory. Inline arguments have the same 1 MiB limit as bulk arguments.

The fixture runner can switch to a new store within one process. Channel 10
in the persistent entry takes a nonnegative decimal slot number and reopens
`SLOT.aof` with fresh clients. In the in-memory entry channel 10 starts recording
and channel 11 emits the raw log and ends recording. The recovery check uses
both entries, checks every byte cut of the last transaction against Rust, then
checks each repaired file after another append.

## Rewrite

In the persistent script, an empty packet on channel 12 captures the current
state. Each subsequent client packet writes one frozen record to
`.keykeep-rewrite`. Meanwhile each append still syncs to the original file,
and a buffer retains those new records in order. An empty packet on channel
13 finishes the draft, appends the buffer, syncs, renames over the original,
syncs the directory and reopens the new file for append. A restart before
rename uses the original. A new rewrite discards any unpublished draft.

Capture and publication run synchronously. File writes between them
interleave with client requests. The frozen records and buffered changes
must fit in memory. Rebuilding at tick zero preserves absolute deadlines,
including a due value that was never accessed before a backwards clock
jump. The snapshot records vacant slots as TTL reads to retain sweep order.
The internal `@REMOVED tick mode key` form restores pending trace entries.
Live connections keep their partial input, watches and queues across the
rename. Restart always drops these connection-local details.

## Timed replay

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/keykeep/check.py interpreter --through 11 --speed-only
nice -n 19 ionice -c 3 python3 -B examples/programs/keykeep/check.py native --through 11 --speed-only
```

The timed entry adds `--grant clock --grant err` to the ordinary input and
output grants. A monotonic sample spans each packet from the call to
`Server.feed` through the reply write. The total excludes compilation,
initial stdin loading and printing the time samples to stderr. The harness
also prints the whole invocation's elapsed time, including these costs.
`KEYKEEP_SPEED_TIMEOUT` selects a per-engine deadline in seconds, default
10,800. No durable log runs in this measurement.

Each of 25 rounds sends 1,000 commands from each of eight clients. The groups
are inline SET/GET, INCR/DECR, EXPIRE/TTL, LPUSH/RPOP, HINCRBY/HGET,
ZADD/ZRANK, binary SET/GET and MULTI/INCR/GET/EXEC. The commands use a
small hot set, with one sorted member and one hash field. This measures
dispatcher, parsing and reply costs at steady state. The separate 5,000-member
fixture checks ordering at a larger scale. The harness verifies every reply
against the same Rust model used by the regular checks.

The command table groups names by their first byte and length and follows
collision links, checking all name bytes. The store indexes stable slots by
key and remembers the last accessed slot. The ordered index remembers the
last written member. Both hints check the complete key before reuse.

A small lookup test isolates candidate count. It times 1,000 hits on the
last of 24 commands, then 1,000 hits in a single-candidate slice. It excludes
bucket selection and prints elapsed nanoseconds for each loop and a checksum
of 46,000. To run it on either engine, replace `interpreter` as needed.

```sh
"$VALVALIA_COMPILER" run examples/programs/keykeep/fixtures/scan.vva \
  --engine interpreter --grant clock --grant out
```

One sequential run on the shared Linux x86-64 devmain host with compiler
679b0d410 measured the following packet totals. The baseline used the same
timing entry with the previous implementation at d8ab5e9a3. All four runs
matched the same 1,315,574 bytes from Rust.

| Engine | Before | After | Slowest group after changes |
| --- | ---: | ---: | --- |
| Interpreter | 1298.919242 s | 738.260396 s | Hashes, 117.568529 s |
| Native | 0.146819 s | 0.055322 s | Binary SET/GET, 0.009399 s |

The interpreter/native ratio rose from 8,847 to 13,345 because native time
fell further proportionally. The changes also include single-pass inline
tokenization, reusing formatted counter digits, and preserving the existing
name allocation when a field changes. These are single runs at varying host
load. They measure the combined effect of the changes on this mix.

## Ownership checks

The pairs in `fixtures/ownership` use the same source with rustc and valvalia.
The harness checks both rejection codes and runs both passing twins with
assertions. It covers compaction with a live argument, simultaneous mutable
references to one value, a returned range iterator past its set's lifetime,
a view of a local reply and reuse of a moved log.

## Two loopback clients

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/keykeep/socket.vva \
  --engine native --grant listener=127.0.0.1:0 --grant ready --grant clock \
  --grant out --grant threads=2
```

The server prints its decimal TCP port followed by a newline. Connect two
clients to 127.0.0.1 on that port. Each sends raw requests without the replay
packet header and receives raw replies. Half-close the write side to end a
stream and read through EOF to collect any final framing error. The server
accepts exactly two connections and exits after both close. A 60-second
monotonic deadline bounds the event loop. TIME still sets the logical clock.

Each ready socket reads up to 4,096 bytes or advances its pending write.
The server finishes a batch of complete requests in read order before
processing another socket. It drains replies for each client before reading
from that client again. A socket failure drops that connection. Changes
already executed remain visible to the other client. This private test
server keeps the store in memory and has no authentication or resource
quota. Use trusted inputs that fit in memory.

One event loop owns the store and both connections. On EXEC, expiry runs
in watch order. With at least two watches, paired calls compare the two
halves of the watch list against the same immutable store entries. They
join before the queued commands can mutate the store. Native execution
may schedule a worker with the two-thread grant. The interpreter executes
the arms in order.

The stage 13 check starts two Python client threads and synchronizes their
turns with a barrier. A split binary SET overlaps another client's read.
One schedule puts an increment before EXEC and the other puts it after.
Both clients can read the resulting values concurrently. The second client
then checks a conflict caused by expiry. The first sends a truncated request
and half-closes before the second increments again. Each turn and the two
complete byte streams are compared with the sequential Rust model. The
checks exercise these schedules only.
