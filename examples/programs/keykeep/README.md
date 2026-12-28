# Key Keep

The replay entry reads a binary script from stdin and writes raw replies to stdout.
Run the checks from the repository root with Python 3 and rustc on PATH.

```sh
export VALVALIA_COMPILER=/path/to/valvalia
nice -n 19 ionice -c 3 python3 -B examples/programs/keykeep/check.py interpreter --through 10
nice -n 19 ionice -c 3 python3 -B examples/programs/keykeep/check.py native --through 10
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

Channels 1 through 10 share a store. Commands are uppercase. SET key bytes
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
