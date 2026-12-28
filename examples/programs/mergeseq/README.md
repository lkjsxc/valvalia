# Merge Seq

Replay edits to a replicated UTF-8 document without network or filesystem
access. Eight writers each keep an independent copy. Deliveries may arrive
early, repeat, or stop during a partition. Use `show` to inspect a writer
and `all` for the complete set.

Run from the repository root with a valvalia compiler that provides its
embedded library. The replay needs only stdin and stdout.

```sh
d=examples/programs/mergeseq
"$VALVALIA_COMPILER" run "$d/main.vva" --engine native --grant input --grant out <<'LOG'
ins 0 0 a
ins 1 0 b
cut 1
send 1 0
send 0 1
show 0
show 1
heal
both 0
both 1
LOG
```

The first two lines of output give the journal numbers, writer ticks and
positions. Each writer sees one letter during the cut. After healing both
hold `[ab] 25027`. The last number is a checksum of the visible Unicode
scalars, starting from zero and updating by `(257 * sum + scalar) % 1000000007`.
It is for regression checks. Distinct documents can have the same checksum.

## Replay format

Each nonempty line is a whitespace-separated command. Writers `S` and `T`
are 0 through 7. Journal numbers `N`, snapshot handles `K` and visible
positions `P` start at zero. The journal belongs to one session. The only
messages that can be delivered are operations it has already issued.

| Command | Effect |
| --- | --- |
| `ins S P C` | Insert one non-whitespace Unicode scalar, or the word `space` for a space, before P. P may equal the visible length. |
| `del S P` | Delete the visible scalar at P. It must exist. |
| `send S N` | Deliver operation N to S from its original writer. Repeat to duplicate. |
| `sync S` | Send the entire journal to S in issue order, including previously delivered operations. |
| `cut S` | Separate S from every other writer. A new cut replaces the previous rule. |
| `heal` | Open all links and deliver all withheld messages in send order. |
| `queue S` | Print the journal numbers released by delivery and the ones still waiting on dependencies. Local edits bypass this queue. |
| `ignored S` | Count repeated receipts, including duplicates of buffered operations. |
| `why S N` | Report seen, ready or missing writer ticks. A star means the dependency is waiting in S's queue. |
| `delta S T` | List missing operations T can supply to S. Count those already buffered or in transit separately. |
| `pull S T` | Print and execute that plan over the link from T to S. |
| `seek S P` | Set S's reader after the first P visible scalars. Zero rewinds. |
| `read S N` | Read at most N scalars after the bookmark and report whether more remain. |
| `locate S` | Print the current gap and the last identity, including whether that element was deleted. |
| `show S`, `all` | Print one or every replica with its checksum. |
| `both S` | Compare identities, values and clocks in the two implementations and print both texts. |
| `audit S` | Check the links, ordering, clock, queue, tombstones and visible inserts against the journal. |
| `save S` | Store a copy-on-write checkpoint, returning its handle, source and journal offset. |
| `inspect K` | Read the checkpoint's text and delivery queue. |
| `load S K` | Replace S with the checkpoint. S must retain its own writer tick. |
| `join S K` | Load into an empty site with no pending deliveries. Use `pull` or `send` for later operations. |
| `size S` | Count slots, tombstones, unstable tombstones and total identity components. |
| `compact S` | Refuse if any tombstone at S lacks an acknowledgement. Otherwise remove them all. |
| `sweep S` | Remove only acknowledged tombstones. |
| `search` | Exhaust all delivery orders of a journal with one to six edits and check all writers. |
| `orders` | Print one result per permutation of six independent inserts. |
| `reset` | Start a new replay session, clearing replicas, snapshots, partition and journal. |

Each edit emits `op N site:tick +C path` or `op N site:tick - path`.
Positions count Unicode scalars, so a combining mark has its own position.
The visible text between square brackets is literal. An invalid command
prints an error and replay continues. The input is read as a single UTF-8
stream. An encoding error rejects the stream before the first edit.

The allocation and clock examples use two additional commands.
`clock a b c d e f` compares two triples and prints their relation,
dominance and join. `id S tick L R` creates a position between earlier
allocation numbers L and R, then prints its path and zero-based rank.
Allocation numbers begin at one. Zero denotes the open end on either side.
This scratch list lasts for the input stream, independent of replay resets.

## Why replicas agree

* An insert chooses a path between its visible neighbors. It copies common
  digits. At adjacent digits it copies the smaller digit and continues
  without the right bound. Once there is space, it appends the midpoint,
  writer plus one and tick. Missing left digits are zero. The open upper
  digit is 2^30. Every path ends positively and its last two digits uniquely
  identify the allocating edit. Lexicographic order also resolves concurrent
  inserts into the same gap.
* An operation carries the full clock just before the edit. Receipt waits
  until all components are covered, then advances the writer's component.
  Because each writer depends on its preceding tick, these components
  describe prefixes without holes. Among eligible queued messages the oldest
  receipt wins. A duplicate cannot advance the clock.
* A deletion names the exact path it observed. Concurrent deletes retain
  the least deletion stamp as the acknowledgement witness. An element is
  visible if its insertion is known and no deletion of it is known. Neither
  the insertion order nor deleted neighbors enter this rule.
* The linked arena and sorted vector implement the same replica trait.
  Replay feeds them the same released operations. A checkpoint shares both
  sequences and the causal queue through `Rc`. The first subsequent write
  detaches the state. The transport and journal remain outside the image.
* Reclamation takes the componentwise minimum over **all eight** current
  clocks, including unused sites. Advancing every site through the chosen
  delete permits physical removal. Later inserts carry independent paths,
  repeated inserts are covered by clocks, and a further delete of an absent
  key is harmless. Old snapshots keep their old storage. Compaction leaves
  the journal and receipt history intact.

The search reconstructs each writer's minimal causal history, then rotates
each permutation by writer number. Each writer consequently sees every
permutation. This does not exhaust the Cartesian product of schedules.
The search folds the UTF-8 bytes of each final `[text] checksum` into a
second checksum, using multiplier 131 and the same modulus. It also checks
the actual identities, clocks and empty queues before reporting success.

## Limits and checks

The replay caps each author's counter at 1,000,000. Identity depth grows
with crowded edits. Input, journal, receipt history, saved copies and
waiting messages must fit memory. The linked implementation traverses
linearly for insertion and materializes a visible view for local positions.
Draining many early messages and auditing duplicate queue entries can take
quadratic time. The delta index skips common prefixes and merges at most
eight remaining ranges. This is an in-process simulation with trusted local
operations. It has no peer authentication or durable storage.

The independent witnesses use Python 3 and Rust 2021 with `rustc` on PATH.
Python sorts a list of live elements. Rust uses an ordered map and a
separate journal projection. The driver checks exact output against the
numbered fixtures, ignoring only measured durations. It uses temporary
files under `target/`. `MERGESEQ_TIMEOUT` sets the per-execution deadline
in seconds, default 1800.

```sh
d=examples/programs/mergeseq
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$d/check.py" "$engine" --through 13
    nice -n 19 ionice -c 3 python3 -B "$d/mutation.py" "$engine"
done
```

Stage 12 compiles the five [ownership pairs](ownership/) as Rust and
valvalia, checks the specific refusal on each side and runs the good cases.
The [arena probe](cursor_probe.vva) delivers an operation that releases a
second, buffered insert. Keeping the old cursor live across this call
conflicts with its shared borrow. A reader instead copies the last identity
and opens a fresh cursor at the first greater identity. Earlier insertions
are skipped, and even compacting the anchor leaves its position well defined.
Loading a snapshot rewinds the reader. It is local to the reader, outside
the replicated state.

### Two replicas on worker threads

[exchange.vva](exchange.vva) accepts a two-site subset of the same replay
format. It reads and validates the schedule, shares it immutably and runs
the two peers with paired calls. Each owns its document, causal queue and
resend journal. A writer sends a batch of up to 256 owned operations through
a one-way channel. At the join, the two batches cross over and the peers
receive in parallel. This permits bounded transfers without relying on
blocking receives or shared mutable memory. A partition withholds send
instructions until healing. The journal and total backlog can still grow.

The subset admits sites 0 and 1 and the commands `reset`, `ins`, `del`,
`send`, `cut`, `heal`, `delta`, `pull`, `queue`, `ignored`, `show` and
`both`. Sends and pulls must cross between sites. A malformed script returns
an error with a line number instead of a partial transcript. Native width
two permits a sibling OS thread. The runtime can fall back to sequential
execution. This is a fork/join exchange, with no persistent background
thread or asynchronous shared queue.

```sh
"$VALVALIA_COMPILER" run "$d/exchange.vva" --engine native \
    --grant input --grant out --grant threads=2 < "$d/13.log"
```

The final check compares [two schedules](13.log) with ordinary sequential
replay, Python and Rust. It exercises widths one and two, including 257
duplicate sends across a partition. On Linux it also samples the native
child's `/proc/PID/task` directory during repeated runs and requires
simultaneous tasks with the same output. That observation establishes
thread use in the sampled run. It does not prove any particular interleaving.

### Negative control and speed

Through 10 skips the large timing run. The mutation script changes only
the arena's ordering of equal first digits in a temporary copy. The
opposite deliveries must then yield `ab` and `ba` in place of two `ab`
results. A compiler refusal, timeout or different mismatch fails the test.

The benchmark has its own entry so only timing requires a clock grant.

```sh
"$VALVALIA_COMPILER" run "$d/benchmark.vva" --engine native \
    --grant input --grant out --grant timer < "$d/11.log"
```

`speed R SEED` runs 1 to 12,500 rounds with a seed from 1 to 2,147,483,646.
Four writers concurrently insert one randomly chosen letter each, shuffle
the delivery order independently for each recipient, compare visible text,
then delete distinct positions and shuffle again. They reclaim the four
acknowledged tombstones at the barrier. The clocks continue throughout.
The generator multiplies by 48,271 modulo 2,147,483,647. The digest covers
each nonempty intermediate text and checksum. The workload measures many
small synchronized edits with random receipt order. It does not measure
large-document insertion or long partitions. The timer excludes compiler
startup and reports nanoseconds.
