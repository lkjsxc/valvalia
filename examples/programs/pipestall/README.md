# Pipe Stall

An offline debugger for finite pipelines. The [demo](demo.txt) first finds
a two-worker exchange stuck after schedule `01`. Increasing the second
capacity gives the first safe vector `[1, 2]`. The next record replays
`0011`, where a reader drains a closed queue before seeing EOF.

From the repository root, set `VALVALIA_COMPILER` to a built valvalia
executable. The only grants are standard input and standard output.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/pipestall/main.vva \
  --engine interpreter --grant input --grant out < examples/programs/pipestall/demo.txt
```

Use `--engine native` for the same model. No worker is a live process.
The schedules describe this instruction model only.

## Records

Write one pipeline per nonblank UTF-8 line. Separate tokens with whitespace
and start each worker with `|`. Worker IDs start at zero in section order.

```text
search 8000 data 0 1 1 | send data 7 close data | recv data 7 recv data eof
replay 0011 data 0 1 1 | send data 7 close data | recv data 7 recv data eof
```

- Use `search LIMIT` with a per-search state budget of 1 through 8,000,
  or `replay IDS` with up to 32 worker digits. Use `-` for no steps.
- Before the first worker, write zero to four groups of
  `NAME WRITER READER CAPACITY`. Each name is unique and consists of
  1–16 ASCII letters, digits or underscores. Each endpoint is a worker ID.
  A worker can hold both endpoints. The capacity is 1, 2 or 3.
- Give two to four workers up to eight instructions each. Empty sections
  are allowed. A writer may `send NAME BYTE` and must `close NAME` exactly
  once after its last send on that channel. A reader may `recv NAME BYTE`
  or `recv NAME eof`. Numbers are unsigned decimal, with bytes in 0–255.
- Input is limited to 65,536 bytes per batch and 2,048 bytes per record.
  Batch read, size and UTF-8 errors reject the batch. A malformed record
  produces `error` and a reason, then processing continues on the next line.
  Each result ends with a line containing a single dot.

## Execution and evidence

A step executes one enabled instruction. Full sends and empty open reads
wait. A receive consumes the oldest byte, or gets EOF on a closed empty
channel. A wrong reply stops execution immediately. Finishing all workers
succeeds even with leftover bytes. Unfinished workers with no enabled
instruction are stuck.

[Search](search.vva) suspends the [worker](worker.vva) at its next request.
The visited key holds the ordered turns with their live locals and all
[queues](fifo.vva), including byte order and close flags. Breadth-first
expansion tries enabled worker IDs in increasing order. Each new state
keeps its first incoming edge. Detecting stuck states on discovery and
mismatches on the failing edge gives the first shortest failure. Each step
consumes an instruction, so exhausting the frontier proves completion
for all schedules. The initial state and all distinct non-mismatch states
count against the budget. A new state over budget yields `unknown`.

[Replay](replay.vva) calls the same worker on single instructions and
checks the reconstructed failure. The initial and post-step records show
each FIFO from head to tail and each worker's next status. Receive steps
give the expected and actual values in that order. A replay can end at a
`prefix`, report a blocked or finished choice with its zero-based schedule
index, or stop at a mismatch with the count of unused choices.

[Repair](repair.vva) tests up to two extra slots, ordered by total increase
then by capacity vector in channel declaration order. A complete search
returns the original vector. A failed search requires every schedule to
complete at the proposed capacities. `none` means every candidate failed.
The first exhausted search stops selection with `unknown`.

## Checks

Run the [independent checker](check.py) with Python 3.10 or later, one
engine at a time.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/pipestall/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/pipestall/check.py native
```

The checker uses program counters and immutable byte tuples for the
[valid cases](cases.txt) and demo, and checks [input errors](rejected.txt)
separately. It also makes a temporary copy under `target/` that returns EOF
as soon as a writer closes. That copy must fail on `001` with byte 7 still
queued. A compiler error or trap fails the check.
